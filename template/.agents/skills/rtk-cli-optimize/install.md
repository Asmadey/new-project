# RTK: установка и подключение

## Установка
| Способ | Команда |
|---|---|
| macOS, Homebrew (рекомендуется) | `brew install rtk` |
| Из исходников | `cargo install --git https://github.com/rtk-ai/rtk` (не `cargo install rtk`: на crates.io под этим именем другой пакет) |
| Windows | `winget install rtk-ai.rtk` |
| Готовые сборки | https://github.com/rtk-ai/rtk/releases |

Проверка: `rtk --version`, затем `rtk gain`.

## Подключение в этой базе
Ничего делать не нужно: в `.claude/settings.json` проекта уже стоит хук `PreToolUse` для Bash, который вызывает `rtk hook claude`. Он переписывает `git status` в `rtk git status` и подобное, а разрешения не выдаёт. Нет `rtk` в PATH: хук молча ничего не делает.

Глобально для всех проектов (решает человек): `rtk init -g`. Другие агенты: `rtk init -g --agent cursor`, `rtk init -g --codex`, `rtk init --agent antigravity`.

## Настройка
Файл: `~/Library/Application Support/rtk/config.toml` (macOS), `~/.config/rtk/config.toml` (Linux).
```toml
[hooks]
exclude_commands = ["curl", "playwright"]   # не переписывать

[retriever]
mode = "sqlite"   # где хранится полный вывод для `rtk recall`

[telemetry]
enabled = false
```

## Отключение
Убрать хук с `rtk hook claude` из `.claude/settings.json` проекта. Глобальную установку снимает `rtk init -g --uninstall`.
