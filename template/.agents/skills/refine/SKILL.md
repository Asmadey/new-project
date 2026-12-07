---
name: refine
description: Turn a repeated failure, a repeated correction from the human, or a tactic that worked and will recur into one small, evidence-backed change to how agents work here (a lesson, a rule line, a skill or agent spec), applied only after the human approves, committed alone so it can be reverted, and logged with how it will be checked. Use when the human says /refine, "запомни, как надо", "почему ты опять", or when the same failure or the same correction happened twice in this session; also to record the outcome of an earlier refinement.
argument-hint: "[что пошло не так или что закрепить; пусто = разобрать текущую сессию]"
---

# Refine: маленькая правка с доказательством

Idea from PrimeIntellect-ai/prime-agent's Continual Harness (MIT): the base instructions stay fixed; what improves is a thin layer of lessons, rules, skills and agent specs, one focused change at a time, each with its evidence and a way back. Here the way back is git: one commit per change. `stow` is different: it saves facts and open work; `refine` changes behavior.

## 1. Diagnose (no change without evidence)
- Name the observation in one line and quote the evidence from this session: the command, the output, the human's words. A refinement needs the same failure or correction **at least twice**, or one costly failure with a clear cause, or a tactic that worked and will clearly recur.
- Name the failing component: which instruction was missing, wrong, too vague, or not loaded at the right moment. Check first that the rule does not already exist (`grep` the rules, skills, `AGENTS.md`): an existing rule that was not followed calls for a sharper trigger or a check, not a duplicate.
- Nothing qualifies: say so and stop. "No change" is a valid result.

## 2. Pick the smallest target
| Observation | Target |
|---|---|
| a fact or gotcha about this project | entry in `.agents/rules/lessons.md` (rule, why, how) |
| a behavior rule in an existing area | one line in the matching `.agents/rules/*.md` |
| a procedure followed by hand twice | a new skill through `skills-create`, or a step in an existing own skill |
| a recurring delegation role | an agent spec in `.agents/agents/` or a line in its file |
| the same lesson broken twice already | a test or hook through `hooks-create` (`lessons.md` says so) |
| an instruction loaded too late or never | a sharper `description` trigger of the skill that holds it |

Never a target: `MISSION.md`; protected paths (`.agents/protected-paths.json`); `.claude/settings.json` permissions and hooks; `harness/floor.json`; vendored skills listed in `.agents/skill-audits/ledger.jsonl` (they must stay identical to their audit); `docs/*` (project facts belong to their own rules). `AGENTS.md` gets at most a one-line pointer, never a rewrite; if it is listed in `.agents/protected-paths.json`, show the one-line edit to the human instead of applying it.

## 3. Propose, then apply only on approval
Show at most three changes, each as: observation and quoted evidence; target file; the exact text added or replaced (a diff); how it will be checked; what it costs (always-loaded text is paid by every session). Apply only what the human approves. Each approved change is **its own commit** `refine: <what changed>` with the evidence in the body; nothing else rides in that commit.

## 4. Log it
Append an entry to `.agents/refinements.md` (format in its header) in the same commit: id R-NNN, date, trigger, evidence, change, commit placeholder filled after committing, check, outcome `pending`.

## 5. Validate and close
The check names an observable event: "next time X happens, Y is done without being asked". When that event happens (this session or a later one), append the outcome under the entry: `confirmed` with the evidence, or `reverted` with `git revert <sha>` and why. A pending entry older than three sessions with no event is reported in `/where` as unverified, not assumed to work.
