#!/usr/bin/env python3
"""crew.py: журнал режима менеджера (skill `manager`). Механика здесь, суждения у агента.

Журнал лежит в `.crew/` основной копии репозитория (в .gitignore): по папке на задачу,
`meta.json` и `status.log`, куда строки только дописываются. Работник в своём worktree
пишет в тот же журнал: корень находится через общий git-каталог.

  crew.py new <id> --kind ship|scout [--intent "<слова человека>"]
  crew.py status <id> <state> "<текст>" [--key <slug>]
      state: working | needs-decision | blocked | paused | done | failed | resolved
  crew.py set <id> key=value ...        (branch=, worktree=, agent=, pr=)
  crew.py board [--brief]               таблица задач и открытые решения
  crew.py close <id> [--discard "<кто разрешил и почему>"]

Решение или блокер (`needs-decision`, `blocked`) открыт, пока не придёт `resolved` с тем же
ключом (строка без ключа закрывает строку без ключа); `done` и `working` его не закрывают.
`close` отказывает (код 1, CREW_REFUSED), пока у ship-задачи грязная копия или коммиты,
которых нет в базовой ветке, а у scout-задачи нет report.md; копию он не удаляет, а печатает
команду. `--discard` снимает отказ только по явному разрешению человека.
Корень: переменная CREW_ROOT, иначе родитель общего git-каталога, иначе текущая папка.
"""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

STATES = ("working", "needs-decision", "blocked", "paused", "done", "failed", "resolved")
OPENING = ("needs-decision", "blocked")
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,47}$")
LINE_RE = re.compile(r"^(\S+) ([a-z-]+)(?: key=(\S+))?: (.*)$")


def git(args, cwd):
    try:
        p = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True, timeout=15)
        return p.returncode, p.stdout.strip()
    except Exception:
        return 1, ""


def root():
    if os.environ.get("CREW_ROOT"):
        return Path(os.environ["CREW_ROOT"])
    rc, common = git(["rev-parse", "--path-format=absolute", "--git-common-dir"], Path.cwd())
    if rc == 0 and common.endswith("/.git"):
        return Path(common).parent
    return Path.cwd()


def task_dir(task_id, must_exist=True):
    if not ID_RE.match(task_id):
        die("id: строчные латинские буквы, цифры и дефис, до 48 символов (%r)" % task_id)
    d = root() / ".crew" / task_id
    if must_exist and not (d / "meta.json").is_file():
        die("нет задачи %s (crew.py new %s ...)" % (task_id, task_id))
    return d


def die(msg, code=2):
    print("CREW_ERROR " + msg, file=sys.stderr)
    sys.exit(code)


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def read_meta(d):
    return json.loads((d / "meta.json").read_text(encoding="utf-8"))


def write_meta(d, meta):
    tmp = d / "meta.json.tmp"
    tmp.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, d / "meta.json")


def read_log(d):
    """[(ts, state, key, text)] for well-formed lines; anything else is kept out of the fold."""
    out = []
    path = d / "status.log"
    if path.is_file():
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            m = LINE_RE.match(line)
            if m and m.group(2) in STATES:
                out.append(m.groups())
    return out


def fold(log):
    """(current state, last text, last ts, open decisions [(state, key, text)])."""
    open_items, current, text, ts = [], "new", "", ""
    for t, state, key, body in log:
        if state == "resolved":
            open_items = [o for o in open_items if o[1] != key]
            continue
        if state in OPENING:
            open_items = [o for o in open_items if o[1] != key] + [(state, key, body)]
        current, text, ts = state, body, t
    return current, text, ts, open_items


def base_ref(cwd):
    for ref in ("origin/HEAD", "main", "master"):
        rc, out = git(["rev-parse", "--verify", "--quiet", ref], cwd)
        if rc == 0 and out:
            return ref
    return ""


def unlanded(meta):
    """Reason the ship task still holds work that would be lost, or ''."""
    wt = meta.get("worktree")
    if wt and Path(wt).is_dir():
        rc, dirty = git(["status", "--porcelain"], wt)
        if rc != 0:
            return "копия %s не читается git" % wt
        if dirty:
            return "в копии %s незакоммиченные изменения (%d файлов)" % (wt, len(dirty.splitlines()))
    branch = meta.get("branch")
    if branch:
        r = root()
        rc, _ = git(["rev-parse", "--verify", "--quiet", branch], r)
        if rc == 0:
            base = base_ref(r)
            if not base:
                return "не найдена базовая ветка, чтобы проверить %s" % branch
            rc, ahead = git(["rev-list", "--count", "%s..%s" % (base, branch)], r)
            if rc != 0 or not ahead.isdigit():
                return "не удалось сравнить %s с %s" % (branch, base)
            if int(ahead):
                return "в ветке %s %s коммит(ов), которых нет в %s" % (branch, ahead, base)
    return ""


def cmd_new(args):
    if not args:
        die("crew.py new <id> --kind ship|scout [--intent ...]")
    task_id, kind, intent = args[0], "", ""
    rest = args[1:]
    while rest:
        flag = rest.pop(0)
        if flag == "--kind" and rest:
            kind = rest.pop(0)
        elif flag == "--intent" and rest:
            intent = rest.pop(0)
        else:
            die("неизвестный аргумент %s" % flag)
    if kind not in ("ship", "scout"):
        die("--kind ship или scout")
    d = task_dir(task_id, must_exist=False)
    if d.exists():
        die("задача %s уже есть" % task_id)
    d.mkdir(parents=True)
    write_meta(d, {"id": task_id, "kind": kind, "created": now(), "intent": intent})
    (d / "status.log").touch()
    print("CREW_NEW id=%s kind=%s brief=%s report=%s" % (task_id, kind, d / "brief.md", d / "report.md"))


def cmd_status(args):
    if len(args) < 3:
        die('crew.py status <id> <state> "<текст>" [--key <slug>]')
    task_id, state, text = args[0], args[1], args[2]
    key = ""
    if args[3:5] and args[3] == "--key":
        key = args[4]
        if not re.fullmatch(r"[a-z0-9-]{1,40}", key):
            die("ключ: строчные латинские буквы, цифры и дефис")
    if state not in STATES:
        die("state: " + " | ".join(STATES))
    text = " ".join(text.split())
    if not text:
        die("пустой текст")
    d = task_dir(task_id)
    if read_meta(d).get("closed"):
        die("задача %s закрыта" % task_id)
    line = "%s %s%s: %s\n" % (now(), state, " key=" + key if key else "", text)
    with open(d / "status.log", "a", encoding="utf-8") as f:
        f.write(line)
    print("CREW_STATUS " + line.strip())


def cmd_set(args):
    if len(args) < 2:
        die("crew.py set <id> key=value ...")
    d = task_dir(args[0])
    meta = read_meta(d)
    for pair in args[1:]:
        k, sep, v = pair.partition("=")
        if not sep or k not in ("branch", "worktree", "agent", "pr"):
            die("можно задать branch=, worktree=, agent=, pr= (%r)" % pair)
        meta[k] = v
    write_meta(d, meta)
    print("CREW_SET %s %s" % (args[0], " ".join(args[1:])))


def tasks(include_closed):
    base = root() / ".crew"
    if not base.is_dir():
        return []
    out = []
    for d in sorted(base.iterdir()):
        if (d / "meta.json").is_file():
            meta = read_meta(d)
            if include_closed or not meta.get("closed"):
                out.append((d, meta))
    return out


def cmd_board(args):
    brief = "--brief" in args
    rows, decisions = [], []
    for d, meta in tasks(include_closed=False):
        state, text, ts, open_items = fold(read_log(d))
        if meta["kind"] == "scout" and state == "done" and not (d / "report.md").is_file():
            text = "done без report.md: " + text
        rows.append((meta["id"], meta["kind"], state, meta.get("branch", ""), ts[:16], text))
        for s, key, body in open_items:
            decisions.append("%s%s [%s]: %s" % (meta["id"], " key=" + key if key else "", s, body))
    if not rows:
        print("CREW_EMPTY нет открытых задач")
        return
    if brief:
        print("Открытые задачи менеджера (.crew, подробно: python3 .agents/scripts/crew.py board):")
        for r in rows:
            print("- %s (%s): %s %s" % (r[0], r[1], r[2], r[5][:120]))
    else:
        print("| задача | вид | состояние | ветка | когда | последнее |")
        print("|---|---|---|---|---|---|")
        for r in rows:
            print("| %s |" % " | ".join(c.replace("|", "/") for c in r))
    if decisions:
        print("Открытые решения и блокеры:")
        for line in decisions:
            print("- " + line)


def cmd_close(args):
    if not args:
        die('crew.py close <id> [--discard "<кто разрешил и почему>"]')
    task_id, discard = args[0], ""
    if args[1:3] and args[1] == "--discard":
        discard = " ".join(args[2].split())
    d = task_dir(task_id)
    meta = read_meta(d)
    if meta.get("closed"):
        print("CREW_CLOSED %s (уже)" % task_id)
        return
    _, _, _, open_items = fold(read_log(d))
    reasons = []
    if open_items:
        reasons.append("открыто решений и блокеров: %d" % len(open_items))
    if meta["kind"] == "scout":
        if not (d / "report.md").is_file():
            reasons.append("нет report.md")
    else:
        reason = unlanded(meta)
        if reason:
            reasons.append(reason)
    if reasons and not discard:
        print("CREW_REFUSED %s: %s. Влейте работу или получите явное разрешение человека "
              "на --discard." % (task_id, "; ".join(reasons)))
        sys.exit(1)
    meta["closed"] = now()
    if discard:
        meta["discarded"] = discard
    write_meta(d, meta)
    wt = meta.get("worktree")
    print("CREW_CLOSED %s%s" % (task_id, " (discard: %s)" % discard if discard else ""))
    if wt and Path(wt).is_dir():
        print("CREW_CLEANUP копию можно убрать: git worktree remove %s" % wt)


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__.strip())
        return
    commands = {"new": cmd_new, "status": cmd_status, "set": cmd_set, "board": cmd_board, "close": cmd_close}
    if argv[0] not in commands:
        die("неизвестная команда %s (crew.py --help)" % argv[0])
    commands[argv[0]](argv[1:])


if __name__ == "__main__":
    main(sys.argv[1:])
