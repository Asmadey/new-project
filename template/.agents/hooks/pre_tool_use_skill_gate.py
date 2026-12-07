#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.8"
# ///
"""
PreToolUse hook - no external skill reaches the skills folders without the audit.

Every external skill goes through NVIDIA SkillSpector first:
`.agents/skills/skillspector/scripts/skill-gate.sh` clones into /tmp, scans, and only
then copies an APPROVE (or human-approved CAUTION) skill in. This hook closes the side
doors a Bash command could take around that script:

    npx skills add ... / claude plugin install ...        installers that write skills directly
    git clone | gh repo clone | curl | wget ... skills/   downloading into a skills folder
    cp | mv | rsync | ln | tar | unzip <outside> skills/  copying an unaudited folder in

Writing your own SKILL.md with Write/Edit is authoring, not installing, and is not blocked.
This is a seatbelt, not a wall: it matches command text. Fails OPEN on its own errors.

    exit 0 -> allow     exit 2 -> block, stderr goes to the agent
"""

import json
import re
import sys

GATE_SCRIPT = "skill-gate.sh"
SKILL_DIR = r"(?:\.claude|\.agents|\.codex|\.cursor|\.grok)/skills(?:/|\b)"
INSTALLERS = [
    r"\bskills(?:@[\w.\-]+)?\s+add\b",
    r"\bplugin\s+(?:install|marketplace\s+add)\b",
]
FETCH = r"\b(?:git\s+clone|gh\s+repo\s+clone|degit|curl|wget|svn\s+export)\b"
COPY = r"\b(?:cp|mv|rsync|ln|tar|unzip|ditto)\b"
OUTSIDE = r"(?:^|[\s'\"=])(?:/|~|\$HOME|\$\{HOME\}|\.\./)"

MESSAGE = (
    "SKILL_GATE: external skills are installed only through the SkillSpector gate.\n"
    "  1. bash .agents/skills/skillspector/scripts/skill-gate.sh audit <git-url|path>   (clones into /tmp, scans)\n"
    "  2. read the findings and the source, report the verdict to the human\n"
    "  3. bash .agents/skills/skillspector/scripts/skill-gate.sh install <same source> <name> [--approved \"...\"]\n"
    "APPROVE installs, CAUTION needs the human's explicit yes, REJECT is not installed. "
    "Do not work around this hook. Details: skill `skillspector`."
)


def bypasses_gate(command: str) -> str:
    if GATE_SCRIPT in command:
        return ""
    for pattern in INSTALLERS:
        if re.search(pattern, command):
            return "skill installer"
    if not re.search(SKILL_DIR, command):
        return ""
    if re.search(FETCH, command):
        return "download into a skills folder"
    if re.search(COPY, command) and re.search(OUTSIDE, command):
        return "copy from outside the project into a skills folder"
    return ""


def main() -> None:
    try:
        data = json.load(sys.stdin)
        if data.get("tool_name") not in ("Bash", "PowerShell"):
            sys.exit(0)
        command = (data.get("tool_input") or {}).get("command") or ""
        reason = bypasses_gate(command)
        if reason:
            print(f"{MESSAGE}\nBlocked: {reason}.", file=sys.stderr)
            sys.exit(2)
        sys.exit(0)
    except SystemExit:
        raise
    except Exception:
        sys.exit(0)


if __name__ == "__main__":
    main()
