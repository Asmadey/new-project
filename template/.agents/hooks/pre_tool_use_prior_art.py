#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.8"
# ///
"""
PreToolUse hook - check prior art before the first line of product code.

The expensive mistake is building the hard part before checking whether it is already
solved and published, with the failure modes known. So the first Write/Edit of a source
file is blocked until PRIOR_ART.md exists in the project root and holds one of:

    a result with arXiv citations   (skill `neuroarxiv`, command /prior-art)
    SKIP: <reason>                  (CRUD, glue code, an existing codebase, approach already fixed)

The hook checks that the decision was made and written down. It does not judge the
content: the human reads PRIOR_ART.md. Docs, config, the harness and `.claude/` are
never gated. Fails OPEN on its own errors.

    exit 0 -> allow     exit 2 -> block, stderr goes to the agent
"""

import json
import os
import re
import sys
from pathlib import Path

PRIOR_ART_FILE = "PRIOR_ART.md"
CODE_SUFFIXES = {
    ".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".go", ".rs", ".java", ".kt", ".swift",
    ".rb", ".php", ".cs", ".c", ".h", ".cc", ".cpp", ".hpp", ".m", ".scala", ".ex", ".exs",
    ".dart", ".vue", ".svelte", ".sql", ".sh", ".ipynb",
}
NOT_PRODUCT = (".claude/", ".agents/", ".github/", "harness/", "graft/", "node_modules/", ".unlazy/")
SKIP = re.compile(r"^\s*SKIP:\s*\S.{4,}", re.M)
ARXIV = re.compile(r"arxiv\.org/(?:abs|pdf)/\d{4}\.\d{4,5}|\barXiv:\s*\d{4}\.\d{4,5}", re.I)

MESSAGE = (
    "PRIOR_ART_REQUIRED: no product code before the prior-art check.\n"
    "  Run /prior-art (skill `neuroarxiv`) on the idea in VISION.md / MISSION.md and save the result to "
    "PRIOR_ART.md: the recommended path, arXiv citations, known pitfalls.\n"
    "  If there is nothing to research (CRUD, glue code, an existing codebase, the approach is already "
    "fixed by the human), write one line in PRIOR_ART.md instead: `SKIP: <reason>`.\n"
    "Then repeat the edit. The human reads PRIOR_ART.md; do not write a SKIP to get past a real design question."
)


def project_root(start: Path) -> Path:
    env = os.environ.get("CLAUDE_PROJECT_DIR")
    if env:
        return Path(env).resolve()
    for folder in (start, *start.parents):
        if (folder / ".agents").is_dir():
            return folder
    return start


def decided(root: Path) -> bool:
    try:
        text = (root / PRIOR_ART_FILE).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    return bool(SKIP.search(text) or ARXIV.search(text))


def main() -> None:
    try:
        data = json.load(sys.stdin)
        if data.get("tool_name") not in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
            sys.exit(0)
        tool_input = data.get("tool_input") or {}
        raw = tool_input.get("file_path") or tool_input.get("notebook_path") or ""
        if not raw:
            sys.exit(0)
        start = Path(data.get("cwd") or ".").resolve()
        root = project_root(start)
        target = Path(raw) if os.path.isabs(raw) else start / raw
        try:
            rel = target.resolve().relative_to(root).as_posix()
        except ValueError:
            sys.exit(0)  # outside the project
        if target.suffix.lower() not in CODE_SUFFIXES or rel.startswith(NOT_PRODUCT):
            sys.exit(0)
        if decided(root):
            sys.exit(0)
        print(MESSAGE, file=sys.stderr)
        sys.exit(2)
    except SystemExit:
        raise
    except Exception:
        sys.exit(0)


if __name__ == "__main__":
    main()
