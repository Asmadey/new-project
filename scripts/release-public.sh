#!/usr/bin/env bash
# Выпуск публичной версии базы: один коммит в локальном клоне публичного репозитория.
#
#   scripts/release-public.sh <папка клона публичного репозитория> [ref]
#
# ref по умолчанию main. Шаги: `git archive <ref>` во временную папку, минус список EXCLUDE ниже;
# проверки (gitleaks = 0 находок, нет личных путей /Users/, нет .env кроме .env.example, тесты зелёные
# внутри выгрузки); затем содержимое клона заменяется выгрузкой и коммитится одним коммитом
# "Release <дата> (<sha>)". Скрипт НИКОГДА не делает push: публикует человек.
# Любая проверка не прошла: клон не тронут, выход 1. Переменные: RELEASE_SRC (репозиторий-источник,
# по умолчанию тот, где лежит скрипт), RELEASE_SKIP_TESTS=1 (только для тестов самого скрипта).
set -euo pipefail

die() { echo "RELEASE_FAILED: $*" >&2; exit 1; }

# Что не уходит в публичную выгрузку. Каждая строка: путь (папка с '/' на конце) и причина.
EXCLUDE=(
  "docs/PROGRESS.md|внутренний журнал разработки: ссылки на приватные репозитории, PR и пробные прогоны"
  "docs/skill-refactor/|рабочие заметки рефакторинга навыков, не документация продукта"
  ".claude/settings.json|разрешения агента владельца для работы над самой базой, не часть продукта"
  ".mcp.json|MCP-конфиг владельца для работы над самой базой (у проектов свой, в template/)"
  "integrations/jev-compaction/types/claude-code.d.ts|сгенерирован Claude Code (/plugin-types), условия распространения не заявлены; пересоздаётся командой /plugin-types"
)
# wizard/audits/ остаётся: это доказательства аудита внешних навыков, на них ссылается каталог.

# Файлы, где /Users/ допустим: не личный путь, а шаблон или пример.
USERS_ALLOW=(
  "global/hooks/deny_dangerous.py"                                   # регулярное выражение домашних папок
  "integrations/jev-compaction/tests/fast-jev-compaction.test.ts"   # фиктивный путь /Users/x/ в тесте
  "scripts/release-public.sh"                                        # сам шаблон проверки
  "tests/test_release.py"                                            # фиктивный путь /Users/bob/ в тесте проверки
)

[ $# -ge 1 ] || die "usage: $0 <папка клона публичного репозитория> [ref]"
DEST="$1"; REF="${2:-main}"
SRC="${RELEASE_SRC:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"

[ -d "$DEST/.git" ] || die "$DEST не git-репозиторий (сначала git init -b main или git clone публичного)"
DEST="$(cd "$DEST" && pwd)"
[ "$(cd "$SRC" && pwd -P)" != "$(cd "$DEST" && pwd -P)" ] || die "папка назначения совпадает с источником"
[ -z "$(git -C "$DEST" status --porcelain)" ] || die "в $DEST есть незакоммиченные изменения"
SHA="$(git -C "$SRC" rev-parse --verify "$REF^{commit}")" || die "нет ref $REF в $SRC"
command -v gitleaks >/dev/null || die "нужен gitleaks (brew install gitleaks)"

WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
OUT="$WORK/export"; mkdir -p "$OUT"
git -C "$SRC" archive --format=tar "$SHA" | tar -x -C "$OUT"

for entry in "${EXCLUDE[@]}"; do
  path="${entry%%|*}"
  [ -e "$OUT/${path%/}" ] || die "исключение $path не найдено в $REF: список EXCLUDE устарел, поправьте его"
  rm -rf "${OUT:?}/${path%/}"
done

# 1. Секреты.
gitleaks dir --redact --no-banner --exit-code 1 "$OUT" >"$WORK/gitleaks.log" 2>&1 \
  || { cat "$WORK/gitleaks.log" >&2; die "gitleaks нашёл секреты"; }
echo "CHECK_OK gitleaks: 0 находок"

# 2. Личные пути.
bad="$(cd "$OUT" && grep -rIl -e '/Users/' -e 'Users-[A-Za-z]' . | sed 's|^\./||' | sort || true)"
for ok in "${USERS_ALLOW[@]}"; do bad="$(printf '%s\n' "$bad" | grep -vxF "$ok" || true)"; done
[ -z "$bad" ] || die "личные пути /Users/ в файлах: $(echo $bad)"
echo "CHECK_OK личных путей нет"

# 3. Файлы окружения.
envs="$(cd "$OUT" && find . -name '.env*' ! -name '.env.example' | sed 's|^\./||')"
[ -z "$envs" ] || die "файлы окружения в выгрузке: $(echo $envs)"
echo "CHECK_OK .env нет (кроме .env.example)"

# 4. Тесты внутри выгрузки.
if [ "${RELEASE_SKIP_TESTS:-0}" != "1" ]; then
  if python3 -c 'import pytest' 2>/dev/null; then run=(python3 -m pytest -q -p no:cacheprovider tests); else run=(python3 -m unittest discover -s tests); fi
  # Прогон в копии: кэши и следы тестов в выгрузку не попадают.
  # Часть тестов читает `git ls-files`: копия становится репозиторием, как клон публичного.
  cp -R "$OUT" "$WORK/testrun"
  git -C "$WORK/testrun" init -q -b main
  git -C "$WORK/testrun" add -A -f   # -f: глобальные исключения машины (например .bb/) не должны выкинуть файлы выгрузки
  git -C "$WORK/testrun" -c user.name=release -c user.email=release@localhost commit -q -m export
  (cd "$WORK/testrun" && "${run[@]}") >"$WORK/tests.log" 2>&1 || { tail -40 "$WORK/tests.log" >&2; die "тесты в выгрузке упали"; }
  echo "CHECK_OK тесты: $(tail -1 "$WORK/tests.log")"
fi

# Замена содержимого клона выгрузкой и один коммит. Без push.
git -C "$DEST" ls-files -z | (cd "$DEST" && xargs -0 rm -f --)
find "$DEST" -mindepth 1 -maxdepth 1 ! -name .git -exec rm -rf {} +
(cd "$OUT" && tar -cf - .) | (cd "$DEST" && tar -xf -)
git -C "$DEST" add -A -f   # выгрузка содержит только файлы из git archive: игнор-правила машины к ней не относятся
if git -C "$DEST" diff --cached --quiet; then echo "RELEASE_NOOP: выгрузка совпадает с последним коммитом $DEST"; exit 0; fi
git -C "$DEST" commit -q -m "Release $(date -u +%Y-%m-%d) (${SHA:0:12})"
echo "RELEASE_OK $(git -C "$DEST" rev-parse --short HEAD) files=$(git -C "$DEST" ls-files | wc -l | tr -d ' ') source=${SHA:0:12} dest=$DEST"
echo "Push не делался. Проверьте и опубликуйте сами: git -C $DEST push"
