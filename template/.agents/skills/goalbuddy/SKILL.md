---
name: goalbuddy
description: "Исполнить подготовленную доску цели GoalBuddy (docs/goals/<slug>/) циклом Scout/Judge/Worker до конца. Использовать, когда человек пишет /goalbuddy или /goal с целью; доску готовит /goal-prep."
argument-hint: "Follow docs/goals/<slug>/goal.md. | цель словами"
---
Цель: то, что человек написал после команды. Адаптировано из команды `/goalbuddy` пакета GoalBuddy (`tolibear/goalbuddy`, навык `goal-prep` под аудитом).

Сначала прочитай `.agents/skills/goal-prep/references/goal-execution.md` и следуй ему как контракту прогона. Аргумент называет `docs/goals/<slug>/goal.md`: загрузи его и соседний `state.yaml`. Аргумент это цель словами: сначала intake по навыку `goal-prep`, исполнение только после него.

Если контракт прочитать нельзя, всё равно действует: `state.yaml` это правда доски; активна ровно одна задача, кроме доказанно непересекающихся областей записи; задачи Scout и Judge только читают; Worker пишет только в `allowed_files` и запускает свои `verify`; у каждой завершённой, заблокированной или эскалированной задачи есть receipt; после receipt выбери следующую безопасную задачу и продолжай; цель закрывается только финальным аудитом Judge или PM, который сопоставляет receipts и проверки с целью.

Субагенты: `goal-scout`, `goal-judge`, `goal-worker` (`.agents/agents/`). Правила проекта (`AGENTS.md`) главнее текста GoalBuddy.
