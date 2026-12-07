#!/usr/bin/env python3
"""sweep.py: механика режима review-sweep для /total-review (по мотивам машины review-sweep из
PrimeIntellect-ai/prime-agent, MIT). Раздачу ревьюеров ведёт агент, здесь только точная часть.

  sweep.py start [--base <ref>] [--threshold 15]
      Список изменённых файлов ветки против базы (merge-base с origin/HEAD, main или master;
      без неё HEAD~1). Удалённые, бинарные и сгенерированные файлы (lock-файлы, *.min.js, *.map)
      не ревьюятся по одному. Создаёт .crew/sweeps/<время>/files.json и печатает
      SWEEP_RUN dir=<папка> mode=sweep|single files=N skipped=M.
      mode=sweep, когда файлов больше порога: тогда по ревьюеру на файл.
  sweep.py merge <dir>
      Читает <dir>/files.json и ответы ревьюеров <dir>/<номер>.txt (номер = позиция файла в
      files.json, с 1). В каждом ответе одна строка `<путь>: <самая серьёзная проблема или clean>`.
      Печатает JSON {"issues": [{"file", "finding"}], "clean": N, "missing": [...], "malformed": [...]}.
      Код 1, если по какому-то файлу ответа нет или он не по формату: молчащий ревьюер не «чисто».
"""
import json
import re
import subprocess
import sys
import time
from pathlib import Path

GENERATED = re.compile(r"(^|/)(package-lock\.json|pnpm-lock\.yaml|yarn\.lock|uv\.lock|poetry\.lock|Cargo\.lock|"
                       r"Gemfile\.lock|composer\.lock|go\.sum)$|\.min\.(js|css)$|\.map$|(^|/)(dist|build|vendor)/")


def die(msg, code=2):
    print("SWEEP_ERROR " + msg, file=sys.stderr)
    sys.exit(code)


def git(*args):
    p = subprocess.run(["git", *args], capture_output=True, text=True, timeout=30)
    return p.returncode, p.stdout


def base_point(explicit):
    for ref in ([explicit] if explicit else ["origin/HEAD", "main", "master"]):
        code, out = git("merge-base", "HEAD", ref)
        if code == 0 and out.strip():
            return ref, out.strip()
    if explicit:
        die("нет общей истории с %s" % explicit)
    return "HEAD~1", "HEAD~1"


def cmd_start(args):
    base, threshold = "", 15
    while args:
        flag = args.pop(0)
        if flag == "--base" and args:
            base = args.pop(0)
        elif flag == "--threshold" and args and args[0].isdigit():
            threshold = int(args.pop(0))
        else:
            die("неизвестный аргумент %s" % flag)
    code, top = git("rev-parse", "--show-toplevel")
    if code != 0:
        die("не git-репозиторий")
    ref, point = base_point(base)
    code, numstat = git("diff", "--numstat", "--no-renames", "--diff-filter=d", point)
    if code != 0:
        die("git diff против %s не прошёл" % ref)
    files, skipped = [], []
    for line in numstat.splitlines():
        added, _, path = line.split("\t", 2)
        (skipped if added == "-" or GENERATED.search(path) else files).append(path)
    stamp, n = time.strftime("%Y%m%d-%H%M%S"), 1
    sweeps = Path(top.strip()) / ".crew" / "sweeps"
    sweeps.mkdir(parents=True, exist_ok=True)
    while True:  # two runs in the same second each get their own folder
        run = sweeps / (stamp if n == 1 else "%s-%d" % (stamp, n))
        try:
            run.mkdir()
            break
        except FileExistsError:
            n += 1
    mode = "sweep" if len(files) > threshold else "single"
    (run / "files.json").write_text(json.dumps({"base": ref, "mode": mode, "files": files, "skipped": skipped},
                                               ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("SWEEP_RUN dir=%s mode=%s files=%d skipped=%d" % (run, mode, len(files), len(skipped)))


def cmd_merge(args):
    if len(args) != 1:
        die("sweep.py merge <dir>")
    run = Path(args[0])
    try:
        files = json.loads((run / "files.json").read_text(encoding="utf-8"))["files"]
    except (OSError, ValueError, KeyError) as e:
        die("нет или битый %s/files.json: %s" % (run, e))
    issues, clean, missing, malformed = [], 0, [], []
    for n, path in enumerate(files, 1):
        answer = run / ("%d.txt" % n)
        if not answer.is_file():
            missing.append(path)
            continue
        lines = [l.strip() for l in answer.read_text(encoding="utf-8", errors="replace").splitlines() if l.strip()]
        prefix = path + ":"
        if len(lines) != 1 or not lines[0].startswith(prefix) or not lines[0][len(prefix):].strip():
            malformed.append(path)
            continue
        finding = lines[0][len(prefix):].strip()
        if finding.lower().rstrip(".") == "clean":
            clean += 1
        else:
            issues.append({"file": path, "finding": finding})
    print(json.dumps({"issues": issues, "clean": clean, "missing": missing, "malformed": malformed},
                     ensure_ascii=False, indent=2))
    sys.exit(1 if missing or malformed else 0)


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__.strip())
        return
    if argv[0] == "start":
        cmd_start(argv[1:])
    elif argv[0] == "merge":
        cmd_merge(argv[1:])
    else:
        die("неизвестная команда %s (sweep.py --help)" % argv[0])


if __name__ == "__main__":
    main(sys.argv[1:])
