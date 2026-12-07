---
name: piv-plan-implementation
description: Creates an implementation plan through codebase analysis, one clarifying question cluster, and external research. Accepts a tracker ticket (Jira/Linear/GitHub key or URL, fetched from the tracker) or a free-form feature request. Use when you have a ticket or feature and need a one-pass-ready plan before writing any code.
argument-hint: "[ticket key/URL (fetched from your tracker), or a free-form feature description]"
---

# Plan a new task

## Background

Input: `$ARGUMENTS`, either a tracker ticket (a key like `ABC-123`, or a Jira / Linear / GitHub issue URL) or a free-form feature description.

Scope: produce a plan for one ticket. Write no product code. The plan is read by `piv-implement`, which has no other context, so it must name every file, pattern, doc and command the implementer needs.

Out of scope: epic-level architecture (owner: `plan-architecture`), codebase orientation (owner: `prime-codebase`), library versions and breaking changes (owner: `stack-check`).

Plan location (single owner of this rule): `docs/PLAN.md`, under `## Планы задач`, one section per task id. No other plan files, no `.claude/plans/`.

## Behaviour

### 1. Resolve the input
- Ticket: fetch it from the tracker (Jira via the Atlassian MCP, GitHub via `gh issue view`). Read summary, acceptance criteria and per-ticket context. Follow its links to the epic and the epic's architecture page. Never plan from the bare key.
- Free-form description: plan from it directly.
- Decisions found in the epic, the linked architecture page, an `## Architecture` / `## Engineering` section, or a local `architecture.md` / `engineering-plan.md` are already made: inherit them and do not reopen them. Plan only the ticket level: files, local patterns to mirror, tests. A ticket that must break an epic-level decision goes to OPEN QUESTIONS, not into a silent divergence.

### 2. Understand the feature
Extract the problem, user value, feature type (New Capability / Enhancement / Refactor / Bug Fix), complexity (Low / Medium / High), affected components. Write or refine the user story: `As a <user> I want <goal> So that <benefit>`.

### 3. Gather codebase context
Collect, with `file:line` references:
- similar implementations to mirror, plus anti-patterns to avoid (check `AGENTS.md` and `.agents/rules/`);
- naming, file layout, error handling and logging conventions;
- test framework, a similar existing test, and the coverage bar stated in the project's own rules;
- files to update, files to create, registration points (routers, config), data-model and auth patterns where relevant;
- libraries involved, how the project integrates them, and project docs about them.
Use subagents for independent searches of different areas; do the rest inline.

### 4. Clarify (GATE)
Post one numbered cluster of 3-6 questions, each with a recommended default, then end the turn and wait. Do not answer them yourself and do not continue to step 5 in the same turn. Draw questions only from what step 3 left open:
1. Scope boundary: the adjacent thing a reader would assume is in scope.
2. Pattern fork: two existing patterns fit; name both with `file:line`.
3. Contract shape: API, payload or data-model change the ticket implies but does not state.
4. Failure behavior: the error path the ticket is silent about.
5. Preference: a library or trade-off with no precedent in the codebase.
6. Done: an acceptance criterion that is missing or cannot be checked.

Rules:
- Skip categories with nothing open. If the ticket, epic and architecture settle everything, write one line saying so and continue.
- Anything the ticket, epic or architecture page already answers is not open.
- Vague answer: reflect it back as the concrete choice it leaves open and ask once more. Do not turn a vague answer into a confident plan.
- The user declines ("just write it"), or the session has no human to answer (running as a subagent): continue, and record every unanswered item as `Assumed - <assumption>, confirm before execution` in OPEN QUESTIONS / ASSUMPTIONS; the task it affects carries a `**GOTCHA**` naming it.

### 5. Research externally
Only what step 3 showed is unknown. Official docs with section anchors, known gotchas, security considerations. Library versions and breaking changes come from `stack-check` / context7, never from memory. Record each source as `[title](url#section)` plus the reason it matters.

### 6. Decide and write
Choose between alternatives with a stated reason; check order of operations, failure modes, test approach, performance and security impact. Fill the template under Output. Order STEP-BY-STEP TASKS so each test task comes before the implementation task it covers (`.agents/rules/testing.md`: red test first).

Before registering, critique the written plan as the three readers named in `AGENTS.md` (skeptical customer, competitor, future maintainer). Each objection either changes the plan or goes into OPEN QUESTIONS / ASSUMPTIONS.

### 7. Register the plan
Add the task id via `python3 .agents/scripts/tasks.py add` if the task has none. Acceptance criteria are `WHEN <condition> THEN <observable result>` and are added with `tasks.py accept <id> "WHEN ... THEN ..."`; copy them into the plan's ACCEPTANCE CRITERIA unchanged.

Revising an approved plan: edit inside its markers and add a dated line under AMENDMENTS. Never create a second section for the same id.

Escalate to the human: an epic-level decision must be broken; two acceptance criteria conflict; the ticket cannot be fetched.

## Output

### Plan template
Fill this for the implementation agent. Wrap it in markers and demote every heading by two levels (`#` -> `###`, `##` -> `####`, `###` -> `#####`):

```
<!-- plan:T-007 start -->
### T-007: <feature-name>
...template body...
<!-- plan:T-007 end -->
```

Template body (the plan is referred to as `docs/PLAN.md#T-007`; `piv-implement T-007` reads exactly the text between the markers):

```markdown
# Feature: <feature-name>

## Feature Description
<purpose and value to users>

## User Story
As a <user> I want <goal> So that <benefit>

## Problem Statement
<the specific problem or opportunity>

## Solution Statement
<proposed approach and why it solves the problem>

## Out of Scope / Non-Goals
- Not included: <thing> (deferred to <later / separate ticket>)
- Not changing: <existing behavior left alone>

## Feature Metadata
**Feature Type**: ... **Estimated Complexity**: ... **Primary Systems Affected**: ... **Dependencies**: ...

## Related Work
**Implements**: <ticket id / link>   **Epic**: <epic link or engineering-plan path>
**Back-references** (plans this builds on): `docs/PLAN.md#T-<id>` - Why: ...
**Forward-references** (plans that extend or supersede this): (none yet)

## CONTEXT REFERENCES
### Files to read before implementing
- `path/to/file` (lines a-b) - Why: <pattern to mirror>
### New files to create
- `path/to/new_file` - <purpose>
### Documentation to read before implementing
- [title](url#section) - Why: ...
### Patterns to follow
<naming, error handling, logging, other: short real excerpts from this codebase>

## IMPLEMENTATION PLAN
Phases run top to bottom. Add `**Depends on:**` / `**Independent of:**` under a phase header only where that changes execution order or allows parallel runs.
### Phase 1: Foundation   <schemas, types, interfaces, dependencies>
### Phase 2: Core Implementation   <business logic, service layer, endpoints, models>
### Phase 3: Integration   <registration, configuration, middleware>
### Phase 4: Testing & Validation   <edge cases, end-to-end workflow>

## STEP-BY-STEP TASKS
Execute in order, top to bottom. Each task is atomic and independently testable. Action keywords: CREATE, UPDATE, ADD, REMOVE, REFACTOR, MIRROR.
### {ACTION} {target_file}
- **IMPLEMENT**: <specific detail>
- **PATTERN**: <file:line>
- **IMPORTS**: <required imports>
- **GOTCHA**: <known constraint>
- **VALIDATE**: `<non-interactive command>`
- **SATISFIES**: <acceptance criterion this task advances, e.g. AC #2>

## TESTING STRATEGY
Unit, integration, and the specific edge cases that must be tested, in the project's existing test style.

## VALIDATION COMMANDS
Level 1 style/lint; Level 2 unit; Level 3 integration; Level 4 manual (API calls, UI steps). Project commands only, taken from the table in `AGENTS.md`.

## ACCEPTANCE CRITERIA
- [ ] WHEN <condition> THEN <observable result>

## OPEN QUESTIONS / ASSUMPTIONS
<assumptions the plan makes; questions whose different answer changes the plan>

## NOTES
<free-form reasoning: rejected alternatives, tradeoffs, rollout risk>

## AMENDMENTS
<append-only, newest last: ISO date - what changed and why>
```

### Plan quality bar (check before reporting)
- Every task has a runnable `VALIDATE` command and a `SATISFIES` line.
- Every pattern reference carries `file:line`; every URL carries a section anchor where one exists.
- Someone unfamiliar with the codebase can implement from the plan alone.
- Step 4 was asked and answered, or recorded as nothing open.

### Report to the user
Summary of feature and approach; `docs/PLAN.md#T-<id>`; complexity; key risks; confidence for one-pass success as a number out of 10 with the single biggest reason it is not 10.
