# new-project: база для агентной разработки

Шаблон проекта для работы с ИИ-агентом (Claude Code, OpenCode, Pi, Codex): правила (`AGENTS.md`), защитные хуки, навыки, ворота проверки и бэклог.
Одна команда ставит его в папку проекта. Визард в браузере даёт выбрать агента и модули.
После установки `/kickoff` ведёт идею к первой задаче, а `/next` и `/ship` ведут задачи до PR.

## Установка одной командой
```bash
curl -fsSL https://raw.githubusercontent.com/Asmadey/new-project/main/install.sh | bash -s -- --setup
```
Команда клонирует базу в `~/.new-project`, ставит команду `new-project` в `~/.local/bin` и глобальные навыки `/new-project` и `/start` в `~/.agents/skills/` (для Claude Code ссылка в `~/.claude/skills/`) и регистрирует глобальный защитный хук Bash в `~/.claude/settings.json` (рядом остаётся копия `settings.json.new-project.bak`; отказаться: `NEW_PROJECT_NO_GUARD=1`). В проект она ничего не пишет. Скрипт можно сначала прочитать: та же ссылка без `| bash`.

Потом в папке проекта:
- в агенте: `/start`. Агент запускает визард (`new-project --wizard`), даёт ссылку на 127.0.0.1 с одноразовым токеном и ждёт, пока вы выберете агента, модули и навыки; после установки продолжает с `/kickoff`;
- в терминале: `new-project --wizard` (визард) или `new-project --no-wizard` (только ядро).

**Нужно:** `git`, `python3`, macOS или Linux. **По желанию:** `gh` (PR и CI из агента), `uv` (хуки на Python с зависимостями, `/qa`), `node` (навыки на JavaScript, линтеры фронтенда). Чего нет, установщик называет строкой `TOOL_MISSING` и продолжает.

**Лицензии.** Сторонние навыки и код в базе остаются под лицензиями авторов; список, источники и тексты лицензий: [docs/THIRD_PARTY.md](docs/THIRD_PARTY.md). Собственный код базы: [MIT](LICENSE).

## Как это работает

```mermaid
flowchart LR
  A["install.sh (new-project --wizard)<br/>или /start в агенте"] --> B["wizard/serve.py<br/>127.0.0.1, одноразовый токен"]
  B -->|выбор в браузере| C[".agents/profile.json"]
  C --> D["wizard/apply.py"]
  D --> E["файлы ядра и модулей"]
  D --> F[".claude/settings.json<br/>хуки и разрешения"]
  D --> G["ступени ворот<br/>harness.config.json"]
  D --> H[".agents/setup-queue.md"]
  E & F & G & H --> I["doctor<br/>не прошёл: откат"]
  I --> J["/kickoff"]
```

1. Сервер визарда показывает шаги из `wizard/catalog.json`.
2. Выбор сохраняется как профиль. `apply.py` копирует ядро и выбранные модули, собирает `settings.json`, `AGENTS.md`, `.agents/skills/INDEX.md`, ступени ворот и очередь настройки.
3. `doctor` проверяет проект. Хук, ссылка или строка на отсутствующий файл дают `DOCTOR_FAIL`, и установка откатывает созданное.
4. `/kickoff` сначала выполняет очередь настройки, потом ведёт идею по фазам.

## Быстрый старт
Всё ставится в текущую папку. Существующие файлы не перезаписываются. Перед установкой команда подтягивает свежую базу из GitHub.

Новый компьютер (нужен только `git`; `gh` не нужен, репозиторий публичный). Без `--setup` команда сразу ставит базу и в текущую папку:
```bash
curl -fsSL https://raw.githubusercontent.com/Asmadey/new-project/main/install.sh | bash -s -- --setup
```
Если `gh` стоит и вошёл в аккаунт, база клонируется через него; иначе обычным `git clone https://github.com/Asmadey/new-project.git`. Другой источник: `NEW_PROJECT_REPO=<owner/repo, URL или путь>`.

| Команда | Что делает |
|---|---|
| `/start` (в агенте) | агент запускает визард, даёт ссылку и ждёт установку. Глобальный навык, его ставит `new-project --setup` |
| `new-project --wizard [папка] [--open\|--no-open]` | визард в браузере на 127.0.0.1, ссылка с одноразовым токеном. Удалённо ссылку открывает `bb connect expose <порт>` |
| `new-project --profile <файл.json> [папка] [--dry-run]` | ядро и модули из профиля (`{"modules": ["manager", "unlazy"]}`). `--dry-run` только печатает план |
| `new-project --no-wizard [папка]` | только ядро (в `apply.py` это `--core`) |
| `new-project [папка] ["команда тестов"]` | весь шаблон без профиля, как раньше |
| `new-project --doctor [папка]` | проверить поставленный проект |
| `new-project --upgrade [--apply]` | обновить поставленный проект (ниже) |
| `new-project --tools [firstmate]` | поставить недостающие внешние инструменты |
| `new-project --prompt` | промпт для другого агента: «выполни `new-project --prompt` и следуй ему» (`agent/PROMPT.md`) |

`MIGRATE=1 new-project` переименует существующий `CLAUDE.md` в `AGENTS.md`. Все флаги и переменные: `new-project --help`.

Ключи в git не хранятся. Положите их в `template/.env` локальной копии базы (образец: `template/.env.example`). Установщик пишет `KEY_OK` или `KEY_MISSING` и копирует `.env` в проект.

## Визард
Сервер `wizard/serve.py` слушает только 127.0.0.1. Каждый запрос требует одноразовый токен из ссылки. Браузер может отправить только id модулей из каталога и короткие ответы; эндпоинта для произвольной команды нет. Сервер выключается через 2 минуты после установки или через 30 минут без запросов. Интерфейс: `wizard/ui/`.

![Шаг 1 визарда: выбор Harness (Claude Code, OpenCode, Pi, DeepSeek Harness)](docs/images/wizard-harness.png)

| Шаг | Что предлагает (**жирным**: включено по умолчанию) |
|---|---|
| Harness | выбор: **Claude Code**, OpenCode, Pi, DeepSeek Harness; модули: Pi, OpenCode, DeepSeek Harness |
| Оркестрация | **Встроенный /manager**, firstmate, OpenRig, DeepSeek Superagent; или «Без оркестратора» |
| Видение | 5 вопросов об идее, ответы в `VISION.md` вашими словами |
| Интерфейс | выбор: **Да, с интерфейсом**, Нет; модули: AI-агенты внутри продукта (CrewAI), Помочь выбрать стек |
| Стек | выбор: HTML + CSS + JS, TypeScript, **React для веба**, React Native / Expo, Prefab (Python), Помоги выбрать; модули: TypeScript, React для веба (Vercel), Expo, Публикация через EAS, Мобильные UX-паттерны, Prefab UI (Python) |
| Аннотация | **Lavish** |
| UI-библиотеки | **tastemaker**, hallmark, design-taste-frontend, **impeccable**, better-interface, shadcn/ui, Magic UI, React Native / Expo, GSAP, stageshow, scroll-craft, **Awwwards** |
| Добавки | **Трейсы в JSONL**, **Graft**, **context7**, **yt-ai-kb**, **RTK**, **Моды**, Prior art до кода, jev-miner, TokenEconomizer (эксп.) |
| Рассуждения | **unlazy**, **worktree-create**, **GoalBuddy**, no-mistakes, easement |
| QA | **Oxlint**, **E2E Playwright**, Фаззинг интерфейса (Bombadil), **Ревью второй моделью (Codex)**, Codex пишет приёмочные тесты, Десктоп-QA (agent-desktop) |
| Планирование | выбор: **Встроенный**, OpenSpec, Без каркаса; модули: Навыки OpenSpec, **grilling**, EGM, Plannotator |
| Скиллы | **stow**, **Supabase / Postgres**, /deploy, domain-modeling, loop-me, show-me, claude-handoff, reverse-engineer-anything, **pr**, before-and-after, pr-review-canvas, codebase-design, improve-codebase-architecture, prototype, risky-changes, handoff, retro |
| Безопасность | **Секреты и уязвимые зависимости в воротах (gitleaks + osv-scanner)**, **Jev-судья**, **deepsec**, Cybersecurity |
| Сводка | план установки, «Будет удалено», программы и ключи, кнопка «Установить» |

Шаги «Стек» и «UI-библиотеки» видны, только если выбран интерфейс. Навыки стека, UI-библиотеки и проверки QA показываются только для подходящего стека. Варианты, которых ещё нет в каталоге, видны с пометкой «появится позже».

![Шаг QA: правила кода, e2e, фаззинг, вторая модель](docs/images/wizard-qa.png)

Сводка показывает, что встанет, каких программ и ключей не хватает и сколько токенов займут описания навыков. При повторном запуске в ней же блок «Будет удалено». Кнопка «Установить» запускает `install.sh --profile`, лог идёт на странице.

![Шаг «Сводка»: план установки, программы на машине и ключи в .env](docs/images/wizard-summary.png)

## Что ставится
База делится на ядро и модули. Владелец каждого файла `template/` записан в `wizard/catalog.json`: у файла ровно один владелец (это проверяет `tests/test_wizard.py`). Ядро ставится всегда. Модуль ставится, только если он в профиле. По профилю собираются `.claude/settings.json` (без хуков на отсутствующие скрипты), `AGENTS.md` (без строк про невыбранное) и `.agents/skills/INDEX.md`.

### Хуки
В шаблоне 11 хуков в `.agents/hooks/`, подключены в `.claude/settings.json`. Полное описание: `docs/hooks-reference.md`. Нужен `uv`.

| Хук | Что делает | Чей |
|---|---|---|
| `pre_tool_use_stop` | `touch .agent-stop` блокирует каждый вызов инструмента, пока файл есть | ядро |
| `pre_tool_use_secrets` | блокирует чужие учётные данные машины и `rm -rf` | ядро |
| `pre_tool_use_protected` | блокирует правку защищённых файлов | ядро |
| `pre_tool_use_dependencies` | связи файлов; молчит, пока нет `.agents/hooks/dependencies.json` | ядро |
| `pre_tool_use_skill_gate` | блокирует установку навыка в обход `skill-gate.sh` | ядро |
| `session_start_context` | даёт агенту состояние на сейчас: ветка, `NOTES.md`, открытые задачи `/crew` | ядро |
| `stop_tests_must_pass` | не даёт закончить ход с красными тестами; выключен, пока `TEST_COMMAND` пуст | ядро |
| `stop_notify` | уведомление на рабочий стол, когда агент закончил | ядро |
| `pre_tool_use_judge` | семантический судья Jev: второй слой защиты (`integrations/jev/README.md`) | модуль `jev` |
| `pre_tool_use_prior_art` | без `PRIOR_ART.md` нельзя править код | модуль `prior_art` |
| `trace.py` | трейсы сессий в `traces/ГГГГ-ММ-ДД.jsonl`, значения из `.env` заменяются на `[REDACTED:ИМЯ]` | модуль `trace` |

Модули `rtk` и `unlazy` добавляют ещё два хука: сжатие вывода команд и Stop-хук, который не даёт закончить ход при невыполненных критериях в `GATES.md`.

Глобальный защитный хук. При первом запуске `new-project` кладёт `deny-dangerous.sh` в `~/.agents/hooks/` и добавляет одну запись в `~/.claude/settings.json`. Он действует во всех папках: рекурсивное удаление системы и домашней папки, `sudo rm`, запись на диск, скачанный скрипт в шелл, force-push и удаление веток, удаление репозиториев и секретов через `gh`, чтение менеджеров паролей и keychain. Тело heredoc считается данными, а heredoc, который уходит в шелл (`bash <<EOF`), проверяется как команды. Правила и тест (346 проверок в форматах Claude Code и Cursor): `global/hooks/`. Переустановить: `new-project --setup`. Отказаться: `NEW_PROJECT_NO_GUARD=1`.

### Ворота
`python3 harness/ci.py` прогоняет ступени по порядку. Команды ступеней лежат в `harness/harness.config.json`, готовые команды по стеку в `harness/stacks.json`. Пустая ступень не молчит: она пишет `<СТУПЕНЬ>_SKIPPED`, а последняя строка `GATE_OK ... skipped=<ступени>` называет пропущенное.

| Ступень | Что проверяет | `--quick` |
|---|---|---|
| static | линтер и форматер (Oxlint, Prettier; ruff). Модуль QA добавляет пресет `@cloudflare/oxlint-config` 0.2.0 | да |
| secrets | gitleaks по истории git и индексу, `--redact` (модуль безопасности) | да |
| tasks | бэклог: команда `validate` из контракта планирования | да |
| design | детектор дизайна impeccable, только для интерфейса | нет |
| unit | тесты и храповик `floor.json`: тестов не меньше порога | да |
| deps | osv-scanner по lockfile (модуль безопасности) | нет |
| e2e | Playwright (модуль QA) | нет |
| mutations | мутационный раннер | нет |

`.github/workflows/gate.yml` запускает те же ворота в CI. Действия закреплены по хешу коммита, токен только на чтение, gitleaks и osv-scanner ставятся со сверкой SHA-256.

### Контракт планирования
`.agents/planning.json` говорит, где лежат спецификация, бэклог и планы и какими командами с ними работать. Шаг «Планирование» выбирает каркас, установка пишет его контракт (`contract` в `wizard/catalog.json`) в `planning.json` и раздел «Каркас планирования» в `AGENTS.md`. `/kickoff`, `/next`, `/ship` и ворота берут пути и команды оттуда.

| Каркас | Документы | Бэклог | «Готово» |
|---|---|---|---|
| Встроенный (по умолчанию) | `docs/SPEC.md`, `docs/PLAN.md` | `docs/tasks.json` через `tasks.py` | `tasks.py set <id> status=done` |
| OpenSpec | `openspec/specs/` | изменение `openspec/changes/<id>/` | `openspec archive`; ворота зовут `openspec validate --all --strict` |
| Без каркаса | нет | нет, ступень бэклога пропускается | нет |

OpenSpec: семь навыков профиля core (`Fission-AI/OpenSpec`, тег 2.2.0) ставит визард, CLI `@fission-ai/openspec@2.2.0` ставится на `/kickoff` с `--ignore-scripts` и выключенной телеметрией.

### Очередь настройки
Визард ничего не ставит глобально. Пакеты npm, бинарники, плагины и ответы, которым нужен агент (стек, подтверждение видения), ложатся в `.agents/setup-queue.md`: точные версии, `--ignore-scripts`, сверка контрольных сумм. `/kickoff` выполняет очередь первой и каждую установку делает только после «да» человека. Внешние инструменты установщик только проверяет и пишет `TOOL_MISSING` с командой установки.

| Инструмент | Зачем |
|---|---|
| `graft` | граф кода: поиск по смыслу, кто вызывает, blast radius; `graft init` только в файлах проекта |
| `context7` (MCP) | версии и документация библиотек для `/stack-check`. Ключ `CONTEXT7_API_KEY` в `.env` проекта, заголовок собирает `.agents/scripts/context7_headers.py` |
| `rtk` | сжимает вывод команд для агента |
| `skillspector` | шлюз перед установкой навыков |
| `codex` | второе мнение в `/total-review` и `/codex` |
| `tmux` | работник менеджера в отдельном окне (необязательно) |
| Chrome + ключ Jev | `/qa`: агент jev-ultrafast идёт по сценариям, ставится через `uv` |
| `no-mistakes` | гейт перед PR, ставится вручную (`integrations/no-mistakes/`) |

## Внешние навыки: безопасность
Внешний навык ставится только через `skill-gate.sh`: клон в `/tmp`, скан SkillSpector, вердикт `APPROVE`, `CAUTION` или `REJECT`. Обходные пути закрывает хук `pre_tool_use_skill_gate`. SkillSpector входит в ядро и закреплён на 2.12.0; при другой версии `skill-gate.sh` пишет `SKILLSPECTOR_VERSION`. Ручной аудит: `/audit-skill <url>`.

Модули визарда ставят навыки из чужих репозиториев (`external`) и MCP-серверы (`mcp`) так:
1. В каталоге у каждого навыка закреплены коммит, путь, отпечаток содержимого (`tree_digest`), вердикт SkillSpector и, для `CAUTION`, причина одобрения.
2. Разобранные ложные срабатывания лежат в `wizard/audits/*.baseline.yaml`; журнал аудита навыков базы: `integrations/skillspector/README.md`.
3. Установка делает частичный клон в кэш `~/.new-project/cache` (одно хранилище на репозиторий, файлы приходят по запросу) и извлекает папку навыка через `git archive`, поэтому атрибуты коммита (`eol` и подобные) применяются как в полном клоне.
4. Отпечаток сверяется до записи в проект. Изменившийся навык не ставится.
5. MCP-серверы ставятся только с закреплённой версией (например, `awwwards-mcp@1.22.0`).

Так же ставятся и сторонние навыки, которые раньше лежали копией в `template/` (`goal-prep`, `tastemaker`, `stow`, `lavish`, `supabase` и другие, 15 штук; список и типы в [docs/THIRD_PARTY.md](docs/THIRD_PARTY.md)): визард берёт их из репозитория автора на том коммите, с которым совпадала копия. Установка без профиля (`new-project`) скачивает их тоже (`apply.py plain-externals`); без сети пишет `EXTERNAL_SKIPPED` и продолжает. После первой загрузки навыки лежат в кэше `~/.new-project/cache` и ставятся без сети.

Сверить отпечатки с GitHub: `NEW_PROJECT_NET_TESTS=1 python3 -m pytest tests/test_wizard.py -k real_externals`.

## Повторный запуск и удаление модулей
Повторный `/start` (или `new-project --profile <файл.json>`) в проекте с профилем сравнивает старый и новый выбор.

| Что | Как |
|---|---|
| Новые модули | добавляются. `settings.json` и `INDEX.md` пересобираются; правленный руками файл не трогается, новая версия ложится рядом как `*.wizard-new`. В `AGENTS.md` дописываются строки новых модулей |
| Снятые модули | удаляются: файлы, навыки и команды, хуки и разрешения в `settings.json`, строки `AGENTS.md`, ступени ворот, пункты очереди, записи в `.mcp.json`. Файлы ядра и других модулей не трогаются |
| Правленные файлы | манифест `.agents/profile.json` (поле `files`) хранит отпечатки при установке. Не совпал отпечаток: файл остаётся вместе с папкой навыка, в логе `REMOVE_KEPT`, в `--doctor` `DOCTOR_NOTE` |
| Другой каркас | контракт и раздел `AGENTS.md` меняются, если их не правили (иначе `planning.json.wizard-new`) |
| Сбой | после удаления идёт `doctor`; не прошёл: всё возвращается из журнала шагов |
| Программы на машине | brew, `npm -g`, `uv tool`, плагины не удаляются; строка `MACHINE_KEPT` подсказывает команду |

План без записи: `new-project --profile <файл.json> [папка] --dry-run`. `--no-wizard` модули не снимает. Проект, поставленный без профиля, удалять модули не умеет: в нём не записано, что ставила база.

## Обновление проекта
`new-project --upgrade` показывает, что изменится, и ничего не пишет; `--upgrade --apply` пишет. Файлы базы приводятся к текущей версии, недостающие добавляются, невыбранные модули не возвращаются. Правленный проектом файл заменяется, а его версия остаётся рядом как `<файл>.upgrade-bak` (строка `TEST_COMMAND` хука переносится сама). Состояние проекта (`AGENTS.md`, `docs/`, `NOTES.md`, `harness.config.json`, `floor.json`, `qa/`, `DESIGN.md`) и секреты не перезаписываются. После `--apply` сверьте дифф, удалите `*.upgrade-bak` и закоммитьте.

## Агенты
Хуки базы написаны под Claude Code. Переходник `.agents/hooks/adapters/claude_compat.py` запускает те же хуки для других агентов: обёртка агента передаёт событие, переходник приводит его к форме Claude Code и отвечает, блокировать ли. Обёртку ставит визард, когда агент выбран в шаге Harness.

| Агент | Обёртка | Особенности |
|---|---|---|
| Claude Code | не нужна | все хуки работают родным способом |
| OpenCode | плагин `.opencode/plugins/claude-hooks.ts` | `execute.before` отклоняет вызов; проваленный Stop становится просьбой продолжить (запретить остановку OpenCode не даёт). Команды в `.opencode/commands`, заглушка вместо `/init`, `opencode.jsonc` из `.mcp.json`, ключи только как `{env:ИМЯ}` |
| Pi | расширение `.pi/extensions/claude-hooks.ts` | события `tool_call`, `input`, `before_agent_start`, `agent_before_settle`, `session_shutdown`; команды в `.pi/prompts`, MCP через `.pi/mcp.json`. Грузится после `/trust` |
| DeepSeek Harness (DSH) | мост `@deepseek-ai/dsh-hooks-claude-code@0.2.2-rc.5` | `.dsh/hooks.json` шлёт события в переходник с `--io claude`; запуск `dsh tui --patch .dsh/cordis.patch.yml` из корня проекта. MCP DSH читает только из профиля |

## От идеи до продукта
1. Установите базу.
2. Надиктуйте идею в `VISION.md` своими словами. Это ваш файл, агент его не переписывает (визард может заполнить его из ваших ответов).
3. Запустите агента в папке: `/kickoff` проведёт идею по фазам. После каждой фазы остаётся файл и ваше решение.

| Фаза | Что получается | Чем |
|---|---|---|
| 0 Vision | `VISION.md` | вы |
| 1 PRD | `docs/<slug>.prd.md` | `plan-create-prd` |
| 2 Mission | `MISSION.md`: объём, вне объёма, жёсткие инварианты | вы утверждаете |
| 3 Prior art | `PRIOR_ART.md` или `SKIP: причина` | `/prior-art` (`neuroarxiv`) |
| 4 Архитектура | `ARCHITECTURE.md`, решения TD в `docs/DECISIONS.md` | `plan-architecture` |
| 4b Дизайн | `DESIGN.md`: направление, экраны и состояния, компоненты, токены и контраст, доступность, принятые и отвергнутые варианты. Агент сначала просит ваш design.md (файл, Figma, скриншоты, сайты); нет: `/taste` предлагает 2-3 направления. Без интерфейса: `SKIP` | вы или `/taste` |
| 5 Фабрика | каркас с первым тестом, зелёные ворота, порог, мутации, защита файлов | `harness/`, `/gate` |
| 6 Бэклог | вехи `docs/ROADMAP.md`, волны и риски `docs/PLAN.md`, задачи размером в один PR | контракт планирования |
| 7 Конвейер | сверка с миссией → план задачи → реализация → ворота → независимое ревью → PR → запись в `docs/PROGRESS.md` | `/next`, `/ship`, `/manager` |

Состояние хранится в `NOTES.md`, поэтому `/kickoff` в новой сессии продолжает с незакрытой фазы.

## Что внутри `template/`
| Путь | Назначение |
|---|---|
| `VISION.md` | идея вашими словами; вход для `/kickoff` |
| `AGENTS.md` | единственный файл правил для Claude Code, Codex, pi и bb; `CLAUDE.md` нет (Claude Code читает `AGENTS.md` сам, когда `CLAUDE.md` в проекте отсутствует) |
| `ARCHITECTURE.md` | устройство системы: фронтенд, бэкенд, база и вход, что в облаке и что локально, версии стека. Умолчания: TypeScript, Rust или Go (на бэкенде Python с FastAPI, если требует проект), Postgres и вход через Supabase |
| `.agents/` | всё агентное: навыки, правила, хуки, скрипты, субагенты. В `.claude/` только `settings.json` и ссылки `skills`, `agents` на `.agents/` (Claude Code читает их только оттуда); в `.bb/` ссылки `AGENTS.md` и `skills` для bb |
| `traces/` | трейсы сессий агента, `ГГГГ-ММ-ДД.jsonl`: ходы (реплика, действия с результатом, ответ, сигнал следующей реплики) и сессии (токены, стоимость). Пишет хук `.agents/hooks/trace.py`; папка вне git (`.gitignore`: в ходах полные ответы и вывод команд), значения из `.env` всё равно заменяются на `[REDACTED:ИМЯ]` |
| `.agents/rules/` | уроки (`lessons.md`), тесты, git, объём изменения, ловушки кодинга (`pitfalls.md`), безопасность, `postgres.md` (база по умолчанию; без Postgres строку убрать); по необходимости `security-checklist.md` (перед PR, который трогает ввод, права, данные, зависимости, LLM). Формат: правило, причина, как применять |
| `harness/` | ворота (`ci.py`, см. «Ворота»), храповик `floor.json`, мутационный раннер, `stacks.json` с командами по стеку |
| `.github/workflows/gate.yml` | ворота проекта на GitHub: тот же `python3 harness/ci.py`; действия закреплены по хешу коммита, права токена только на чтение. Тесты самой базы: `.github/workflows/tests.yml` в корне репозитория |
| `MISSION.md` | что проект строит и чего никогда; жёсткие инварианты |
| `.agents/hooks/` | хуки и переходник для других агентов, см. «Хуки» и «Агенты» |
| `.claude/settings.json` | подключение хуков и разрешения: без вопроса идут ворота, чтение git, Graft, аудит навыка; всегда с вопросом `git push`, создание и слияние PR, установка навыка, прогон `/qa`; чтение `.env` проекта (значения ключей агент не видит: проверка по имени `env_check.py`, ключи для команд из Automic Vault), ssh-ключей, `*.pem`, `*.key` и `~/.aws` запрещено |
| `.agents/agents/` | субагенты `developer`, `reviewer`, `scout` для режима менеджера |
| `.agents/scripts/env_check.py`, `context7_ping.py`, `context7_headers.py` | проверка ключа без печати значения: `env_check.py ИМЯ` (`OK`/`EMPTY`/`MISSING`, `--shape` для `CONTEXT7_API_KEY`), `context7_ping.py` (один запрос, слово статуса `OK`/`INVALID_KEY`/`TLS`/`NETWORK`/`REDIRECT`), `context7_headers.py` (`headersHelper` Claude Code, читает ключ из `.env` проекта) |
| `.agents/scripts/crew.py` | журнал режима менеджера в `.crew/` (вне git): задачи работников, их статусы, открытые решения; отказ убирать копию с невлитой работой. Открытые задачи показывает хук SessionStart |
| `.agents/skills/` | 56 skills (ещё 15 сторонних визард скачивает у авторов, см. ниже), из них 22 быстрых команд (таблица ниже; список и порядок в `.agents/scripts/menu.py`, он же печатает меню). Команды собраны ссылками в `.agents/commands/`, сам текст лежит в навыке `.agents/skills/<имя>/SKILL.md`, поэтому они работают в Claude Code, Codex, pi и bb. Среди навыков (включая `refine`: уточнение правил с доказательством, журнал `.agents/refinements.md`): `kickoff`, `qa`, prime, plan, piv-цикл, worktree, meta (rules/skills/hooks), `manager`, `stow`, `diagnostic-reasoning`, `lavish` (утилита ставится в проект, `.agents/tools`), `cases`, и внешние, прошедшие шлюз: `skillspector`, `unlazy`, `no-mistakes`, `code-reviewer`, `codex-plugin-cc`, `neuroarxiv`, `low-toten`, `rtk-cli-optimize`, `shadcn`, `magicui`, `react-native-skills`, `tastemaker`, `show-me`, `easement` |
| `.agents/skills/session-band`, `.agents/skills/assumptions` | **моды** Claude Code, едут в каждый проект: полоса над полем ввода (таймер кэша, контекст, лимиты, стоимость, улучшение промпта) и панель допущений агента. Грузятся сами, когда папка проекта доверенная; если мод с тем же именем подключён у вас глобально (`CLAUDE_CODE_PLUGIN_DIRS`), работает глобальный, а проектная копия молча пропускается. Настройки мода (`pluginConfigs`) читаются только из `~/.claude/settings.json`. Правите мод у себя: перенесите правку сюда, иначе новые проекты получат старую версию |
| `.agents/skill-audits/` | журнал аудита внешних навыков (`ledger.jsonl`) и baseline разобранных ложных срабатываний |
| `.agents/rules/low-token.md` | экономный режим ответа, включён по умолчанию |
| `.agents/templates/` | заготовка вложенного `AGENTS.md` для подпапок монорепо |
| `NOTES.md` | состояние «на сегодня», читается хуком SessionStart |
| `DESIGN.md` (в корне проекта) | стартует с дизайн-системы автора (Popizdim, копия из навыка `popizdim-design`) и разделом «Этот проект» для продуктового; дизайн-решения для всего UI, по нему работают `/ui`, `/magic`, `/rn`, `/taste` и ревьюер; в корне, потому что так его ищут инструменты по спецификации DESIGN.md (impeccable, Stitch), а у Claude Code правила на этот счёт нет |
| `docs/` | документы проекта, у каждого правила заполнения и обновления в шапке, оглавление `docs/README.md`: `SPEC.md` (что система делает сейчас: требования и сценарии WHEN/THEN, обновляется в PR задачи), `ROADMAP.md` (вехи), `PLAN.md` (все планы: веха, план каждой задачи в работе, прогоны unlazy), `PROGRESS.md` (журнал сделанного), `DECISIONS.md` (решения TD-NNN, первое TD-001 про бэклог), `DEPLOY.md` (выкатка, `/deploy`) |
| `docs/tasks.json` + `.agents/scripts/tasks.py` | бэклог в JSON (TD-001): CLI без зависимостей, один писатель под блокировкой, `done` только с PR; ворота запускают `tasks.py validate` |

## Быстрые команды
| Команда | Что делает |
|---|---|
| `/kickoff` | идея → фазы → первая задача (skill) |
| `/menu` | список всех команд и навыков с пояснениями (встроенный `/help` занят Claude Code) |
| `/next` | следующая задача из бэклога до PR |
| `/gate [quick\|full\|mutations]` | ворота и маркеры ступеней |
| `/qa [сценарий]` | фаза проверки: ворота, `easement check`, сценарии в браузере (`qa`, jev-ultrafast), `piv-validate`, ревью, безопасность, дизайн; порядок и маркеры в навыке `qa`, раздел «Фаза проверки» |
| `/deepsec [diff\|full\|report]` | этап QA после `/qa`: ИИ-сканер уязвимостей `deepsec` (Vercel Labs); запускается только по команде, с потолком стоимости и времени, каждый запуск через вопрос |
| `/ship` | ворота → ревью → коммит → PR (через `no-mistakes`, если установлен) |
| `/deploy` | выкатка по `docs/DEPLOY.md`: готовность, план отката, запись в журнал; сама выкатка только по вашему слову |
| `/stack-check` | после выбора стека: версии и ломающие изменения библиотек по context7, запись в «Версии стека» (`ARCHITECTURE.md`); без context7 пропускает громко и версий по памяти не называет |
| `/cases <тема>` | кейсы и способы реализации AI-проектов из базы yt-ai-kb по MCP (ключ `YT_AI_KB_API_KEY` в `.env`) |
| `/where` | фаза, задачи, ворота, решения за вами (встроенный `/status` занят Claude Code) |
| `/crew` | доска режима менеджера: что делают работники, какие решения ждут вас |
| `/firstmate` | передать проект отдельному оркестратору firstmate: проверка установки и адреса репозитория, готовая команда и фраза для передачи |
| `/total-review` | ревью двумя моделями, шортлист на согласование (`code-reviewer`); на диффе больше 15 файлов режим review-sweep: ревьюер на каждый файл параллельно, сборщик находок `.agents/scripts/sweep.py`, плюс один проход по сквозным связям |
| `/codex <задача>` | делегировать в Codex CLI и проверить (`codex-plugin-cc`) |
| `/prior-art` | проверка по arXiv, результат в `PRIOR_ART.md` (`neuroarxiv`) |
| `/audit-skill <url>` | аудит и установка внешнего навыка (`skillspector`) |
| `/goalbuddy <цель или goal.md>` | цикл GoalBuddy до результата по доске `docs/goals/<slug>/` (доску готовит `/goal-prep`) |
| `/blast <символ>` | что сломается при правке (Graft) |
| `/ui`, `/magic`, `/rn`, `/taste` | `shadcn`, `magicui`, `react-native-skills`, `tastemaker` |

Каждый skill вызывается и напрямую по имени: `/unlazy`, `/manager`, `/refine`, `/no-mistakes`, `/stow`, `/lavish`.

## Тесты
```bash
python3 -m pytest -q tests          # тесты базы (без сети)
bash global/hooks/test-guard.sh     # глобальный защитный хук
NEW_PROJECT_NET_TESTS=1 python3 -m pytest tests/test_wizard.py -k real_externals   # отпечатки внешних навыков с GitHub
```
CI: `.github/workflows/tests.yml`. `install.sh` это команда `new-project`, файлы копирует `bootstrap.sh`. Изменили базу: `git push`, следующая установка её получит; поставленным проектам изменения приносит `new-project --upgrade`.

## Как пополнять базу
В проекте: сбой или поправка повторились → `/refine` предлагает маленькую правку правил с доказательством, вы одобряете, она идёт отдельным коммитом и в журнал `.agents/refinements.md`. Урок повторился ещё раз → тест или хук через `hooks-create`. Проверено в реальном проекте → перенести правку сюда, в `template/`.

## Jev (судья и триаж PR)
Второй слой защиты и выбор глубины ревью. Работает без ключа (тогда только правила). Ключ и настройки: `integrations/jev/README.md`.

## Опциональные интеграции
`integrations/`: `jev-ultrafast/` (браузерный QA), `skillspector/` (журнал аудита навыков базы), `graft/`, `rtk/`, `dark-factory/` (что взято из coleam00/dark-factory-experiment), `no-mistakes/` (ворота перед push, ставится вручную), `firstmate/` (отдельный оркестратор агентов), `goalbuddy/` (доска и расписки для долгих прогонов `/goal`, ставится отдельно), `jev-compaction/` (компакция контекста через Jev, форк под OpenRouter, early access) и `pi/` (серверное сжатие OpenAI для Pi). `bootstrap.sh` их не копирует.

## Не включено намеренно
Skills `build-dark-factory`, `build-signal-engine`, `drive-screen`, `agent-browser`, `ast-grep`, `second-brain-*`, `setup-ai-tutor`: узкоспециализированные, берутся из исходного репозитория по необходимости.
