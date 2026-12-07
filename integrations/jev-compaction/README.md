# Jev-компакция контекста (OpenRouter)

Форк [tamaratran/fast-jev-compaction](https://github.com/tamaratran/fast-jev-compaction) (MIT, версия 0.3.0), переведённый с ключа TypeSafe на OpenRouter. Оригинальное описание: `UPSTREAM-README.md`.

## Как это работает
Обычная компакция просит LLM написать резюме: медленно, и детали теряются. Здесь Jev **ничего не пишет**. Он оценивает каждый вызов инструмента и его результат вопросами «ещё нужен?» и «нужен дословно?»; ненужное удаляется или обрезается до 300 символов, а тексты пользователя и ассистента не трогаются никогда. Первое и 6 последних сообщений защищены. Если Jev упал, ключа нет или экономия меньше 25%, срабатывает штатная компакция Claude Code, так что хуже, чем без плагина, не будет.
Автозапуск: при заполнении контекста на 60% плагин сам вызывает компакцию.

## Что изменено относительно оригинала
| Файл | Изменение |
|---|---|
| `src/request.ts` | URL `https://openrouter.ai/api/alpha/decisions`, модель `typesafe/jev-1.13` (формат вопросов и ответов у обоих API совпадает) |
| `hooks/fast-jev.ts`, `src/client.ts` | ключ из `OPENROUTER_API_KEY` (запасной вариант `TYPESAFE_API_KEY`) |
| `.claude-plugin/plugin.json` | название и значения по умолчанию |
| `tests/` | ожидания обновлены; 29 тестов и typecheck проходят (проверено в копии с `npm ci`) |

## Важные оговорки
- **Экспериментальная функция Claude Code.** Плагин использует «function hooks» (early access), включаемые `CLAUDE_CODE_ENABLE_FUNCTION_HOOKS=1`; типы сгенерированы для Claude Code 2.1.274, у вас 2.1.296. Совместимость с вашей версией я **не проверял**: проверка возможна только запуском. Формат может измениться в любом релизе.
- **Реальный OpenRouter не вызывался**, только тесты с подделкой.
- Приватность: в OpenRouter уходит вся история сессии (с короткими пометками вместо вывода инструментов). Это больше, чем отправляет судья. Не включайте на проектах с чувствительными данными.
- Ключ: у функциональных хуков нет доступа к `.env`, который читает судья. Используйте либо `OPENROUTER_API_KEY` в `env` настроек, либо sensitive-опцию плагина `apiKey`, которую Claude Code спросит при установке.
- Плагин **не входит в `template/`** и не копируется `bootstrap.sh`: он требует Node, флага early access и осознанного согласия на отправку истории.

## Пробный запуск (ничего не устанавливает глобально)
```bash
cd ~/AntiGravity/<проект>
export OPENROUTER_API_KEY="..."   # только в этом терминале
CLAUDE_CODE_ENABLE_FUNCTION_HOOKS=1 claude --plugin-dir ~/AntiGravity/new.project/integrations/jev-compaction
```
Затем `/compact`: должен появиться toast `kept N/M messages, no summary (...)` либо `fallback to built-in summary (...)` с причиной. Если ни того ни другого нет, ваша версия не поддерживает function hooks, и плагин просто не работает.

## Постоянная установка
```bash
CLAUDE_CODE_ENABLE_FUNCTION_HOOKS=1 claude plugin marketplace add ~/AntiGravity/new.project/integrations/jev-compaction
claude plugin install fast-jev-compaction@fast-jev-compaction
```
Флаг нужно будет добавить в `env` вашего `~/.claude/settings.json`. Я его не менял: это ваша глобальная конфигурация.

## Настройка
Параметры из `plugin.json` (`keepThreshold` 0.5, `compactAtPercent` 60, `minReductionRatio` 0.25 и др.) описаны в `UPSTREAM-README.md`. Для осторожного старта поднимите `keepThreshold` до 0.4: Jev будет удалять меньше.
