---
name: piv-commit
description: Creates a new git commit for all uncommitted changes with an atomic, conventionally-tagged message. Use when work is complete and ready to be committed.
---

# Commit: Create a New Commit

Create a new commit for all of our uncommitted changes.

## Process

0. **Read this project's conventions** in `AGENTS.md` and `.agents/rules/git.md`; they win over the defaults below.
1. Run `git status && git diff HEAD && git status --porcelain` to see what files are uncommitted.
2. Stage the untracked and changed files **by name**, after reading the `git status` list: never `git add -A`; leave out `.env`, keys, chat exports and anything the task did not touch, and say what you left out.
3. Write an atomic commit message: a first line with the change, then a blank line and a body with the reason and the rejected alternative (`.agents/rules/git.md`).
4. Add a tag such as `feat`, `fix`, `docs`, `refactor`, `test`, `chore`, etc. that reflects our work.

## Output

A single commit containing all uncommitted changes, with a conventional-commit-style message
(`<tag>: <atomic description>`) that accurately reflects the work done.

After the commit succeeds, print two clearly labelled summaries:

### What Changed
One short paragraph (3–6 sentences) describing the feature/fix/refactor that was committed — what problem it solves and what files were the key touch points. Write for a developer skimming the git log.

### AI Layer Changes
Only include this section if any AI-layer files were modified or added (`AGENTS.md`, `.agents/rules/`, `.agents/skills/`, `.agents/agents/`, `.agents/hooks/`, `.claude/settings.json`).

List each changed AI-layer file with a one-line note on what evolved and why. If no AI-layer file changed, omit this section entirely.
