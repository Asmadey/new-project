---
name: piv-validate
description: Runs this project's full validation suite (tests, type checks, lint, the gate) from the command table in AGENTS.md and reports one PASS/FAIL verdict. Use before committing, before opening a PR, or after finishing a chunk of work to confirm zero regressions.
---

# Validate

Run every check the project has and report a single PASS/FAIL verdict. Fix nothing here: this skill reports; fixing is a separate step.

## Behaviour
1. Take the commands from the table «Команды» in `AGENTS.md` (the single source of truth): tests (full run), types / lint, build, and the gate `python3 harness/ci.py`. A command still holding a `<cmd>` placeholder is a finding: report «команда не заполнена», do not guess one.
2. Run them in that order, from the directories the table implies (monorepo: per surface). Keep going after a failure so the report covers everything; keep the output of each failing command.
3. The change touches routing, middleware or startup, and the test suite does not exercise the app in-process: add a live smoke check (start the app in a second shell, hit one endpoint, stop it).
4. A suite that cannot fail is worthless: when the commands were just wired in, break something on purpose once and confirm the verdict is FAIL.

## Output
One line per check with ✅ or ❌, then `Overall: PASS` or `Overall: FAIL`. For every ❌: the failing command and the decisive lines of its output. Skipped checks are named with the reason (`*_SKIPPED` markers from the gate are listed, not hidden).
