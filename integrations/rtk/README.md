# RTK: сжатие вывода команд

Источник: [rtk-ai/rtk](https://github.com/rtk-ai/rtk), skill `rtk-cli-optimize` из Asmadey/skills. Проверено на rtk 0.49.0.

В `template/.claude/settings.json` стоит хук `PreToolUse` для Bash:
```
command -v rtk >/dev/null 2>&1 && rtk hook claude || true
```
Он переписывает команду (`git status` → `rtk git status`, `pytest` → `rtk pytest`) и ничего не разрешает сам: запрос разрешения и остальные хуки базы работают как раньше, причём проверяют исходную команду. Нет `rtk`: хук молчит.

Что не затронуто: ворота (`harness/ci.py`) и Stop-хук запускают команды сами, мимо RTK, поэтому маркеры `UNIT_PASSED tests=N` и счётчик тестов не сжимаются.

Подключение сделано на уровне проекта, а не через `rtk init -g`: глобальный хук менял бы поведение во всех ваших проектах. Экономия: `rtk gain`. Полный текст упавшей команды: `rtk recall <id>`.
