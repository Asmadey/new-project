# Сторонний код и тексты в базе

База собрана из собственных файлов автора ([Asmadey](https://github.com/Asmadey)) и чужих навыков, перенесённых или адаптированных с сохранением лицензий. Здесь каждый сторонний элемент: откуда он, под какой лицензией и как попадает в проект.

Тип:
- **a**: неизменённая копия upstream на конкретном коммите. Такие навыки не хранятся в базе: визард (и установка без профиля) берёт их из репозитория автора на этом коммите и сверяет отпечаток (`external` с `"plain": true` в `wizard/catalog.json`, см. ниже). Исключения отмечены в таблице.
- **b**: наша переработка (производная работа). Лежит в `template/`, лицензия автора сохранена рядом (`LICENSE`, `NOTICE`).
- **c**: собственный код автора базы.

Проверено 2026-12-06: лицензия из файла `LICENSE` upstream (`gh api repos/<owner>/<repo>/license`), совпадение копии с upstream по хешам файлов (`git ls-tree` на коммите).
Вердикт «можно» значит: лицензия разрешает распространение и изменение при сохранении уведомления; уведомление лежит в папке элемента.

## Навыки (`template/.agents/skills/`)

| Навык | Тип | Источник | Коммит upstream | Лицензия | Вердикт | Где лежит / уведомление |
|---|---|---|---|---|---|---|
| `domain-modeling` | a | [mattpocock/skills](https://github.com/mattpocock/skills) `skills/engineering/domain-modeling` | `d80fa0f4ebe0` | MIT, © 2026 Matt Pocock | можно | скачивается у автора (лицензия в его репозитории) |
| `loop-me` | a | [mattpocock/skills](https://github.com/mattpocock/skills) `skills/in-progress/loop-me` | `321658273cb1` | MIT, © 2026 Matt Pocock | можно | скачивается у автора (лицензия в его репозитории) |
| `show-me` | a | [humanlayer/skills](https://github.com/humanlayer/skills) `plugins/show-me/skills/show-me` | `bba9d13ab34f` | MIT, © 2026 HumanLayer | можно | скачивается у автора (лицензия в его репозитории) |
| `lavish` | a | [kunchenguid/lavish-axi](https://github.com/kunchenguid/lavish-axi) `skills/lavish` | `ae66e1ad082b` | MIT, © 2026 Kun Chen | можно | скачивается у автора (лицензия в его репозитории) |
| `stow` | a | [kunchenguid/firstmate](https://github.com/kunchenguid/firstmate) `skills/stow` | `f170cedeb735` | MIT, © 2026 Kun Chen | можно | скачивается у автора (лицензия в его репозитории) |
| `easement` | a | [mokevnin/easement](https://github.com/mokevnin/easement) `skills/easement` | `d125d2f38eed` | MIT, © 2026 Kirill Mokevnin | можно | скачивается у автора (лицензия в его репозитории) |
| `goal-prep` | a | [tolimarchuk/goalbuddy](https://github.com/tolimarchuk/goalbuddy) `plugins/goalbuddy/skills/goal-prep` | `166414906c66` | MIT, © 2026 tolibear | можно | скачивается у автора (лицензия в его репозитории) |
| `reverse-engineer-anything` | a | [morluto/rea](https://github.com/morluto/rea) `.agents/skills/reverse-engineer-anything` | `98f4072f1f5e` | MIT, © 2026 morluto | можно | скачивается у автора (лицензия в его репозитории) |
| `unlazy` | a | [Leonxlnx/unlazy](https://github.com/Leonxlnx/unlazy) (корень, без тестов и служебных файлов) | `16671491f667` | MIT, © 2026 Leonxlnx | можно | `template/` + `LICENSE`: остаётся в базе, потому что хук Stop шаблона (`.claude/settings.json`) вызывает его `scripts/stop-hook.mjs`, а установка без сети и без профиля должна работать |
| `tastemaker` | a | [codeswithroh/tastemaker](https://github.com/codeswithroh/tastemaker) `skills/tastemaker` | `b2f191f6612c` | MIT, © 2026 codeswithroh | можно; иллюстрации unDraw не входят (их лицензия запрещает сборники), `ideagram/assets/primitives/` нарисованы автором навыка | скачивается у автора (лицензия в его репозитории) |
| `supabase` | a | [supabase/agent-skills](https://github.com/supabase/agent-skills) `skills/supabase` | `8331f9108451` | MIT, © 2026 Supabase | можно | скачивается у автора (лицензия в его репозитории) |
| `supabase-postgres-best-practices` | a | [supabase/agent-skills](https://github.com/supabase/agent-skills) `skills/supabase-postgres-best-practices` | `1207767388a0` | MIT, © 2026 Supabase | можно | скачивается у автора (лицензия в его репозитории) |
| `neuroarxiv` | a | [UditAkhourii/neuroarxiv](https://github.com/UditAkhourii/neuroarxiv) `skills/neuroarxiv` | `3591791d7de5` | MIT, © 2026 NeuroArxiv contributors | можно | скачивается у автора (лицензия в его репозитории) |
| `magicui` | a* | [magicuidesign/magicui](https://github.com/magicuidesign/magicui) `skills/magic-ui` | `8f73f8518dc1` | MIT, © Magic UI | можно | скачивается у автора (лицензия в его репозитории) |
| `shadcn` | a* | [shadcn-ui/ui](https://github.com/shadcn-ui/ui) `skills/shadcn` | `6cd3f4c65c36` | MIT, © 2023 shadcn | можно | скачивается у автора (лицензия в его репозитории) |
| `react-native-skills` | a* | [vercel-labs/agent-skills](https://github.com/vercel-labs/agent-skills) `skills/react-native-skills` | `485beb804924` | MIT (README и frontmatter; файла `LICENSE` upstream нет), Vercel | можно | скачивается у автора (лицензия в его репозитории) |
| `piv-commit`, `piv-create-pr`, `piv-fix-review-findings`, `piv-implement`, `piv-investigate-issue`, `piv-plan-implementation`, `piv-review-changes`, `piv-review-pr`, `piv-validate`, `plan-architecture`, `plan-create-prd`, `prime-codebase`, `rules-check-drift`, `rules-create-global`, `skills-create`, `hooks-create`, `worktree-create` (17) | b | [coleam00/skills](https://github.com/coleam00/skills) `.claude/skills/<имя>` | `356511604c75`…`fb2e876f057c` | MIT, © 2026 Cole Medin | можно | `LICENSE` в каждой папке |
| `claude-handoff` | b | [mattpocock/skills](https://github.com/mattpocock/skills) `skills/productivity/handoff`, переделан в запуск фонового агента | `5beb35b040e3` | MIT, © 2026 Matt Pocock | можно | `LICENSE` |
| `tdd` | b | [mattpocock/skills](https://github.com/mattpocock/skills) `skills/engineering/tdd` через Asmadey/skills: швы из критериев приёмки задачи | `3f599139104d` | MIT, © 2026 Matt Pocock | можно | `LICENSE` |
| `diagnostic-reasoning` | b | [kunchenguid/firstmate](https://github.com/kunchenguid/firstmate) `.agents/skills/diagnostic-reasoning`, сокращён | `9d76aa8e0a31` | MIT, © 2026 Kun Chen | можно | `LICENSE` |
| `no-mistakes` | b | [kunchenguid/no-mistakes](https://github.com/kunchenguid/no-mistakes) `skills/no-mistakes`, сокращён | `2e00ba8` (ближайший) | MIT, © 2026 Kun Chen | можно | `LICENSE` |
| `low-toten` | b | [JuliusBrussee/caveman](https://github.com/JuliusBrussee/caveman) `plugins/caveman/skills/caveman`, переименован и отредактирован | `2178ed6495c3` | Apache-2.0 (части до 3.0.0 также MIT), © 2026 Julius Brussee | можно; изменения описаны в `NOTICE` | `LICENSE`, `LICENSE-MIT`, `NOTICE` |
| `codex-plugin-cc` | b | [openai/codex-plugin-cc](https://github.com/openai/codex-plugin-cc) через Asmadey/skills, переписан под один `codex` CLI | `db52e28f4d9d` (лицензия) | Apache-2.0, © 2026 OpenAI | можно; изменения описаны в `NOTICE` | `LICENSE`, `NOTICE` |
| `goalbuddy` | b | команда `/goalbuddy` из [tolimarchuk/goalbuddy](https://github.com/tolimarchuk/goalbuddy), адаптирована | `e9823cc64cf1` | MIT, © 2026 tolibear | можно | `LICENSE` |
| остальные 33 навыка: `assumptions`, `audit-skill`, `blast`, `bombadil`, `cases`, `code-reviewer`, `codex`, `codex-tests`, `crew`, `deepsec`, `deploy`, `e2e-playwright`, `firstmate`, `gate`, `kickoff`, `magic`, `manager`, `menu`, `next`, `piv-triage-pr`, `prior-art`, `qa`, `refine`, `rn`, `rtk-cli-optimize`, `session-band`, `ship`, `skillspector`, `stack-check`, `taste`, `total-review`, `ui`, `where` | c | собственные (часть из [Asmadey/skills](https://github.com/Asmadey/skills), MIT). Обёртки вокруг чужих инструментов (Bombadil, deepsec, firstmate, jev-ultrafast, SkillSpector, rtk) кода этих инструментов не содержат: инструмент ставится отдельно под своей лицензией | — | — | своё | — |

\* a*: тело навыка совпадало с upstream, отличался только frontmatter (описание на русском и триггеры из Asmadey/skills). После переноса ставится frontmatter автора; потеряны только эти русские описания.

Перенос в загрузку: копии `tastemaker`, `shadcn`, `react-native-skills` у автора лежат вместе с файлами, которых в базе не было (тест `scripts/test_security.py`, `AGENTS.md`-сборка правил, иконки, `evals/`); они проверены SkillSpector, разбор в `wizard/audits/<имя>.baseline.yaml`.

Итого навыков: a 16 (15 скачиваются, `unlazy` остаётся в базе), b 24, c 33.

## Прочее

| Элемент | Тип | Источник | Лицензия | Вердикт |
|---|---|---|---|---|
| `template/.agents/agents/goal-judge.md`, `goal-scout.md`, `goal-worker.md` | a | [tolimarchuk/goalbuddy](https://github.com/tolimarchuk/goalbuddy) `plugins/goalbuddy/agents/` @ `166414906c66` | MIT, © 2026 tolibear | можно; остаются в `template/` (загрузка визарда ставит только папки навыков), уведомление: `template/.agents/skills/goalbuddy/LICENSE` (тот же модуль) |
| `template/.agents/rules/security-checklist.md` | b | [addyosmani/agent-skills](https://github.com/addyosmani/agent-skills) `references/security-checklist.md`, сокращено и переведено | MIT, © 2025 Addy Osmani | можно; `security-checklist.LICENSE` рядом |
| `integrations/jev-compaction/` | b | форк [tamaratran/fast-jev-compaction](https://github.com/tamaratran/fast-jev-compaction) 0.3.0, переведён на OpenRouter | MIT | можно; `LICENSE` в папке |
| `integrations/jev-compaction/types/claude-code.d.ts` | — | сгенерирован Claude Code командой `/plugin-types` | условия распространения не заявлены | **в публичную выгрузку не входит** (`scripts/release-public.sh`); пересоздать: `/plugin-types` |
| `template/.agents/rules/scope.md`, `template/harness/ci.py`, навык `kickoff` | c | идеи [coleam00/dark-factory-experiment](https://github.com/coleam00/dark-factory-experiment) (лицензии нет); текст и код свои, ничего не скопировано | — | своё, источник идей указан в файлах |
| `template/.agents/rules/pitfalls.md`, `testing.md`, `scope.md`, `template/.agents/scripts/sweep.py`, навык `refine` | c | идеи [PrimeIntellect-ai/prime-agent](https://github.com/PrimeIntellect-ai/prime-agent), пересказаны своими словами | — | своё, источник идей указан в файлах |
| плагин TokenEconomizer (модуль визарда `tokeneconomizer`, эксп.) | — | [microsoft/TokenEconomizer](https://github.com/microsoft/TokenEconomizer) @ `7993da53b422` | MIT, © 2026 Microsoft | можно; в базе не хранится и визард его не копирует: на `/kickoff` с «да» человека клонируется на машину в `~/.new-project/plugins/tokeneconomizer` на этом коммите (лицензия в клоне), разбор сканера: `wizard/audits/tokeneconomizer.baseline.yaml` |
| навык `manager` | c | облегчённая идея [kunchenguid/firstmate](https://github.com/kunchenguid/firstmate) на примитивах Claude Code; текст свой | — | своё |

## Навыки, которые визард скачивает сам

Модули визарда с полем `external` (`wizard/catalog.json`) в базе не хранятся: при установке визард клонирует репозиторий автора на закреплённом коммите, сверяет отпечаток `sha256` с проверенным и копирует навык в проект. Эти навыки распространяются их авторами под их лицензиями; особые условия визард показывает в описании модуля (например, `before-and-after` под PolyForm Shield 1.0.0: нельзя использовать в продукте, конкурирующем с лицензиаром). Разобранные срабатывания сканера лежат в `wizard/audits/`.

## Лицензия самой базы

Лицензия на собственный код базы (тип c) владельцем пока не выбрана: файла `LICENSE` в корне нет. Сторонние элементы остаются под лицензиями своих авторов, указанными выше.
