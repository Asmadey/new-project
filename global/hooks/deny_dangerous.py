"""Policy for deny-dangerous.sh: decide whether a shell command may run.

Blocks what cannot be undone or leaks secrets, whatever the project:
  - recursive delete / chmod / chown of the system, a home folder or an app; any `sudo rm`
  - raw disk writes (dd, mkfs, diskutil erase/partition, redirect to /dev/disk*), fork bombs
  - piping a download into a shell
  - history destruction: force or delete pushes, reflog expiry, `git gc --prune=now`
  - destructive GitHub calls: deleting repos, releases, secrets, keys; DELETE via `gh api`; visibility changes
  - reading or exporting secrets from password managers, the keychain, gpg; removing those apps

It parses the command into segments (quotes respected), so "rm -rf" inside a commit
message or `pass` as a variable name is not a hit. Heredoc bodies are data, except when
they feed a shell (`bash <<EOF`), then they are checked as commands. A guard like this is a seatbelt: it
catches the direct forms, not every encoding. Unparseable input is allowed, never crashed on.
"""
import json
import os
import re
import shlex
import sys

SEPARATORS = set(";|&()")
SHELLS = {"sh", "bash", "zsh", "dash", "ksh", "fish"}
WRAPPERS = {"command", "env", "time", "nohup", "exec", "nice", "builtin"}
SUDO_OPTS_WITH_ARG = {"-u", "-g", "-h", "-p", "-C", "-D", "-R", "-T", "-r", "-t", "-U"}
SYSTEM_DIRS = "etc|usr|bin|sbin|var|System|Library|Applications|opt|private|dev|boot|lib|lib64|root|Volumes|cores"
HOME_CRITICAL = {".ssh", ".gnupg", ".password-store", ".claude", ".agents", ".config", "Library", "Documents", "Desktop"}
SAFE_DEVICES = ("/dev/null", "/dev/stdout", "/dev/stderr", "/dev/tty", "/dev/fd/", "/dev/zero", "/dev/urandom", "/dev/random")
SECRET_STORES = re.compile(
    r"(?:^|[=:])(?:~|\$HOME|\$\{HOME\}|/Users/[^/\s]+|/home/[^/\s]+)/"
    r"(?:\.password-store|\.gnupg/private-keys-v1\.d|Library/Keychains|\.config/op|\.config/Bitwarden CLI)(?:/|$)")
PASSWORD_APPS = re.compile(r"1password|nordpass|bitwarden|lastpass|keepass|dashlane|enpass|proton ?pass|keychain access", re.I)
PASSWORD_PACKAGES = re.compile(r"^(?:1password(?:-cli)?|nordpass(?:-cli)?|bitwarden(?:-cli)?|lastpass(?:-cli)?|keepassxc|"
                               r"pass|gopass|rbw|dashlane(?:-cli)?|enpass|proton-pass)$", re.I)
FORK_BOMB = re.compile(r":\s*\(\s*\)\s*\{[^}]*:\s*\|\s*:[^}]*\}\s*;\s*:")
SHELL_FED_BY_DOWNLOAD = re.compile(r"\b(?:sh|bash|zsh)\b[^|;&]*(?:<\(|\$\()\s*(?:curl|wget)\b")
OP_SAFE = {"--version", "-v", "--help", "-h", "help", "whoami", "signout", "account", "update", "completion"}
GH_DELETABLE = {"repo", "release", "secret", "ssh-key", "gpg-key", "variable", "codespace", "deploy-key"}


def split_segments(command):
    """[(tokens, joined_to_next_by_pipe)] with quotes removed; None if the command cannot be parsed."""
    lexer = shlex.shlex(command.replace("\n", " ; "), posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    lexer.commenters = ""
    segments, current = [], []
    for token in lexer:
        if token and set(token) <= SEPARATORS:
            segments.append((current, token in ("|", "|&")))
            current = []
        else:
            current.append(token)
    segments.append((current, False))
    return [s for s in segments if s[0]]


def strip_heredocs(command):
    """(command without heredoc bodies, [(line that opened the heredoc, body)]).

    Bodies are data for the receiving program (`python3 - <<EOF ... pass ... EOF`), not
    commands. `<<` inside quotes or `((...))` is not a heredoc. If any heredoc has no
    terminator line, nothing is stripped: a misread `<<` must not hide the lines after it.
    """
    out, bodies, pending = [], [], []
    i, line_start, quote, n = 0, 0, "", len(command)
    while i < n:
        c = command[i]
        if quote:
            if c == "\\" and quote == '"':
                out.append(command[i:i + 2])
                i += 2
                continue
            if c == quote:
                quote = ""
            out.append(c)
            i += 1
        elif c == "\\":
            out.append(command[i:i + 2])
            i += 2
        elif c in "'\"":
            quote = c
            out.append(c)
            i += 1
        elif command.startswith("((", i):
            depth, j = 0, i
            while j < n:
                depth += {"(": 1, ")": -1}.get(command[j], 0)
                j += 1
                if depth == 0:
                    break
            out.append(command[i:j])
            i = j
        elif command.startswith("<<", i) and not command.startswith("<<<", i):
            m = re.compile(r"<<(-?)[ \t]*(?:'([^'\n]*)'|\"([^\"\n]*)\"|([^\s;&|<>()]+))").match(command, i)
            if not m:
                out.append(c)
                i += 1
                continue
            word = next(w for w in m.groups()[1:] if w is not None)
            pending.append((word, m.group(1) == "-"))
            out.append(m.group(0))
            i = m.end()
        elif c == "\n" and pending:
            opener = command[line_start:i]
            out.append(c)
            i += 1
            for word, strip_tabs in pending:
                body = []
                while True:
                    if i >= n:
                        return command, []
                    end = command.find("\n", i)
                    end = n if end < 0 else end
                    line = command[i:end]
                    i = end + 1
                    if (line.lstrip("\t") if strip_tabs else line) == word:
                        break
                    body.append(line)
                bodies.append((opener, "\n".join(body)))
            if re.search(r"\|&?\s*$", opener):  # `cat <<EOF |` + terminator + `bash`: the pipe goes on below
                after = command.find("\n", i)
                tail = command[i:n if after < 0 else after]
                bodies = [(o + " " + tail if o is opener else o, b) for o, b in bodies]
            pending, line_start = [], i
        else:
            if c == "\n":
                line_start = i + 1
            out.append(c)
            i += 1
    if pending:
        return command, []
    return "".join(out), bodies


def feeds_shell(line):
    """True if a heredoc opened on this line ends up in a shell (`bash <<EOF`, `cat <<EOF | sh`)."""
    try:
        segments = split_segments(line)
    except ValueError:
        segments = [(part.split(), False) for part in re.split(r"[;&|]+", line)]
    return any(argv and os.path.basename(argv[0]) in SHELLS | {"eval", "source", "."}
               for argv, _ in (unwrap(tokens) for tokens, _ in segments))


def unwrap(tokens):
    """Drop env assignments, sudo and trivial wrappers. Returns (argv, ran_with_sudo)."""
    tokens, sudo = list(tokens), False
    while tokens:
        head = tokens[0]
        if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", head):
            tokens.pop(0)
        elif os.path.basename(head) in ("sudo", "doas"):
            sudo = True
            tokens.pop(0)
            while tokens and tokens[0].startswith("-"):
                option = tokens.pop(0)
                if option in SUDO_OPTS_WITH_ARG and tokens:
                    tokens.pop(0)
        elif os.path.basename(head) in WRAPPERS:
            tokens.pop(0)
        else:
            break
    return tokens, sudo


def catastrophic(path):
    """True for the filesystem root, a home folder, a system directory or an installed app."""
    t = re.sub(r"^(?:\$HOME|\$\{HOME\})", "~", path)
    home = os.path.expanduser("~").rstrip("/")
    if home and (t == home or t.startswith(home + "/")):
        t = "~" + t[len(home):]
    t = re.sub(r"(?:/\*|/)+$", "", t)
    if t in ("", "~", "/*", "*") and path.startswith(("/", "~", "$")):
        return True
    if re.fullmatch(r"~/([^/]+)", t):
        return t[2:] in HOME_CRITICAL
    if re.fullmatch(r"/(?:Users|home)(?:/[^/]+)?", t) or t == "/tmp":
        return True
    return bool(re.fullmatch(r"/(?:%s)(?:/[^/]+)?" % SYSTEM_DIRS, t))


def has_short_flag(args, letters):
    return any(re.fullmatch(r"-[A-Za-z]+", a) and set(a[1:]) & set(letters) for a in args)


def git_subcommand(args):
    """(subcommand, rest) skipping git's global options."""
    i = 0
    while i < len(args):
        a = args[i]
        if a in ("-C", "-c", "--git-dir", "--work-tree", "--namespace"):
            i += 2
        elif a.startswith("-"):
            i += 1
        else:
            return a, args[i + 1:]
    return "", []


def check_git(args):
    sub, rest = git_subcommand(args)
    if sub == "push":
        positional = []
        for a in rest:
            if a in ("--force", "--delete", "--mirror") or (a.startswith("--force=")):
                return "git push that rewrites or deletes remote history (%s)" % a
            if re.fullmatch(r"-[A-Za-z]+", a) and set(a[1:]) & set("fd"):
                return "git push that rewrites or deletes remote history (%s)" % a
            if not a.startswith("-"):
                positional.append(a)
        for refspec in positional[1:]:
            if refspec.startswith("+") or refspec.startswith(":"):
                return "git push refspec that forces or deletes a remote branch (%s)" % refspec
    if sub == "reflog" and rest[:1] == ["expire"]:
        if any(re.fullmatch(r"--expire(?:-unreachable)?=(?:now|all|0)", a) for a in rest):
            return "git reflog expire =now destroys the only way back from a bad reset"
    if sub == "gc" and any(re.fullmatch(r"--prune=(?:now|all)", a) for a in rest):
        return "git gc --prune=now permanently deletes unreachable commits"
    return ""


def check_gh(args):
    words = [a for a in args if not a.startswith("-")]
    if len(words) >= 2 and "delete" in words[1:3] and words[0] in GH_DELETABLE:
        return "gh %s delete is irreversible" % words[0]
    if words[:2] == ["repo", "edit"] and any(a.startswith("--visibility") for a in args):
        return "changing repository visibility"
    if words[:1] == ["api"]:
        for i, a in enumerate(args):
            method = ""
            if a in ("-X", "--method") and i + 1 < len(args):
                method = args[i + 1]
            elif a.startswith("--method="):
                method = a.split("=", 1)[1]
            elif re.fullmatch(r"-X\w+", a):
                method = a[2:]
            if method.upper() == "DELETE":
                return "gh api DELETE"
    return ""


def check_secrets_tool(cmd, args):
    first = next((a for a in args if not a.startswith("-")), "")
    if cmd == "bw" and first in ("get", "list", "export", "unlock", "login", "serve", "send", "receive"):
        return "Bitwarden CLI: reading or exporting vault items"
    if cmd == "bws" and first:
        return "Bitwarden Secrets Manager access"
    if cmd == "lpass" and first in ("show", "export", "login"):
        return "LastPass CLI: reading or exporting vault items"
    if cmd == "keepassxc-cli" and first in ("show", "export", "clip", "open", "attachment-export", "totp"):
        return "KeePassXC CLI: reading or exporting vault items"
    if cmd == "rbw" and first in ("get", "code", "list", "ls", "unlock", "login"):
        return "rbw: reading vault items"
    if cmd == "nordpass" and first in ("get", "export", "list", "show"):
        return "NordPass: reading or exporting vault items"
    if cmd == "pass" and not (args and all(a in ("version", "help", "--version", "--help") for a in args)):
        return "pass: password store access"
    if cmd == "op" and args and not (args[0] in OP_SAFE):
        return "1Password CLI: reading secrets or signing in"
    if cmd == "security" and first in ("dump-keychain", "export", "delete-keychain"):
        return "macOS keychain dump, export or deletion"
    if cmd in ("gpg", "gpg2") and any(re.fullmatch(r"--(?:export-secret-(?:keys?|subkeys)|delete-secret-(?:keys?|and-public-keys?))", a) for a in args):
        return "exporting or deleting gpg secret keys"
    if cmd == "open" and "-a" in args:
        app = " ".join(args[args.index("-a") + 1:args.index("-a") + 2])
        if PASSWORD_APPS.search(app):
            return "opening a password manager app"
    if cmd == "brew" and first in ("uninstall", "remove", "rm") and any(PASSWORD_PACKAGES.match(a) for a in args[1:] if not a.startswith("-")):
        return "uninstalling a password manager"
    return ""


def check_segment(tokens, depth):
    argv, sudo = unwrap(tokens)
    if not argv:
        return ""
    cmd, args = os.path.basename(argv[0]), argv[1:]
    for i, token in enumerate(tokens):
        if SECRET_STORES.search(token):
            return "touching a secret store (%s)" % token
        if ">" in token and set(token) <= set("<>&|") and i + 1 < len(tokens):
            target = tokens[i + 1]
            if target.startswith("/dev/") and not target.startswith(SAFE_DEVICES):
                return "writing to a raw device (%s)" % target
    if cmd == "rm":
        if sudo:
            return "sudo rm"
        recursive = has_short_flag(args, "rR") or "--recursive" in args
        targets = [a for a in args if not a.startswith("-")]
        if "--no-preserve-root" in args or (recursive and any(catastrophic(t) for t in targets)):
            return "recursive delete of a system or home location"
    if cmd in ("chmod", "chown", "chgrp") and any(catastrophic(a) for a in args if not a.startswith("-")):
        return "%s on a system or home location" % cmd
    if cmd == "dd" and any(a.startswith("of=/dev/") and not a[3:].startswith(SAFE_DEVICES) for a in args):
        return "dd to a raw device"
    if cmd == "tee" and any(a.startswith("/dev/") and not a.startswith(SAFE_DEVICES) for a in args):
        return "writing to a raw device"
    if cmd == "mkfs" or cmd.startswith("mkfs.") or cmd in ("newfs", "wipefs", "fdisk", "sfdisk", "parted"):
        return "formatting or repartitioning a disk (%s)" % cmd
    if cmd == "diskutil" and re.search(r"\b(?:erase\w*|partitionDisk|reformat|zeroDisk|randomDisk|secureErase|deleteContainer|deleteVolume)\b",
                                       " ".join(args), re.I):
        return "diskutil erase or repartition"
    if cmd == "git":
        return check_git(args)
    if cmd == "gh":
        return check_gh(args)
    if depth < 3 and (cmd in SHELLS or cmd == "eval"):
        inline = args[args.index("-c") + 1] if "-c" in args and args.index("-c") + 1 < len(args) else ""
        if cmd == "eval":
            inline = " ".join(args)
        if inline:
            return check(inline, depth + 1)
    return check_secrets_tool(cmd, args)


def check(command, depth=0):
    """Reason the command is refused, or '' if it may run."""
    command, heredocs = strip_heredocs(command)
    for opener, body in heredocs:
        if depth < 3 and feeds_shell(opener):
            reason = check(body, depth + 1)
            if reason:
                return reason
    if FORK_BOMB.search(command):
        return "fork bomb"
    if SHELL_FED_BY_DOWNLOAD.search(command):
        return "running a downloaded script without reading it"
    try:
        segments = split_segments(command)
    except ValueError:
        segments = [(part.split(), False) for part in re.split(r"[;&|\n]+", command)]
    for index, (tokens, piped) in enumerate(segments):
        argv, _ = unwrap(tokens)
        if piped and argv and os.path.basename(argv[0]) in ("curl", "wget", "fetch") and index + 1 < len(segments):
            receiver, _ = unwrap(segments[index + 1][0])
            if receiver and os.path.basename(receiver[0]) in SHELLS:
                return "piping a download into a shell"
        reason = check_segment(tokens, depth)
        if reason:
            return reason
    return ""


def main():
    cursor = len(sys.argv) > 1 and sys.argv[1] == "cursor"
    reason = ""
    try:
        payload = json.load(sys.stdin)
        command = (payload.get("tool_input") or {}).get("command") or payload.get("command") or ""
        if isinstance(command, str) and command.strip():
            reason = check(command)
    except Exception:
        reason = ""
    message = ("BLOCKED by the machine guard (~/.agents/hooks/deny-dangerous.sh): %s. "
               "This protects the computer in every project. Do not rephrase the command to get past it; "
               "tell the human what you wanted to do and why, they can run it themselves." % reason)
    if cursor:
        print(json.dumps({"permission": "deny", "user_message": message, "agent_message": message} if reason
                         else {"permission": "allow"}))
        sys.exit(0)
    if reason:
        print(message, file=sys.stderr)
        sys.exit(2)
    sys.exit(0)


if __name__ == "__main__":
    main()
