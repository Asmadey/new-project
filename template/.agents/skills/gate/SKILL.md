---
name: gate
description: "Прогнать ворота проекта и показать маркеры ступеней. Использовать, когда человек пишет /gate."
argument-hint: "[quick | full (по умолчанию) | mutations]"
---
Запусти ворота: `quick` это `python3 harness/ci.py --quick`, `full` или пусто это `python3 harness/ci.py`, `mutations` это `python3 harness/mutations/run.py`. Аргумент: то, что человек написал после команды.

Покажи строки-маркеры как есть (`STATIC_OK`, `UNIT_PASSED tests=N`, `*_SKIPPED`, `GATE_OK`/`GATE_FAILED`), сравни число тестов с `harness/floor.json`, перечисли пропущенные ступени. Красное не чини без просьбы: назови первую причину.

Как устроены ворота и почему им нельзя подыгрывать: `.agents/rules/gates.md`; прочитай его, прежде чем менять `harness/`, пороги или мутации.
