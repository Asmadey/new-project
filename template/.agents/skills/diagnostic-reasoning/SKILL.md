---
name: diagnostic-reasoning
description: Procedure for diagnosing a reported bug before touching code. Use before scoping a bug fix, before acting on someone else's diagnosis, and whenever a cause is being guessed. Owns end-user-aligned reproduction, trigger/mask/symptom separation, comparison with a working path, the smallest counterfactual, and deliberate search for disconfirming evidence.
---

<!-- Adapted from kunchenguid/firstmate (MIT), .agents/skills/diagnostic-reasoning. -->

# Diagnostic reasoning

Use this before deciding what a bug is. A confident story is not a diagnosis.

## 1. Establish the observed behavior
- Start from what the end user sees, not an internal error string or a favorite hypothesis.
- Reproduce end to end along the real user path when feasible and safe. If not, state the limitation and the closest path used; do not present it as equivalent evidence.
- Record expected behavior, observed behavior, setup, inputs and how repeatable it is, before naming a cause.

## 2. Separate three facts (never merge them into one label)
- **Initiating trigger**: the event, input or transition that starts the faulty behavior.
- **Masking condition**: the independent state, timing, cache, configuration or path difference that hides or exposes the fault.
- **Visible symptom**: what the user or operator actually observes, possibly several layers downstream.

## 3. Test the explanation
- Compare the failing path with a path that is known to work. Find the earliest meaningful divergence in inputs, state, dependencies, timing and control flow.
- Read history (blame, commits, migrations) when it explains why the paths diverged. The most recent nearby change is not causal without evidence.
- Name the smallest counterfactual that should change the outcome if the leading explanation is true. Change one condition at a time and record: symptom appears, disappears, or stays.
- Seek disconfirming evidence on purpose: say which observation would falsify the explanation, run that check, and keep contradictory results instead of explaining them away.
- The final explanation must account for both the failure and the success.

## 4. Report and act
- Separate observed facts from hypotheses and list the uncertainty that could change the fix scope.
- Before acting, check the claimed cause explains the user-path reproduction and the working path without leaning on an untested masking condition. If a load-bearing element is missing, run a focused follow-up investigation; confidence is not proof.
- A diagnosis is evidence, not permission to change code. The reproduction becomes the regression test once a fix is authorized (see `.agents/rules/testing.md`).
