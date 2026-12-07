---
name: piv-triage-pr
description: Classifies a change set or pull request into a review depth (light, standard or deep) so small edits get a quick skim and risky ones get the full architectural review. Use as the first step of piv-review-pr, or any time you need to decide how much review a diff deserves.
argument-hint: "[--base <branch>] [--pr <number>]"
---

# Triage: how much review does this change deserve?

Run the classifier. It combines hard rules with the Jev decision model, and works without a key (rules only).

```bash
uv run .agents/skills/piv-triage-pr/scripts/classify.py $ARGUMENTS
```

It prints one JSON line, for example:
`{"depth":"standard","source":"jev","reasons":["jev: standard (confidence 0.81)"],"files":4,"lines":120,"change_type":"bugfix"}`

## Meaning of `depth`

| depth | What the reviewer does |
|---|---|
| `light` | Skim the diff. Run `piv-validate`. Check intent matches title. No subagent. One short comment. |
| `standard` | The normal `piv-review-pr` flow: validation, full-file reads, severity-ranked findings. |
| `deep` | Standard flow plus: dispatch the `code-reviewer` agent in a clean context, check architecture and contracts (schemas, public API, migrations), threat-model any security-relevant change, require tests for every behavior change, and never approve over an unresolved high issue. |

## Rules that cannot be overridden by the model
- Sensitive paths, a large diff or many files always mean `deep`; the exact lists and thresholds are in `scripts/classify.py` (the owner, read it, do not restate them).
- Low model confidence (< 0.6) raises the depth by one level.
- If the classifier fails or there is no key, rules decide. Say so in the report ("triage: rules only").

## Privacy
Before the first run with a key in a project, tell the human that the diff goes to OpenRouter and wait for a yes; no yes means `JEV_BACKEND=off`.
With a key configured, the PR title, description, file list and the first ~5000 characters of the diff (credentials redacted) are sent to OpenRouter. For projects where that is not acceptable, set `JEV_BACKEND=off`; the classifier then uses rules only.

## Output
Report `depth`, `source` and `reasons` to the caller. Do not review anything in this skill; it only decides how.
