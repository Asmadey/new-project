#!/usr/bin/env python3
"""MUTATION TESTING: break the software on purpose and require the gate to notice.

    python harness/mutations/run.py

The only check that measures the HARNESS rather than the code. "Is this build good?"
and "would this gate know if it were not?" are different questions; until a defect has
been injected and caught there is no evidence any check can fail at all.

Mutates IN PLACE and restores with `git checkout --`, so the tree must be CLEAN first.
Every restore happens in a `finally`; if the process is killed mid-defect, `git status`
shows exactly one modified file and `git checkout -- <file>` is the fix.

defects.json:
  {"gate": "python harness/ci.py --quick",       # optional, this is the default
   "defects": [{"id": "...", "file": "src/x.py", "find": "LIMIT = 25", "replace": "LIMIT = 100",
                "why": "which invariant this breaks"}]}
A defect whose `find` text is not in the file is NOT_INJECTED and fails the run: a mutation
that silently did not happen proves nothing. Choose defects that break BEHAVIOUR, not types:
a compiler catching them tells you nothing about your tests. PROTECT defects.json from
the agent, or it can pass this by editing its own exam.

Emits MUTATIONS_TOTAL, MUTATIONS_CAUGHT, MUTATIONS_NOT_INJECTED. Exit 0 only if all caught.
Inspired by coleam00/dark-factory-experiment (original code).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
DEFECTS = Path(__file__).resolve().parent / "defects.json"


def git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)


def main() -> int:
    spec = json.loads(DEFECTS.read_text(encoding="utf-8"))
    defects = spec.get("defects", [])
    gate = spec.get("gate", f'"{sys.executable}" harness/ci.py --quick')
    if not defects:
        print("MUTATIONS_ABSENT defects.json lists no defects", flush=True)
        return 0
    if git("status", "--porcelain").stdout.strip():
        print("MUTATIONS_REFUSED the working tree is not clean; commit or stash first", flush=True)
        return 2

    caught = not_injected = 0
    for defect in defects:
        path = ROOT / defect["file"]
        original = path.read_text(encoding="utf-8")
        if defect["find"] not in original:
            print(f"NOT_INJECTED {defect['id']}: text not found in {defect['file']}", flush=True)
            not_injected += 1
            continue
        try:
            path.write_text(original.replace(defect["find"], defect["replace"], 1), encoding="utf-8")
            result = subprocess.run(gate, shell=True, cwd=ROOT, capture_output=True, text=True,
                                    env={**os.environ, "FACTORY_IN_MUTATION": "1"})
        finally:
            git("checkout", "--", defect["file"])
        if result.returncode != 0:
            caught += 1
            print(f"CAUGHT {defect['id']}", flush=True)
        else:
            print(f"ESCAPED {defect['id']}: the gate stayed green with this defect in place. "
                  f"Why it matters: {defect.get('why', '')}", flush=True)

    total = len(defects)
    print(f"MUTATIONS_TOTAL={total}", flush=True)
    print(f"MUTATIONS_CAUGHT={caught}", flush=True)
    print(f"MUTATIONS_NOT_INJECTED={not_injected}", flush=True)
    return 0 if caught == total and not_injected == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
