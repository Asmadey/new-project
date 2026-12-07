#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.8"
# ///
"""
PreToolUse hook - the guard.

Fires BEFORE every matched tool call. If the call crosses a line, it prints the reason to stderr and
exits 2: the agent runtime stops the tool and hands the reason back to the agent.

Two guarantees:
  1. The agent does not read machine credentials that are not this project's: ssh keys, .pem/.key files,
     ~/.aws/credentials, .netrc, credentials.json.
  2. The agent never runs a destructive `rm -rf`.

The project's own `.env` is NOT guarded: the owner decided (2026-11-17) that the agent may read it and
show keys in the session. What stays forbidden is sending them out (commit, PR, public share): that is
a rule in AGENTS.md and `.gitignore`, not this hook.

Everything else is allowed (exit 0). The hook FAILS OPEN: any unexpected error exits 0.
"""

import json
import re
import sys

SECRET_PATH = re.compile(r"\.pem\b|\.key\b|id_rsa|id_ed25519|\.ssh/|\.aws/credentials|\.netrc|credentials\.json", re.IGNORECASE)

BLOCKED_SECRET_MESSAGE = (
    "BLOCKED: this is a machine credential (ssh key, .pem/.key, cloud or netrc credentials), not a project file. "
    "Check a key by name with python3 .agents/scripts/env_check.py NAME; get keys for commands from Automic Vault."
)
BLOCKED_RM_MESSAGE = "BLOCKED: refusing to run a recursive-force delete (rm -rf)."


def is_secret_access(tool_name: str, tool_input: dict) -> bool:
    """True if the call names a machine credential file."""
    if tool_name in ("Read", "Edit", "MultiEdit", "Write", "NotebookEdit"):
        target = str(tool_input.get("file_path", ""))
    elif tool_name in ("Grep", "Glob"):
        target = f"{tool_input.get('pattern', '')} {tool_input.get('path', '')}"
    elif tool_name in ("Bash", "PowerShell"):
        # Quotes are folded away so a split-quote spelling of the same file name does not slip past.
        target = str(tool_input.get("command", "")).replace("'", "").replace('"', "")
    else:
        return False
    return bool(SECRET_PATH.search(target.replace("\\", "/")))


def is_dangerous_rm(tool_name: str, tool_input: dict) -> bool:
    """True if a shell command is a recursive-force delete (rm -rf and variants)."""
    if tool_name not in ("Bash", "PowerShell"):
        return False
    command = " ".join(str(tool_input.get("command", "")).lower().split())
    return bool(
        re.search(r"\brm\b.*-[a-z]*r[a-z]*f", command)
        or re.search(r"\brm\b.*-[a-z]*f[a-z]*r", command)
        or re.search(r"\brm\b.*--recursive.*--force", command)
        or re.search(r"\brm\b.*--force.*--recursive", command)
    )


def main() -> None:
    try:
        data = json.load(sys.stdin)
        tool_name = data.get("tool_name", "")
        tool_input = data.get("tool_input", {}) or {}
        if is_secret_access(tool_name, tool_input):
            print(BLOCKED_SECRET_MESSAGE, file=sys.stderr)
            sys.exit(2)
        if is_dangerous_rm(tool_name, tool_input):
            print(BLOCKED_RM_MESSAGE, file=sys.stderr)
            sys.exit(2)
        sys.exit(0)
    except Exception:
        sys.exit(0)  # fail open: a hook error never stops the agent


if __name__ == "__main__":
    main()
