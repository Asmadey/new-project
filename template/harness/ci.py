#!/usr/bin/env python3
"""The validation gate: one ordered ladder, one definition of "green".

    python harness/ci.py            full gate: static, secrets, design, unit, deps, e2e, mutations
    python harness/ci.py --quick    the cheap subset an agent runs on itself (static, secrets, unit)

Every COMMAND lives in harness.config.json; this file only runs the ladder and keeps
it honest. Pattern adapted from coleam00/dark-factory-experiment (ideas only, code is
original). The contract, in four parts:

  1. A POSITIVE marker for every rung that ran (STATIC_OK, UNIT_PASSED tests=N, ...).
     Nobody greps for the absence of "error".
  2. A COUNT wherever one exists. A skipped check and a passed check look identical
     without one, and ZERO TESTS DISCOVERED IS NOT A PASS.
  3. Exit NON-ZERO when the software is broken; a TIMEOUT IS A FAILURE, never a skip.
  4. ABSENCE IS LOUD: a rung with no command prints <RUNG>_SKIPPED, it never stays silent.

harness/floor.json is the ratchet: observed counts must be >= the floors. Keep floors
EQUAL to what is observed (zero slack) and protect the file (see .agents/protected-paths.json)
so an agent cannot lower a number to make a deletion pass.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
QUICK = "--quick" in sys.argv
CONFIG = json.loads((HERE / "harness.config.json").read_text(encoding="utf-8"))
ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")  # colour codes: some runners (vitest on GitHub Actions) colour even into a pipe
SKIPPED: list[str] = []  # rungs with no command: named again on the final GATE_OK line


def run(cmd: str, timeout: int) -> tuple[int, str]:
    """Run one command in the project root. Kills the whole process group on timeout."""
    proc = subprocess.Popen(cmd, shell=True, cwd=ROOT, text=True, encoding="utf-8",
                            errors="replace", stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            start_new_session=True)
    try:
        out, _ = proc.communicate(timeout=timeout)
        return proc.returncode, ANSI.sub("", out or "")
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            pass
        out, _ = proc.communicate()
        return 124, ANSI.sub("", out or "") + f"\nTIMEOUT after {timeout}s"


def gate_ok(mode: str) -> int:
    """A green gate that skipped rungs says so on its last line: green is not the same as checked."""
    print(f"GATE_OK mode={mode}" + (f" skipped={','.join(SKIPPED)}" if SKIPPED else ""), flush=True)
    return 0


def fail(rung: str, detail: str = "") -> int:
    """Name the rung that actually stopped the run."""
    if detail:
        print(detail.strip()[-2000:], flush=True)
    print(f"GATE_FAILED: {rung}", flush=True)
    return 1


def floor(name: str) -> int:
    try:
        return int(json.loads((HERE / "floor.json").read_text(encoding="utf-8")).get(name, 0))
    except (OSError, ValueError):
        return 0


def rung(name: str, marker: str, timeout_key: str = "timeout_s", optional_tool: bool = False) -> tuple[bool, str]:
    """Run configured command `name`. Returns (ok, output); prints SKIPPED when unset.
    optional_tool: the command's program is a machine tool the human installs (a scanner); while it is not on
    PATH the rung is skipped loudly instead of failing, so a project without it is not red."""
    cmd = str(CONFIG.get(name, "")).strip()
    if not cmd:
        print(f"{marker}_SKIPPED no '{name}' command in harness.config.json", flush=True)
        SKIPPED.append(name)
        return True, ""
    tool = shlex.split(cmd)[0] if optional_tool else ""
    if tool and not shutil.which(tool):
        print(f"{marker}_SKIPPED {tool} is not installed (install steps: .agents/setup-queue.md or harness/README.md)", flush=True)
        SKIPPED.append(name)
        return True, ""
    code, out = run(cmd, int(CONFIG.get(f"{name}_timeout_s", CONFIG.get(timeout_key, 300))))
    if code != 0:
        fail(name, out)
        return False, out
    return True, out


def main() -> int:
    print(f"HARNESS_START mode={'quick' if QUICK else 'full'}", flush=True)

    ok, _ = rung("static", "STATIC")
    if not ok:
        return 1
    if str(CONFIG.get("static", "")).strip():
        print("STATIC_OK", flush=True)

    # Secrets in git history and in the staged change (gitleaks); local and offline, so it is in --quick too.
    ok, _ = rung("secrets", "SECRETS", optional_tool=True)
    if not ok:
        return 1
    if "secrets" not in SKIPPED:
        print("SECRETS_OK", flush=True)

    # The backlog is part of the contract: a broken one is red. Where it lives and how it is checked comes from
    # the planning contract (.agents/planning.json: "backlog", "validate"); without one, the built-in backlog
    # docs/tasks.json (decision TD-001) checked by tasks.py.
    contract = {}
    contract_file = ROOT / ".agents" / "planning.json"
    if contract_file.is_file():
        try:
            contract = json.loads(contract_file.read_text(encoding="utf-8"))
        except ValueError:
            return fail("tasks", "TASKS_ERROR: .agents/planning.json is not valid JSON")
    backlog = ROOT / contract.get("backlog", "docs/tasks.json")
    validate = contract.get("validate", "python3 .agents/scripts/tasks.py validate")
    if validate.startswith("python3 "):
        validate = f'"{sys.executable}" ' + validate[len("python3 "):]
    if validate and backlog.exists():
        code, out = run(validate, 60)
        print(out.strip(), flush=True)
        if code != 0:
            return fail("tasks")
    else:
        print(f"TASKS_SKIPPED no {backlog.relative_to(ROOT).as_posix()}" if validate else "TASKS_SKIPPED the planning contract has no validate command", flush=True)

    # Design lint (optional, UI projects): a deterministic detector over the code, no LLM. A command in
    # harness.config.json ("design", see harness/stacks.json) turns it on; without one the rung is loud.
    ok, _ = rung("design", "DESIGN")
    if not ok:
        return 1
    if str(CONFIG.get("design", "")).strip():
        print("DESIGN_OK", flush=True)

    ok, out = rung("unit", "UNIT")
    if not ok:
        return 1
    if str(CONFIG.get("unit", "")).strip():
        pattern = str(CONFIG.get("unit_count_pattern", "")).strip()
        if not pattern:
            return fail("unit", "UNIT_ERROR: set unit_count_pattern (one capture group) - without "
                                "a count, a passing suite and an empty one look identical")
        match = re.search(pattern, out)
        ran = int(match.group(1)) if match else 0
        if ran == 0:
            return fail("unit", "UNIT_ERROR: the runner reported 0 tests. A suite that ran "
                                "nothing did not pass. If the count is real, fix unit_count_pattern. "
                                "Last lines of its output:\n" + "\n".join(out.strip().splitlines()[-12:]))
        if ran < floor("unit_tests"):
            return fail("unit", f"RATCHET: {ran} tests < floor {floor('unit_tests')} "
                                "(tests were deleted; floors only move up, in a human commit)")
        print(f"UNIT_PASSED tests={ran}", flush=True)

    if QUICK:
        return gate_ok("quick")

    # Known-vulnerable dependencies in the lockfiles (osv-scanner sends package names and versions to OSV.dev,
    # never the code); full gate only because it needs the network.
    ok, _ = rung("deps", "DEPS", optional_tool=True)
    if not ok:
        return 1
    if "deps" not in SKIPPED:
        print("DEPS_OK", flush=True)

    ok, out = rung("e2e", "E2E")
    if not ok:
        return 1
    if str(CONFIG.get("e2e", "")).strip():
        print("E2E_PASSED", flush=True)

    mutate = HERE / "mutations" / "run.py"
    defects = HERE / "mutations" / "defects.json"
    if os.environ.get("FACTORY_IN_MUTATION") == "1":
        print("MUTATIONS_SKIPPED running inside a mutation build", flush=True)
    elif mutate.exists() and defects.exists():
        code, out = run(f'"{sys.executable}" "{mutate}"', int(CONFIG.get("mutations_timeout_s", 900)))
        print(out.strip(), flush=True)
        if code != 0:
            return fail("mutations")
    else:
        print("MUTATIONS_ABSENT no harness/mutations/defects.json - this gate has never been "
              "shown to fail. A gate nobody has seen go red is a gate nobody has tested.", flush=True)

    return gate_ok("full")


if __name__ == "__main__":
    sys.exit(main())
