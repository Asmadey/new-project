#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.8"
# ///
"""
PreToolUse hook - the stop button.

`touch .agent-stop` in the project (or any parent folder) and EVERY tool call is
blocked until you delete the file. Use it when an unattended run goes wrong: it works
with the network down and needs no running process to cooperate.

Remove it with `rm .agent-stop`. Idea from coleam00/dark-factory-experiment
(scripts/factory-stop.sh); the remote-label half is not included.

This hook only fails open on ITS OWN errors, never on the presence of the file.
"""

import json
import sys
from pathlib import Path

STOP_FILE = ".agent-stop"


def main() -> None:
    try:
        data = json.load(sys.stdin)
        start = Path(data.get("cwd") or ".").resolve()
        for folder in (start, *start.parents):
            if (folder / STOP_FILE).exists():
                print(
                    f"STOPPED: {folder / STOP_FILE} exists. The human pressed the stop button. "
                    "Do not work around it. Report what you were doing and wait; "
                    f"they will remove the file when it is safe to continue.",
                    file=sys.stderr,
                )
                sys.exit(2)
        sys.exit(0)
    except SystemExit:
        raise
    except Exception:
        sys.exit(0)


if __name__ == "__main__":
    main()
