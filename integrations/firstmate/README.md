# firstmate: «дистрибутив агента» (отдельная установка, не часть базы)

Источник: https://github.com/kunchenguid/firstmate (MIT). Это не библиотека, а целый репозиторий со своим `AGENTS.md` (около 48 КБ), хуками и политиками: вы запускаете в нём `claude`, и «первый помощник» поднимает и контролирует команду кодирующих агентов, у каждого свой git worktree и сессия tmux.

## Установка (отдельно от проектов)
```bash
gh auth login
git clone https://github.com/kunchenguid/firstmate ~/AntiGravity/firstmate
cd ~/AntiGravity/firstmate && claude
```
Нужны git, `gh`, tmux, macOS или Linux. Проекты клонируются внутрь его `projects/`. Смешивать с `template/` нельзя: его `AGENTS.md` назначает агенту роль капитана флота.

## Что взято в базу
| Из firstmate | Куда попало |
|---|---|
| `skills/stow` (дословно) | `template/.agents/skills/stow`: сбор долговременных знаний сессии в заметки с затуханием |
| `diagnostic-reasoning` (обобщено) | `template/.agents/skills/diagnostic-reasoning` |
| `ask-user-authority` (обобщено) | `template/.agents/rules/review-findings.md` |
| `firstmate-coding-guidelines`: дерево размещения знаний, один владелец, дисциплина размера | `template/.agents/rules/knowledge-placement.md` |
| `.no-mistakes.yaml` и урок про `commands.test` | `integrations/no-mistakes/README.md` |
| Контракт оркестратора (`AGENTS.md` §1, 7-9, 11; `bin/fm-brief.sh`) на примитивах Claude Code | skill `manager`, `.agents/scripts/crew.py`, субагенты: человек говорит только с менеджером; задачи ship/scout; бриф «слова человека» отдельно от спецификации; статусы `working/needs-decision/blocked/paused/done/failed/resolved` в журнале `.crew/`, решение открыто до `resolved` с тем же ключом; запрет убирать невлитую работу; слияние только по слову человека; разговор итогами, а не механикой; восстановление после перезапуска с диска (хук SessionStart) |

## Что не взято и почему
Наблюдатель на bash без токенов, ограждения turn-end, адаптеры harness и бэкендов (tmux, Herdr, Zellij), пул worktree treehouse, бэклог tasks-axi и выбор агента по квотам, secondmates, Relay: это работа с флотом, который живёт дольше одной сессии. В базе работники это фоновые субагенты одной сессии: закрыли сессию, остановились и они (работа сохраняется в копиях и журнале). Нужен экипаж, который работает часами без открытой сессии: ставьте firstmate отдельно, инструменты: `new-project --tools firstmate`.
