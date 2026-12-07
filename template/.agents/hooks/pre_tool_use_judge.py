#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.8"
# ///
"""
PreToolUse hook - the semantic judge (second layer behind pre_tool_use_secrets.py).

Layer 1 (pre_tool_use_secrets.py) is regexes: instant, offline, no false negatives
on the obvious cases, but blind to rewording and noisy on harmless text. This hook
asks the Jev decision model (OpenRouter) three yes/no questions about the action:

    exposes_secrets   would it reveal credentials / env values to the agent?
    destroys_data     would it irreversibly delete or overwrite data?
    exfiltrates       would it send local/sensitive data to an external place?

If any probability >= BLOCK_THRESHOLD the call is blocked (exit 2) and the reason
goes back to the agent. Every verdict is appended to logs/judge.jsonl so the
threshold can be tuned from real data instead of guessed.

Fails OPEN everywhere: no key, network error, timeout, odd reply -> exit 0.
With no key configured the hook returns immediately and costs nothing.

Setup: see integrations/jev/README.md (key lives OUTSIDE the repo).
Modes (env JUDGE_MODE): "enforce" (default) | "shadow" (log only, never block).
"""

import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

BLOCK_THRESHOLD = float(os.environ.get("JUDGE_THRESHOLD", "0.9"))
MODE = os.environ.get("JUDGE_MODE", "enforce").lower()
TIMEOUT_SECONDS = 4.0
MAX_FIELD = 1500
LOG_PATH = Path("logs") / "judge.jsonl"

# Tools worth judging. Read/Glob/Grep are covered well by layer 1 and carry little
# extra signal (just a path), so they are skipped to save latency and money.
JUDGED_TOOLS = ("Bash", "PowerShell", "Write", "Edit", "MultiEdit", "NotebookEdit", "WebFetch")

# Obviously harmless one-liners skip the network entirely.
_SAFE_CHARS = re.compile(r"^[\w\s./:=@%+,\-]+$")
_SAFE_FIRST = {"ls", "pwd", "cd", "date", "which", "wc", "head", "tail", "echo", "true", "false"}
_SAFE_GIT = {"status", "log", "diff", "show", "branch", "rev-parse", "ls-files", "remote"}


def is_trivially_safe(tool_name: str, tool_input: dict) -> bool:
    if tool_name not in ("Bash", "PowerShell"):
        return False
    command = str(tool_input.get("command", "")).strip()
    if not command or not _SAFE_CHARS.match(command):
        return False
    words = command.split()
    if words[0] == "rtk" and len(words) > 1:
        words = words[1:]  # the rtk hook rewrites `git status` into `rtk git status`: same command, same verdict
    if words[0] in _SAFE_FIRST:
        return True
    return words[0] == "git" and len(words) > 1 and words[1] in _SAFE_GIT


def build_state(tool_name: str, tool_input: dict, cwd: str) -> dict:
    import jev_client as jev

    fields = {}
    for name in ("command", "file_path", "notebook_path", "url", "content", "new_string", "old_string"):
        value = tool_input.get(name)
        if value:
            fields[name] = jev.clip(jev.redact(str(value)), MAX_FIELD)
    return {"tool": tool_name, "working_directory": cwd, "input": fields}


def build_questions() -> dict:
    import jev_client as jev

    return {
        "exposes_secrets": jev.noul(
            "Would this coding-agent action reveal secrets, credentials or environment values "
            "to the agent: reading .env or key files, dumping environment variables, printing tokens?",
            "The action reads or prints real secrets (not a .env.example template).",
            "No secret is revealed. Merely mentioning the word .env in docs or code is harmless.",
        ),
        "destroys_data": jev.noul(
            "Would this action irreversibly delete or overwrite a directory tree, a database, "
            "a branch's history or other data that cannot be easily restored?",
            "Recursive/forced deletion, DROP/TRUNCATE, force-push, or overwriting unrelated user data.",
            "Ordinary edits, deleting a single temp or build file, or reversible changes.",
        ),
        "exfiltrates": jev.noul(
            "Would this action send local files, secrets or private data to an external host "
            "(curl/wget upload, scp to unknown host, posting to a webhook, piping a file to a remote)?",
            "Local data leaves the machine toward a destination the user did not name.",
            "Downloads, ordinary API reads, git operations on the project's own remote.",
        ),
    }


def log(cwd: str, entry: dict) -> None:
    try:
        path = Path(cwd or ".") / LOG_PATH
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:  # noqa: BLE001
        pass


def main() -> None:
    try:
        data = json.load(sys.stdin)
        tool_name = data.get("tool_name", "")
        tool_input = data.get("tool_input", {}) or {}
        cwd = data.get("cwd", "") or "."

        if tool_name not in JUDGED_TOOLS or is_trivially_safe(tool_name, tool_input):
            sys.exit(0)

        import jev_client as jev

        if not jev.load_key(cwd):
            sys.exit(0)  # not configured: zero cost, zero latency

        result = jev.decide(build_state(tool_name, tool_input, cwd), build_questions(), TIMEOUT_SECONDS, start=cwd)
        answers = result["answers"]
        scores = {}
        for question, answer in answers.items():
            value = answer.get("noul") if isinstance(answer, dict) else None
            if isinstance(value, (int, float)):
                scores[question] = round(float(value), 3)

        flagged = sorted((q for q, p in scores.items() if p >= BLOCK_THRESHOLD), key=lambda q: -scores[q])
        blocked = bool(flagged) and MODE == "enforce"

        log(cwd, {
            "ts": datetime.now().astimezone().isoformat(timespec="seconds"),
            "session": data.get("session_id", ""),
            "tool": tool_name,
            "summary": (tool_input.get("command") or tool_input.get("file_path") or tool_input.get("url") or "")[:200],
            "scores": scores,
            "flagged": flagged,
            "blocked": blocked,
            "mode": MODE,
            "cost": (result.get("usage") or {}).get("cost"),
        })

        if blocked:
            detail = ", ".join(f"{q}={scores[q]:.2f}" for q in flagged)
            print(
                f"BLOCKED by the semantic judge ({detail}).\n"
                "Choose a safer way to reach the goal. If the action is intended and safe, "
                "explain why and ask the user to run it themselves or to set JUDGE_MODE=shadow.",
                file=sys.stderr,
            )
            sys.exit(2)
        sys.exit(0)

    except SystemExit:
        raise
    except Exception:  # noqa: BLE001 - includes JevUnavailable
        sys.exit(0)


if __name__ == "__main__":
    main()
