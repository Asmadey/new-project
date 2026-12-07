#!/usr/bin/env python3
"""Run this project's Claude Code hooks for another agent (OpenCode, Pi, DeepSeek Harness).

The hooks of the base are written for Claude Code: they read {"tool_name": "Bash", "tool_input": {"file_path": ...}}
and block with exit code 2 or a "deny" decision. Other agents call their tools "bash", "read", pass "path" or
"filePath", and have their own plugin APIs. A thin wrapper per agent (plugin, extension, bridge) calls this
script on each event; this script turns the event into the Claude Code form, runs the hooks that
.claude/settings.json wires for it (the one source of truth), and answers on stdout:

    {"block": true|false, "reason": "...", "context": "..."}

Usage: claude_compat.py --event PreToolUse|Stop|SessionStart|UserPromptSubmit|SessionEnd [--from opencode|pi|dsh] [--io claude]
stdin (the wrapper's contract, the same for every agent):
    {"tool": "bash", "input": {...}, "cwd": "...", "session_id": "...", "prompt": "..."}

--io claude: for an agent that already speaks Claude Code's hook protocol but with its own tool names and no
stop_hook_active (DeepSeek Harness's dsh-hooks-claude-code bridge). stdin is a Claude Code payload; the answer
is Claude Code's too: a block is exit code 2 with the reason on stderr, context is
{"hookSpecificOutput": {"hookEventName": ..., "additionalContext": ...}} on stdout.

Stop: other agents have no stop_hook_active flag, so repeated blocks are counted in .agents/state/stop_count;
from the second block on the hooks see stop_hook_active=true, and after MAX_STOP_BLOCKS the stop is let through
(a hook that keeps failing must not trap the agent forever). A user prompt resets the count,
except the bridge's echo of the last Stop reason as a user message (DSH steers it back that way).
uv: hooks launched by `uv run` get a cache inside the project when the agent's sandbox denies the usual one.
Fails open: a broken settings file or a crashing hook never blocks the agent; a hook blocks only by exit 2,
a "deny" permission decision or a "block" decision, as in Claude Code.
"""
import json, os, re, subprocess, sys, tempfile
from pathlib import Path

TOOLS = {"bash": "Bash", "shell": "Bash", "read": "Read", "write": "Write", "edit": "Edit", "multiedit": "MultiEdit",
         "multi_edit": "MultiEdit", "patch": "Edit", "apply_patch": "Edit", "grep": "Grep", "glob": "Glob", "ls": "LS",
         "list": "LS", "webfetch": "WebFetch", "web_fetch": "WebFetch", "fetch": "WebFetch", "notebook_edit": "NotebookEdit",
         "powershell": "PowerShell"}
FILE_TOOLS = {"Read", "Write", "Edit", "MultiEdit", "NotebookEdit"}
KEYS = {"filePath": "file_path", "filepath": "file_path", "file": "file_path", "oldString": "old_string",
        "newString": "new_string", "replaceAll": "replace_all", "cmd": "command"}
MAX_STOP_BLOCKS = 3


def project_root(cwd):
    env = os.environ.get("CLAUDE_PROJECT_DIR")
    if env:
        return Path(env)
    for folder in [Path(cwd), *Path(cwd).parents]:
        if (folder / ".claude" / "settings.json").is_file() or (folder / ".agents").is_dir():
            return folder
    return Path(cwd)


def normalize(tool, given):
    """Agent tool name and arguments -> the Claude Code tool name and tool_input the hooks expect."""
    raw = str(tool or "")
    name = TOOLS.get(raw.lower().replace("-", "_"), raw[:1].upper() + raw[1:])
    out = {KEYS.get(k, k): v for k, v in (given or {}).items()}
    if name in FILE_TOOLS and "file_path" not in out and "path" in out:
        out["file_path"] = out["path"]
    return name, out


def matches(matcher, tool_name):
    if not matcher or matcher == "*":
        return True
    try:
        return re.fullmatch(matcher, tool_name) is not None
    except re.error:
        return matcher == tool_name


def hooks_for(root, event, tool_name):
    try:
        settings = json.loads((root / ".claude" / "settings.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    found = []
    for group in settings.get("hooks", {}).get(event, []):
        if event in ("PreToolUse", "PostToolUse") and not matches(group.get("matcher", ""), tool_name):
            continue
        found += [h for h in group.get("hooks", []) if h.get("type") == "command" and h.get("command")]
    return found


def decision(stdout):
    """(blocked, reason, context) from a hook's JSON answer, if it printed one."""
    try:
        data = json.loads(stdout)
    except ValueError:
        return False, "", stdout.strip()
    if not isinstance(data, dict):
        return False, "", ""
    spec = data.get("hookSpecificOutput") or {}
    if spec.get("permissionDecision") == "deny":
        return True, spec.get("permissionDecisionReason", "") or data.get("reason", ""), spec.get("additionalContext", "")
    if data.get("decision") == "block":
        return True, data.get("reason", ""), spec.get("additionalContext", "")
    return False, "", spec.get("additionalContext", "") or data.get("systemMessage", "")


def stop_counter(root):
    return root / ".agents" / "state" / "stop_count"


def read_stop(root):
    """(count, reason) of the Stop blocks in a row; the first line is the count, the rest the last reason."""
    try:
        count, _, reason = stop_counter(root).read_text().partition("\n")
        return int(count.strip() or 0), reason
    except (OSError, ValueError):
        return 0, ""


def write_count(root, n, reason=""):
    path = stop_counter(root)
    if n <= 0:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("%d\n%s" % (n, reason))


def uv_cache_env(env, root):
    """A sandboxed agent (DSH runs hooks in its workspace-write sandbox) may deny uv its cache; uv then exits 2
    before the hook starts and that exit reads as a block. Then point uv at a cache inside the project."""
    cache = env.get("UV_CACHE_DIR") or os.path.join(env.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "uv")
    try:
        os.makedirs(cache, exist_ok=True)
        with tempfile.TemporaryFile(dir=cache):
            pass
    except OSError:
        env["UV_CACHE_DIR"] = str(root / ".agents" / "state" / "uv-cache")
    return env


def run(event, source, data):
    cwd = data.get("cwd") or os.getcwd()
    root = project_root(cwd)
    tool_name, tool_input = normalize(data.get("tool"), data.get("input"))
    count, last_reason = read_stop(root) if event in ("Stop", "UserPromptSubmit") else (0, "")
    payload = {"session_id": data.get("session_id", ""), "transcript_path": data.get("transcript_path", ""),
               "cwd": str(cwd), "hook_event_name": event, "source": source}
    if event in ("PreToolUse", "PostToolUse"):
        payload.update(tool_name=tool_name, tool_input=tool_input)
    if event == "Stop":
        payload["stop_hook_active"] = count > 0
    if event == "UserPromptSubmit":
        payload["prompt"] = data.get("prompt", "")
        # DSH's bridge hands a Stop block back as a user message; that echo is not the human and keeps the count.
        if not (last_reason.strip() and last_reason.strip() in str(payload["prompt"])):
            write_count(root, 0)
    env = uv_cache_env(dict(os.environ, CLAUDE_PROJECT_DIR=str(root)), root)
    blocked, reasons, context = False, [], []
    for hook in hooks_for(root, event, tool_name):
        try:
            p = subprocess.run(hook["command"], shell=True, cwd=root, env=env, input=json.dumps(payload),
                               capture_output=True, text=True, timeout=float(hook.get("timeout", 60)))
        except (subprocess.TimeoutExpired, OSError):
            continue
        if p.returncode == 2:
            blocked = True
            reasons.append(p.stderr.strip() or "blocked by " + hook["command"])
            continue
        if p.returncode != 0:
            continue
        b, reason, ctx = decision(p.stdout)
        if b:
            blocked = True
            reasons.append(reason or "blocked by " + hook["command"])
        if ctx:
            context.append(ctx)
    if event == "Stop":
        if blocked and count + 1 > MAX_STOP_BLOCKS:
            blocked = False
            context.append("claude_compat: Stop was blocked %d times in a row; letting it through" % MAX_STOP_BLOCKS)
            write_count(root, 0)
        else:
            write_count(root, count + 1 if blocked else 0, "\n".join(reasons))
    return {"block": blocked, "reason": "\n".join(reasons), "context": "\n".join(context)}


def main(argv):
    if "--event" not in argv:
        sys.exit(__doc__)
    event = argv[argv.index("--event") + 1]
    source = argv[argv.index("--from") + 1] if "--from" in argv else "unknown"
    claude_io = "--io" in argv and argv[argv.index("--io") + 1] == "claude"
    try:
        data = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        data = {}
    data = data if isinstance(data, dict) else {}
    if claude_io:
        data = {"tool": data.get("tool_name"), "input": data.get("tool_input"), "cwd": data.get("cwd"),
                "session_id": data.get("session_id", ""), "prompt": data.get("prompt", "")}
    try:
        out = run(event, source, data)
    except Exception as e:  # fail open: the adapter must never break the agent
        out = {"block": False, "reason": "", "context": "claude_compat error: %s" % e}
    if not claude_io:
        sys.stdout.write(json.dumps(out, ensure_ascii=False) + "\n")
        return
    if out["block"]:
        sys.stderr.write((out["reason"] or "blocked by a project hook") + "\n")
        sys.exit(2)
    if out["context"]:
        sys.stdout.write(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": out["context"]}},
                                    ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main(sys.argv[1:])
