---
name: where
description: "Где мы сейчас - фаза, задачи, ворота, незакрытые решения. Использовать, когда человек пишет /where."
---
Собери короткий статус, ничего не меняя: фазы из раздела Kickoff в `NOTES.md`; активная веха из `docs/ROADMAP.md` и задачи (`python3 .agents/scripts/tasks.py list`, `tasks.py next`); последняя запись `docs/PROGRESS.md`; решения со статусом revisit в `docs/DECISIONS.md`; уточнения с итогом pending в `.agents/refinements.md`; ветка, незакоммиченное и последние 5 коммитов; открытые PR и задачи (`gh pr list`, `gh issue list`, если есть remote); `python3 harness/ci.py --quick`; есть ли `.agent-stop`.

Формат: одна строка «где мы», таблица задач, решения за мной, что не проверено.
