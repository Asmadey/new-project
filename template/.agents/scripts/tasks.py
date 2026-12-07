#!/usr/bin/env python3
"""tasks.py: бэклог проекта в docs/tasks.json (решение TD-001 в docs/DECISIONS.md). Без зависимостей.

  tasks.py add "<название>" --outcome "<результат для пользователя>" --accept "WHEN <условие> THEN <наблюдаемый результат>" [--accept ...]
           --check "<команда проверки>" [--milestone M1] [--after T-001 ...]
  tasks.py accept <id> "WHEN <условие> THEN <наблюдаемый результат>"
                                      добавить критерий в существующую задачу (формат как у --accept; `set` критерии не меняет)
  tasks.py list [--status todo|doing|review|done|blocked|dropped] [--milestone M1]
  tasks.py show <id>
  tasks.py set <id> key=value ...     status, pr, issue, notes, milestone, title, outcome, check
  tasks.py next                       первая todo по порядку файла, у которой все зависимости done
  tasks.py validate                   схема, ссылки, циклы; печатает TASKS_OK или TASKS_INVALID

Правила заполнения и обновления: docs/README.md. Здесь только механика.
- Один писатель: изменения идут под исключительной блокировкой docs/.tasks.lock; второй
  одновременный писатель получает TASKS_BUSY (код 3), а не портит файл. Запись атомарная
  (временный файл и rename). Пишет только основная сессия, работники в worktree не пишут.
- `status=done` требует `pr` (ссылка на PR или `commit <sha>`); `status=blocked` требует `notes`.
- Файл: переменная TASKS_FILE, иначе <корень git>/docs/tasks.json.
"""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

STATUSES = ("todo", "doing", "review", "done", "blocked", "dropped")
FIELDS = ("status", "pr", "issue", "notes", "milestone", "title", "outcome", "check")
ID_RE = re.compile(r"^T-\d{3,}$")
SCENARIO_RE = re.compile(r"\bWHEN\b.+\bTHEN\b", re.S)  # an acceptance criterion is a scenario: WHEN <condition> THEN <observable result>
MILESTONE_RE = re.compile(r"^M\d+$")


def die(msg, code=2):
    print("TASKS_ERROR " + msg, file=sys.stderr)
    sys.exit(code)


def path():
    if os.environ.get("TASKS_FILE"):
        return Path(os.environ["TASKS_FILE"])
    try:
        top = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, timeout=10)
        base = Path(top.stdout.strip()) if top.returncode == 0 and top.stdout.strip() else Path.cwd()
    except Exception:
        base = Path.cwd()
    return base / "docs" / "tasks.json"


def load(p):
    if not p.is_file():
        return {"schema": 1, "tasks": []}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except ValueError as e:
        die("%s не разбирается как JSON: %s" % (p, e))
    if not isinstance(data, dict) or not isinstance(data.get("tasks"), list):
        die("%s: ожидается объект с массивом tasks" % p)
    return data


class Writer:
    """Exclusive, non-blocking lock around read-modify-write; atomic replace on save."""

    def __init__(self, p):
        self.p = p

    def __enter__(self):
        import fcntl
        self.p.parent.mkdir(parents=True, exist_ok=True)
        self.lock = open(self.p.parent / ".tasks.lock", "w")
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            print("TASKS_BUSY другой процесс сейчас пишет %s; повторите после него. "
                  "Нужно несколько писателей: пересмотр TD-001 (кандидат SQLite)" % self.p, file=sys.stderr)
            sys.exit(3)
        self.data = load(self.p)
        return self.data

    def save(self):
        problems = check(self.data)
        if problems:
            die("изменение не сохранено, файл стал бы неверным: " + "; ".join(problems))
        tmp = self.p.with_name(self.p.name + ".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, self.p)

    def __exit__(self, *exc):
        self.lock.close()
        return False


def today():
    return time.strftime("%Y-%m-%d")


def by_id(data):
    return {t.get("id"): t for t in data["tasks"]}


def check(data):
    problems, seen = [], set()
    tasks = data.get("tasks", [])
    ids = {t.get("id") for t in tasks if isinstance(t, dict)}
    for i, t in enumerate(tasks):
        if not isinstance(t, dict):
            problems.append("задача #%d не объект" % i)
            continue
        tid = t.get("id", "?")
        if not ID_RE.match(str(tid)):
            problems.append("%s: id вида T-001" % tid)
        if tid in seen:
            problems.append("%s: id повторяется" % tid)
        seen.add(tid)
        if t.get("status") not in STATUSES:
            problems.append("%s: status из %s" % (tid, "|".join(STATUSES)))
        for field in ("title", "outcome", "check"):
            if not str(t.get(field, "")).strip():
                problems.append("%s: пустое поле %s" % (tid, field))
        if not isinstance(t.get("acceptance"), list) or not [a for a in t.get("acceptance", []) if str(a).strip()]:
            problems.append("%s: нет критериев приёмки (acceptance)" % tid)
        for n, crit in enumerate(t.get("acceptance") or [], 1):
            if str(crit).strip() and not SCENARIO_RE.search(str(crit)):
                problems.append("%s: критерий №%d не сценарий «WHEN <условие> THEN <наблюдаемый результат>»: %s" % (tid, n, str(crit).strip()[:50]))
        if t.get("milestone") and not MILESTONE_RE.match(str(t["milestone"])):
            problems.append("%s: milestone вида M1" % tid)
        for dep in t.get("depends_on", []) or []:
            if dep not in ids:
                problems.append("%s: зависимость %s не найдена" % (tid, dep))
        if t.get("status") == "done" and not str(t.get("pr", "")).strip():
            problems.append("%s: done без pr (ссылка на PR или commit <sha>)" % tid)
        if t.get("status") == "blocked" and not str(t.get("notes", "")).strip():
            problems.append("%s: blocked без notes (что блокирует)" % tid)
    # cycles in depends_on
    graph = {t.get("id"): list(t.get("depends_on", []) or []) for t in tasks if isinstance(t, dict)}
    state = {}

    def visit(node, trail):
        if state.get(node) == 1:
            problems.append("цикл зависимостей: " + " -> ".join(trail + [node]))
            return
        if state.get(node) == 2 or node not in graph:
            return
        state[node] = 1
        for dep in graph[node]:
            visit(dep, trail + [node])
        state[node] = 2

    for node in graph:
        visit(node, [])
    return problems


def flag_values(args, name):
    out, rest, i = [], [], 0
    while i < len(args):
        if args[i] == name and i + 1 < len(args):
            out.append(args[i + 1])
            i += 2
        else:
            rest.append(args[i])
            i += 1
    return out, rest


def cmd_add(args):
    accept, args = flag_values(args, "--accept")
    after, args = flag_values(args, "--after")
    outcome, args = flag_values(args, "--outcome")
    check_cmd, args = flag_values(args, "--check")
    milestone, args = flag_values(args, "--milestone")
    if len(args) != 1:
        die('tasks.py add "<название>" --outcome ... --accept ... --check ... [--milestone M1] [--after T-001]')
    p = path()
    w = Writer(p)
    with w as data:
        nums = [int(t["id"][2:]) for t in data["tasks"] if ID_RE.match(str(t.get("id", "")))]
        tid = "T-%03d" % (max(nums, default=0) + 1)
        data["tasks"].append({
            "id": tid, "title": args[0].strip(), "milestone": (milestone or [""])[-1],
            "status": "todo", "outcome": (outcome or [""])[-1].strip(), "acceptance": [a.strip() for a in accept],
            "check": (check_cmd or [""])[-1].strip(), "depends_on": after, "pr": "", "issue": "", "notes": "",
            "created": today(), "updated": today(),
        })
        w.save()
    print("TASK_ADDED %s" % tid)


def cmd_accept(args):
    if len(args) != 2:
        die('tasks.py accept <id> "WHEN <условие> THEN <наблюдаемый результат>"')
    tid, crit = args[0], args[1].strip()
    if not SCENARIO_RE.search(crit):
        die("критерий не сценарий «WHEN <условие> THEN <наблюдаемый результат>»: %s" % crit[:50])
    w = Writer(path())
    with w as data:
        t = by_id(data).get(tid)
        if not t:
            die("нет задачи %s" % tid)
        if t.get("status") in ("done", "dropped"):
            die("%s уже %s: критерий закрытой задачи не меняется, заведите новую задачу (tasks.py add)" % (tid, t["status"]))
        if crit in [str(a).strip() for a in t.get("acceptance") or []]:
            die("в %s уже есть такой критерий" % tid)
        t.setdefault("acceptance", []).append(crit)
        t["updated"] = today()
        w.save()
    print("TASK_ACCEPT %s criteria=%d" % (tid, len(t["acceptance"])))


def cmd_set(args):
    if len(args) < 2:
        die("tasks.py set <id> key=value ...")
    w = Writer(path())
    with w as data:
        t = by_id(data).get(args[0])
        if not t:
            die("нет задачи %s" % args[0])
        for pair in args[1:]:
            k, sep, v = pair.partition("=")
            if not sep or k not in FIELDS:
                die("можно задать: %s (%r)" % (", ".join(FIELDS), pair))
            t[k] = v.strip()
        t["updated"] = today()
        w.save()
    print("TASK_SET %s %s" % (args[0], " ".join(args[1:])))


def cmd_list(args):
    status, args = flag_values(args, "--status")
    milestone, args = flag_values(args, "--milestone")
    data = load(path())
    rows = [t for t in data["tasks"] if (not status or t.get("status") in status)
            and (not milestone or t.get("milestone") in milestone)]
    if not rows:
        print("TASKS_EMPTY")
        return
    print("| id | веха | статус | задача | зависит от | PR |")
    print("|---|---|---|---|---|---|")
    for t in rows:
        print("| %s | %s | %s | %s | %s | %s |" % (t.get("id"), t.get("milestone", ""), t.get("status"),
              str(t.get("title", "")).replace("|", "/"), ", ".join(t.get("depends_on", []) or []), t.get("pr", "")))


def cmd_show(args):
    if not args:
        die("tasks.py show <id>")
    t = by_id(load(path())).get(args[0])
    if not t:
        die("нет задачи %s" % args[0])
    print(json.dumps(t, ensure_ascii=False, indent=2))


def cmd_next(args):
    data = load(path())
    index = by_id(data)
    for t in data["tasks"]:
        if t.get("status") == "todo" and all(index.get(d, {}).get("status") == "done" for d in t.get("depends_on", []) or []):
            print("TASK_NEXT %s %s" % (t["id"], t.get("title", "")))
            return
    doing = [t["id"] for t in data["tasks"] if t.get("status") in ("doing", "review")]
    print("TASK_NONE нет готовых к работе задач%s" % (" (в работе: %s)" % ", ".join(doing) if doing else ""))


def cmd_validate(args):
    p = path()
    data = load(p)
    problems = check(data)
    if problems:
        for line in problems:
            print("TASKS_INVALID " + line)
        sys.exit(1)
    counts = {s: sum(1 for t in data["tasks"] if t.get("status") == s) for s in STATUSES}
    print("TASKS_OK tasks=%d %s" % (len(data["tasks"]), " ".join("%s=%d" % kv for kv in counts.items() if kv[1])))


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__.strip())
        return
    commands = {"add": cmd_add, "accept": cmd_accept, "set": cmd_set, "list": cmd_list, "show": cmd_show, "next": cmd_next,
                "validate": cmd_validate}
    if argv[0] not in commands:
        die("неизвестная команда %s (tasks.py --help)" % argv[0])
    commands[argv[0]](argv[1:])


if __name__ == "__main__":
    main(sys.argv[1:])
