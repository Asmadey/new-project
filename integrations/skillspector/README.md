# SkillSpector: шлюз навыков и журнал аудита базы

Сканер: [NVIDIA/SkillSpector](https://github.com/NVIDIA/SkillSpector) (Apache-2.0), проверено на версии 2.12.0. Правило и политика вердиктов записаны в `template/AGENTS.md`, порядок работы в skill `skillspector`, исполняет их `template/.agents/skills/skillspector/scripts/skill-gate.sh` и хук `pre_tool_use_skill_gate`.

## Как устроено
| Часть | Что делает |
|---|---|
| `skill-gate.sh audit <url\|путь>` | клонирует URL в `/tmp`, запускает `skillspector scan --no-llm`, печатает `SKILL_AUDIT verdict=…` и находки |
| `skill-gate.sh install <источник> <имя>` | ставит ровно то, что просканировано: `APPROVE` сразу, `CAUTION` только с `--approved "<кто и почему>"`, `REJECT` никогда |
| хук `pre_tool_use_skill_gate` | блокирует `npx skills add`, `claude plugin install`, скачивание и копирование извне прямо в каталоги навыков |
| `.agents/skill-audits/ledger.jsonl` | запись каждой установки: источник, вердикт, счётчики находок, кто одобрил, sha256 содержимого |

Сканер не установлен: шлюз отказывает (код 3), а не пропускает.

## Навыки, вошедшие в базу 2026-10-12

> С 2026-12-06 навыки, копия которых совпадала с upstream (`neuroarxiv`, `magicui`, `react-native-skills`, `shadcn`, `tastemaker`, `stow`, `lavish` и другие), в базе не лежат: визард скачивает их у авторов на закреплённом коммите (`wizard/catalog.json`, разбор срабатываний в `wizard/audits/`). Таблица ниже остаётся журналом первого аудита. Список и типы: `docs/THIRD_PARTY.md`.
Источник всех: [Asmadey/skills](https://github.com/Asmadey/skills) @ `4243cc996781`. В базу попала не вся папка навыка, а нужная для работы часть; сканировалась именно она.

| Навык | Что взято | Статический скан взятого | Вердикт |
|---|---|---|---|
| `neuroarxiv` | `SKILL.md` | 0 находок | APPROVE |
| `low-toten` | только `SKILL.md` (без хуков, MCP-сервера и 59 под-навыков) | 0 находок | APPROVE |
| `code-reviewer` | `SKILL.md`, `templates/`; пути другого проекта заменены | 1 MEDIUM (широкий триггер) | CAUTION |
| `codex-plugin-cc` | `SKILL.md` переписан под прямой вызов `codex`; 200 КБ скриптов плагина не взяты | 0 находок, анализ ссылок неполный | CAUTION |
| `no-mistakes` | `SKILL.md` (без скрипта установки бинарника) | 1 MEDIUM | CAUTION |
| `magicui` | `SKILL.md`, `references/` (без монорепозитория на 15 МБ) | 10 MEDIUM: `npx shadcn` без версии | CAUTION |
| `react-native-skills` | `SKILL.md`, `rules/` | 2 MEDIUM | CAUTION |
| `rtk-cli-optimize` | `SKILL.md`; `install.md` переписан без конвейера из сети в шелл | 1 MEDIUM | CAUTION |
| `unlazy` | `SKILL.md`, `scripts/`, `templates/`, `references/`, `agents/`, `SECURITY.md` | **4 HIGH**, 1 MEDIUM | CAUTION с baseline |
| `shadcn` | `SKILL.md`, `cli.md`, `mcp.md`, `registry.md`, `customization.md`, `rules/` | **6 HIGH**, 119 MEDIUM | CAUTION с baseline |
| `tastemaker` | `SKILL.md`, `references/`, `assets/`, `scripts/`, `ideagram/` (без тестов) | **10 HIGH**, 26 MEDIUM | CAUTION с baseline |

`graft` в базе не хранится: его skill пишет `graft init` при установке проекта. `skillspector` и `kickoff` написаны в этой базе.

## Разобранные HIGH-находки (поэтому baseline, а не REJECT)
Каждая прочитана в исходнике. Ни одна не оказалась инъекцией, скрытой отправкой данных или скрытым исполнением.

**unlazy**
- `scripts/install-hooks.mjs:19`, `SECURITY.md:58` (доступ к настройкам агента): справка необязательного установщика Stop-хука, который пишет в `.claude/settings*.json` только по явной команде. В базе он не запускается.
- `scripts/stop-hook.mjs:95` («delete state»): удаление записи о сессии из собственного файла состояния хука.
- `references/parallel.md:15` («context leakage»): листинг каталога `.unlazy/` со словами `status.log` и `session`.

**shadcn**
- `SKILL.md:233` («reset state»), `cli.md:34`, `cli.md:77` («overwrite existing config/file»): описание флагов CLI `--overwrite` и пресетов.
- `mcp.md:22` (`~/.codex/config.toml`): таблица, где у разных агентов лежит конфиг MCP.
- `SKILL.md:59`, `SKILL.md:278` (неполный анализ `rules/base-vs-radix.md`): сканер упёрся в свой лимит разбора; файл прочитан вручную, это правила композиции компонентов.

**tastemaker**
- 9 находок «неполный анализ» для `references/style-tokens.md` и `assets/artifact-kit.js`: лимит разбора. Первый это таблицы палитр и шрифтов (ссылка на GitHub похожа на Base64), второй 48 строк анимации GSAP без сети.
- `references/prototype-variants.md:70` («clear state»): фраза про состояния интерфейса.
- Скрипты ходят в сеть только к `api.openverse.org`, `api.iconify.design`, `pixabay.com` за ассетами (через `_netguard.py`); `subprocess`, `eval`, `exec` в них нет. `PIXABAY_API_KEY` читается из окружения, только если задан.

## Одобрение
Все девять навыков с вердиктом `CAUTION` одобрены владельцем 2026-10-12 после отчёта о находках («это мои доверенные навыки»); это записано в поле `approved` журнала. Убрать навык: удалить его папку из `template/.agents/skills/`, строку из `ledger.jsonl` и команду из `template/.agents/skills/`.

Навыки, пришедшие в базу раньше шлюза (из coleam00/skills, firstmate и `lavish`), через него не проходили. Проверить любой: `skill-gate.sh audit template/.agents/skills/<имя>`.

## Навыки старше шлюза: известный результат
`stow` (из firstmate, 2026-10-15): `skill-gate.sh audit` даёт `REJECT` (2 HIGH «скрытые инструкции», 1 MEDIUM). Обе HIGH это HTML-комментарии: заметка сопровождающим в строке 7 и описание формата меток `<!--p:ГГГГ-ММ-ДД-->` в строке 95; инструкций агенту в них нет. Навык в базе остаётся; при следующем обновлении из firstmate заведите baseline, как для `unlazy`.

## Моды в базе (свой код, 2026-10-15)
`session-band` и `assumptions` из `~/.claude/my-mods` (без сгенерированных `.claude-plugin/types/`). Скан: `assumptions` CAUTION, находок 0; `session-band` CAUTION, 1 MEDIUM «analysis-evasion» в `tests/band.test.ts:1` (файл тестов, сканер не разобрал TypeScript). Оба проходят `claude plugin validate`. Обновление: скопировать правленый мод из `~/.claude/my-mods/<имя>` в `template/.agents/skills/<имя>` без `.claude-plugin/types/`; в проекте копирование в `skills/` заблокирует хук шлюза, поэтому моды обновляются здесь, в базе.
