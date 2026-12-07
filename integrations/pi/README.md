# Pi: серверное сжатие контекста OpenAI (опционально)

**Не входит в `template/` и не копируется `bootstrap.sh`.** Нужно только если проект ведётся в агенте Pi с моделями OpenAI. Для Claude Code не применимо.

Источник: https://github.com/algal/pi-openai-server-compaction (MIT, экспериментальный, прочитан 2026-10-12).

## Что делает
Заменяет сжатие контекста Pi на серверное сжатие OpenAI Responses (`POST /v1/responses`). Результат: непрозрачный зашифрованный элемент плюс переносимое текстовое резюме для других моделей.

## Требования
- Node 22+
- Pi `>=0.80.9 <0.81.0`
- Рабочая авторизация Pi для модели `openai/*` или `openai-codex/*`

## Установка (в конкретном проекте)
```bash
pi install -l git:github.com/algal/pi-openai-server-compaction
```
Конфиг: `.pi/openai-server-compaction.json` (проект) или `~/.pi/agent/openai-server-compaction.json` (глобально). Быстро выключить: `PI_OPENAI_SERVER_COMPACTION_ENABLED=0`.

## Компромиссы (по данным автора)
- Для `openai/*` `store: true`: OpenAI хранит данные разговора. Не включать для чувствительных проектов.
- Точный recall 78% против 48% у стандартного компактора, но в 4,58 раза больше токенов на сжатие.
- Переключение провайдера возвращает к текстовому резюме.
- Расход на сжатие пока не попадает в `get_session_stats()`.

## Для Claude Code вместо этого
`NOTES.md` + хук `session_start_context` и skill `claude-mem:handoff` перед сжатием или сменой сессии.
