---
name: codex-plugin-cc
description: Delegate a coding task, a second-opinion review or a stuck problem to the OpenAI Codex CLI from this session, then verify what came back. Use when asked to run something "через Codex", to get an independent review from a competing model, or as Worker 2 of `code-reviewer`. Triggers - /codex, "codex", "делегируй в Codex", "второе мнение".
argument-hint: "<task or review instructions>"
---

# Codex CLI (codex-plugin-cc)

Адаптация `dev/codex-plugin-cc` из Asmadey/skills. Здесь только то, что работает с одним установленным `codex` CLI; полный плагин OpenAI (фоновые задачи, `/codex:review`, `/codex:rescue`) ставится отдельно, см. ниже.

## Проверка
`codex --version`. Нет команды: скажите человеку, что Codex не установлен (`npm install -g @openai/codex`, затем `codex login`), и продолжайте без него. Не ставьте сами.

## Три режима
| Задача | Команда |
|---|---|
| Независимое ревью текущих изменений | `codex review "<инструкция>"` |
| Ревью диффа против main, только чтение | `git diff origin/main...HEAD \| codex exec --sandbox read-only "<нейтральный промпт>" -` |
| Делегировать задачу с правками в отдельном worktree | `codex exec --worktree --sandbox workspace-write "<бриф>"` |

`-o <файл>` сохраняет последний ответ, `--json` даёт события построчно. Долгий запуск уводите в фон и читайте результат из файла.

## Правила
- **Бриф, а не пересказ чата.** Задача, почему, область, ограничения, критерий готовности и команда проверки (шаблон в skill `manager`).
- **Нейтральный промпт для ревью.** Не подсказывайте, какой баг искать: наводящий вопрос рождает выдуманные находки.
- **Ничего не принимается на слово.** Дифф от Codex читается, ворота (`python3 harness/ci.py --quick`) запускаются заново в этой сессии.
- **Песочница по умолчанию.** `--dangerously-bypass-approvals-and-sandbox` не использовать. Запись только через `--worktree` или в ветке задачи.
- Codex работает по тому же `AGENTS.md`. Секреты в промпт не вставляются.

## Полный плагин (по желанию человека)
```
claude plugin marketplace add openai/codex-plugin-cc
claude plugin install codex@openai-codex
```
Это установка внешнего кода: сначала аудит через skill `skillspector`.
