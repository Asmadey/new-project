# Валидационный harness

```bash
python harness/ci.py --quick   # static + secrets + unit
python harness/ci.py           # + deps + e2e + мутации
```
Все команды в `harness.config.json` (пустая команда = ступень пропущена ГРОМКО; зелёные ворота с пропусками называют их в последней строке: `GATE_OK mode=quick skipped=static,unit`). Пишите сюда те же команды, что гоняет CI: одно определение «зелёного».

| Файл | Зачем |
|---|---|
| `ci.py` | лестница: static, secrets (gitleaks), design (по желанию, для интерфейса), unit (счётчик; 0 тестов не проходит), deps (osv-scanner, только полные ворота), e2e (таймаут = провал), мутации |
| `stacks.json` | готовые команды по стеку (js-ts: Oxlint, Prettier, Vitest; python: ruff, pytest; design: детектор impeccable): `/kickoff` фаза 5 берёт строку и копирует в `harness.config.json` |
| `floor.json` | храповик: число тестов не может упасть. Ставьте пороги РАВНЫМИ наблюдаемым и защитите файл |
| `mutations/run.py` + `defects.json` | сломать код нарочно и потребовать, чтобы ворота покраснели |

Принципы и источник: `.agents/rules/gates.md`. Заполнить для проекта: команды в конфиге, пороги в `floor.json`, 3–5 дефектов в `mutations/defects.json` (образец `defects.example.json`).

Ступени `secrets` и `deps` включает модуль визарда «gitleaks + osv-scanner». Программы ставятся на машину: gitleaks 8.30.1 и osv-scanner 2.7.1 (`brew install gitleaks osv-scanner` или архивы релизов со сверкой SHA-256, без `curl | sh`); в CI их ставит `.github/workflows/gate.yml`. Пока программы нет, ступень пишет `SECRETS_SKIPPED`/`DEPS_SKIPPED` и попадает в `skipped=` строки `GATE_OK`, а не краснеет. Ложное срабатывание gitleaks: fingerprint в `.gitleaksignore`; уязвимость, которую нельзя исправить сразу: `osv-scanner.toml` с причиной и датой.
