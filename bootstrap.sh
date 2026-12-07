#!/usr/bin/env bash
# Usage: ./bootstrap.sh /path/to/new-project ["test command"]
# Копирует базу в новый проект, не перезаписывая существующие файлы.
set -euo pipefail
SRC="$(cd "$(dirname "$0")/template" && pwd)"
DST="${1:?usage: bootstrap.sh <target-dir> [test-command]}"
TEST_CMD="${2:-}"
mkdir -p "$DST"
cd "$DST"
# MIGRATE=1: существующий CLAUDE.md становится AGENTS.md. Правила живут только в AGENTS.md:
# Claude Code читает его сам, когда в проекте нет CLAUDE.md.
if [ "${MIGRATE:-0}" = "1" ] && [ -f CLAUDE.md ] && [ ! -f AGENTS.md ]; then
  mv CLAUDE.md AGENTS.md
  echo "MIGRATE: CLAUDE.md переименован в AGENTS.md"
fi
# NEW_PROJECT_PROFILE=<файл профиля>|core|all: ставится только ядро и выбранные модули (wizard/apply.py, каталог
# wizard/catalog.json), профиль остаётся в .agents/profile.json. Без переменной копируется весь шаблон.
# В обоих случаях существующее не затирается; .env (ключ OpenRouter) копируется намеренно, он в .gitignore проекта.
case "${NEW_PROJECT_PROFILE:-}" in
  "")   (cd "$SRC" && tar --exclude='*.key' --exclude='.DS_Store' --exclude='__pycache__' -cf - .) | tar -xkf - 2>/dev/null || true
        # сторонние навыки, которые раньше лежали в template/, теперь берутся у авторов (docs/THIRD_PARTY.md)
        python3 "$SRC/../wizard/apply.py" plain-externals "$DST" ;;
  core) python3 "$SRC/../wizard/apply.py" copy "$DST" --core ;;
  all)  python3 "$SRC/../wizard/apply.py" copy "$DST" --all ;;
  *)    python3 "$SRC/../wizard/apply.py" copy "$DST" --profile "$NEW_PROJECT_PROFILE" ;;
esac
if [ -n "$TEST_CMD" ]; then
  python3 - "$TEST_CMD" <<'PY'
import sys,re
p=".agents/hooks/stop_tests_must_pass.py"
s=open(p).read()
s=re.sub(r'^TEST_COMMAND = ".*"$', 'TEST_COMMAND = ' + repr(sys.argv[1]).replace("'", '"'), s, count=1, flags=re.M)
open(p,"w").write(s)
PY
fi
[ -f .env ] && chmod 600 .env
[ -d .git ] || git init -q
echo "OK: база установлена в $DST"
