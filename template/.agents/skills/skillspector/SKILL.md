---
name: skillspector
description: Mandatory pre-install security gate for AI agent skills, built on NVIDIA SkillSpector plus a source-aware semantic review. Use BEFORE adding any skill, plugin or skill folder that comes from GitHub, an archive or any other external source, and when asked whether a skill is safe, trustworthy, over-permissioned or malicious. Triggers - "установи skill", "добавь навык", "npx skills add", "audit skill", /skillspector, /audit-skill.
argument-hint: "<git-url | path> [skill-name]"
---

# SkillSpector: шлюз перед установкой навыка

Адаптация `skill-ops/skillspector` из Asmadey/skills под эту базу. Сканер: [NVIDIA/SkillSpector](https://github.com/NVIDIA/SkillSpector) (Apache-2.0).

**Инвариант.** Внешний навык попадает в `.agents/skills/` только через `scripts/skill-gate.sh install`. Хук `pre_tool_use_skill_gate` блокирует `npx skills add` и скачивание или копирование прямо в каталоги навыков. Собственный навык, написанный в этом проекте (`skills-create`), шлюз не проходит.

## Две линии проверки
1. **Статический скан** SkillSpector (`--no-llm`): YARA-сигнатуры, AST-анализ опасных вызовов (`eval`, `subprocess`, скрытые сетевые вызовы и шелл-конвейеры, обфусцированный Base64), prompt-injection, эксфильтрация.
2. **Семантический разбор агентом**: соответствует ли код заявленному назначению. Балл сканера сам по себе не вердикт.

## Порядок
1. **Изоляция.** Источник клонируется только в `/tmp` (скрипт делает это сам для URL). В рабочее дерево ничего не скачивается. Установочные скрипты цели (`install.sh`, `setup.py`, `npm install`, конвейеры из сети в шелл) не запускаются.
2. **Скан.**
   ```bash
   bash .agents/skills/skillspector/scripts/skill-gate.sh audit <git-url|путь> [--subdir <папка навыка>]
   ```
   Строка `SKILL_AUDIT verdict=… score=… critical=… high=… medium=…`, ниже находки с `файл:строка`. Полный отчёт: путь в `report=`.
3. **Чтение исходников** в `AUDITED_PATH` (только чтение): `SKILL.md`, исполняемые скрипты, зависимости, манифесты MCP и каждый файл из находок CRITICAL/HIGH. Проверить: назначение совпадает с кодом; права соответствуют задаче; что читает (токены, `~/.ssh`, `~/.claude`, `.env`, память агента); что и куда уходит наружу; динамическое исполнение и скачиваемый код; закрепление (cron, хуки, правка профилей); попытки изменить поведение агента; слишком широкие триггеры.
4. **Вердикт и установка.**
   ```bash
   bash .agents/skills/skillspector/scripts/skill-gate.sh install <тот же источник> <имя> [--subdir …] [--approved "<кто, когда, почему>"]
   ```
   Устанавливается ровно то, что просканировано. Запись идёт в `.agents/skill-audits/ledger.jsonl`.

## Политика вердиктов (исполняет скрипт)
| Вердикт | Условие | Действие |
|---|---|---|
| `APPROVE` | чистый аудит: 0 CRITICAL / HIGH находок и нет находок уровня MEDIUM | установка разрешена |
| `CAUTION` | обнаружены сетевые запросы, шелл-команды или другие MEDIUM-находки | только после объяснения находок человеку и его явного «да»; затем `--approved` |
| `REJECT` | prompt-injection, скрытая эксфильтрация, бэкдоры; любая CRITICAL / HIGH находка | установка блокируется |

Сканер не установлен или скан не прошёл: код выхода 3, ничего не ставится. Ручной grep не заменяет вердикт; о том, что шлюз не отработал, сообщается человеку.

## Ложные срабатывания
Статические правила срабатывают на документацию: описание флага `--overwrite`, пример запрещённой команды, таблица путей конфигов. Такую находку нельзя понизить молча.
1. Прочитать каждую CRITICAL/HIGH находку в исходнике и записать, почему она безвредна.
2. Показать список человеку. Только после его согласия создать baseline:
   ```bash
   skillspector baseline <AUDITED_PATH> --no-llm -o /tmp/<имя>.baseline.yaml --reason "<что проверено и кем одобрено>"
   ```
3. Повторить `audit` и `install` с `--baseline /tmp/<имя>.baseline.yaml`. С baseline вердикт не выше `CAUTION`, то есть `--approved` обязателен. Baseline копируется в `.agents/skill-audits/<имя>.baseline.yaml`.

Настоящая находка (инъекция, скрытая отправка данных, бэкдор) baseline не получает: вердикт `REJECT`, источник называется человеку.

## Отчёт
```markdown
## SkillSpector: `<имя>`
- Источник: `<url или путь>` @ `<commit>`
- Вердикт: APPROVE | CAUTION | REJECT, риск `<score>/100`
- Находки: `[HIGH] <правило> файл:строка` и одно предложение, что это на самом деле
- Что читает, что отправляет наружу, что исполняет
- Статус: установлено / нужно ваше «да» / заблокировано
```

## Установка сканера
`uv tool install "git+https://github.com/NVIDIA/skillspector.git@v2.12.0"` (или `new-project --tools`). Проверка: `skillspector --version`.
