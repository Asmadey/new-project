#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.8"
# ///
"""
PreToolUse hook - protected paths (the constitution the agent may not edit).

Some files define the rules of the game: governance docs, CI config, security
invariants, the test ratchet, the mutation set. An agent that can edit its own rules
or its own exam can always "pass". This hook makes those edits impossible without a
human: list globs in `.agents/protected-paths.json` and any Write/Edit/MultiEdit/
NotebookEdit on a match is blocked (exit 2) with the reason sent back to the agent.

Bash is checked heuristically: a command that names a protected path literally AND
contains a write-ish token (`>`, `tee`, `sed -i`, `mv`, `rm`, `cp`, `git checkout`,
`git restore`, `truncate`) is blocked. That is a seatbelt, not a wall: an agent can
build a path at runtime. The real guarantee is CODEOWNERS / branch protection.

No config file = allow everything (fails open on any error).
Pattern from coleam00/dark-factory-experiment FACTORY_RULES section 5 (original code).
"""

import fnmatch
import json
import re
import sys
from pathlib import Path

CONFIG_PATH = ".agents/protected-paths.json"
EDIT_TOOLS = ("Edit", "MultiEdit", "Write", "NotebookEdit")
WRITEISH = re.compile(r"(>|\btee\b|\bsed\s+-i|\bmv\b|\brm\b|\bcp\b|\btruncate\b|\bgit\s+(checkout|restore|rm)\b)")


def load_patterns(root: Path) -> list:
    try:
        data = json.loads((root / CONFIG_PATH).read_text(encoding="utf-8"))
    except Exception:
        return []
    patterns = data.get("paths", []) if isinstance(data, dict) else []
    return [p for p in patterns if isinstance(p, str) and p.strip()]


def relative(root: Path, raw: str) -> str:
    try:
        path = Path(raw)
        if not path.is_absolute():
            path = root / path
        return path.resolve().relative_to(root.resolve()).as_posix()
    except Exception:
        return str(raw).replace("\\", "/")


def matches(rel: str, patterns: list) -> str:
    for pattern in patterns:
        if fnmatch.fnmatch(rel, pattern) or (pattern.endswith("/**") and rel.startswith(pattern[:-3])):
            return pattern
    return ""


def main() -> None:
    try:
        data = json.load(sys.stdin)
        tool = data.get("tool_name", "")
        tool_input = data.get("tool_input", {}) or {}
        root = Path(data.get("cwd") or ".")
        patterns = load_patterns(root)
        if not patterns:
            sys.exit(0)

        hit = ""
        if tool in EDIT_TOOLS:
            raw = tool_input.get("file_path") or tool_input.get("notebook_path") or ""
            if raw:
                rel = relative(root, raw)
                hit = matches(rel, patterns) and rel
        elif tool in ("Bash", "PowerShell"):
            command = str(tool_input.get("command", ""))
            if WRITEISH.search(command):
                for pattern in patterns:
                    literal = pattern[:-3] if pattern.endswith("/**") else pattern
                    if literal and not any(c in literal for c in "*?[") and literal in command:
                        hit = literal
                        break

        if hit:
            print(
                f"BLOCKED: `{hit}` is a protected path (see {CONFIG_PATH}).\n"
                "Protected files define the rules, the ratchet or the tests of record, so only a "
                "human may change them. Describe the change you need and why, and stop.",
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
