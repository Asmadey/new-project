# Graft: граф кода в каждом новом проекте

Источник: [trailhq/Graft](https://github.com/trailhq/Graft) (MIT), пакет `@nanonets/graft`. Проверено на версии 0.18.0; на этом компьютере установлена 0.22.0 (2026-10-15).

## Что делает установщик
После копирования базы `new-project` запускает в проекте:
```bash
DO_NOT_TRACK=1 graft init --agents claude --no-global --no-statusline
```
| Флаг | Почему |
|---|---|
| `--agents claude` | без интерактивного выбора; другим агентам хватает `AGENTS.md` |
| `--no-global` | ничего не писать в `~/.claude` и `~/.codex`: эти настройки действовали бы на все ваши проекты |
| `--no-statusline` | проектный statusline скрыл бы ваш собственный из `~/.claude/settings.json` |

В проекте появляются: хуки Graft в `.claude/settings.json` (добавляются к хукам базы, те остаются), `.claude/helpers/graft-*.cjs`, skill `.agents/skills/graft/SKILL.md`, MCP-сервер в `.mcp.json`, каталог `graft/` (локальный кэш, в `.gitignore`). Граф строится без ключа и без сети (tree-sitter) и обновляется сам: перед каждым запросом и после хода, в котором менялся код.

Нет `graft` в PATH: установщик пишет `GRAFT_SKIPPED`, остальная база ставится. `new-project --tools` поставит его (`npm install -g @nanonets/graft`), повторный `new-project` в папке проекта подключит.

## Что знать
- **Телеметрия.** Graft шлёт анонимную статистику раз в сутки (список в `TELEMETRY.md` репозитория). На этом компьютере она уже выключена. На новом: `graft telemetry disable`.
- **Смысловые описания** (`graft build --deep`) требуют ключ модели и сами не запускаются.
- **Обновление:** `npm i -g @nanonets/graft@latest`, затем `graft init …` в проекте ещё раз (перезапишет только свои файлы).
- **Отключить в проекте:** убрать хуки с `graft-hooks.cjs` из `.claude/settings.json`, запись `graft` из `.mcp.json`. Установка без Graft: `NEW_PROJECT_NO_GRAFT=1 new-project`.
