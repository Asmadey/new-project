---
name: piv-implement
description: Executes an implementation plan task-by-task with validation at every step. Use when you have a completed feature plan and want to implement it in one pass.
argument-hint: "[task id, e.g. T-007]"
---

# Execute: Implement from Plan

## Plan to Execute

Read the plan for task `$ARGUMENTS` in `docs/PLAN.md`: exactly the text between `<!-- plan:$ARGUMENTS start -->` and `<!-- plan:$ARGUMENTS end -->`. No such section: STOP and run `piv-plan-implementation` first; plans live only there.

## Before you start — work on a feature branch

A ticket gets built on its own branch, so it can become one PR. **Ideally you're already on that branch — cut it
before planning — so the plan commit you made is on it and rides into the PR; a plan committed on the base branch
won't be in this branch's PR.** If you're still on base, this step creates the branch now. Detect the base branch
(don't hardcode `main`): `git symbolic-ref refs/remotes/origin/HEAD 2>/dev/null | sed 's@^refs/remotes/origin/@@'`
(fallback `main`).

- **On the base branch, clean** → create one: `git checkout -b feature/<task-id>-<slug>`.
- **Already on a feature branch or in a worktree** → use it.
- **On the base branch with uncommitted changes** → STOP: commit or stash first.

(One branch per ticket is also what makes parallel worktrees clean later.)

## Execution Instructions

### 1. Read and Understand

- Read the ENTIRE plan carefully
- Understand all tasks and their dependencies
- Note the validation commands to run
- Review the testing strategy

### 2. Execute Tasks in Order

For EACH task in "Step by Step Tasks":

#### a. Navigate to the task
- Identify the file and action required
- Read existing related files if modifying

#### b. Red test first (skill `tdd`)
- A task that adds or changes behavior starts with **one** failing test for **one** slice of that behavior, then
  only enough code to pass it; repeat slice by slice. Never write all tests first or all code first.
- The seams under test come from the task's `WHEN … THEN …` criteria and the plan's testing strategy. Ask the human
  only when neither names the public interface to test at.
- The test must fail for the right reason before you write the code (`.agents/rules/testing.md`): a missing
  import or wrong signature is a broken test, not a red one.
- Pure wiring, config or docs with no behavior of its own: no test, say so in the report.

#### c. Implement the slice
- Follow the detailed specifications exactly
- Maintain consistency with existing code patterns
- Add types and documentation the way the project already does
- Add structured logging where appropriate

#### d. Verify as you go
- After each file change, check syntax
- Ensure imports are correct
- Verify types are properly defined
- **Run the task's own `VALIDATE` command before starting the next task.** Every task in the plan carries one.
  A task is not done until its check passes — if it fails, fix it now rather than carrying the failure forward.
  The full suite still runs at step 4; this is the per-task gate that keeps step 4 from becoming a pile-up.

### 3. Check the tests against the acceptance criteria

The tests were written slice by slice in step 2; none are added in bulk now.

- Every `WHEN … THEN …` criterion of the task has a test or a `/qa` scenario; name any that has neither.
- Edge cases get a test only when the plan or a criterion names them, not invented ones.

### 4. Run Validation Commands

Execute ALL validation commands from the plan in order:

```bash
# Run each command exactly as specified in plan
```

If any command fails:
- Fix the issue
- Re-run the command
- Continue only when it passes

### 5. Final Verification

Before completing:

- ✅ All tasks from plan completed
- ✅ Each behavior slice had a red test before its code, and all tests pass
- ✅ All validation commands pass
- ✅ Code follows project conventions
- ✅ Documentation added/updated as needed

## Output — write an implementation report

Write a short report to `.agents/reports/<task-id>-report.md` (and print the summary). This is what the PR body
and the `piv-review-pr` gate read — especially the **deviations** (a documented deviation is an *intentional*
decision the reviewer should not flag):

```markdown
# Implementation Report — <feature>

**Plan**: docs/PLAN.md#<task-id>   **Branch**: <feature/...>   **Status**: COMPLETE | PARTIAL

## Summary
{What was built, 2-4 sentences.}

## Tasks completed
- [task] → `path/to/file` (CREATE/UPDATE)

## Tests added
{Test files + cases + results.}

## Validation results
{Type-check / lint / tests / build — pass/fail with counts.}

## Deviations from the plan
{What changed vs the plan and WHY — or "none". This is the reviewer's signal of intent.}

## Issues encountered
{Anything notable, or "none".}
```

### Ready for the next step
- Task status: `python3 .agents/scripts/tasks.py set <id> status=review` once the work is committed on the branch.
- Confirm all changes are complete and validations pass.
- Next: `piv-commit` the work, then `piv-create-pr` to open the PR (the report fills the PR body), then `piv-review-pr`.

