#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.8"
# ///
"""
Classify a change set into a review depth: light | standard | deep.

    uv run .agents/skills/piv-triage-pr/scripts/classify.py [--base main] [--pr 123]

Prints one JSON object. Deterministic rules set a FLOOR (sensitive paths or a big
diff always mean "deep"); the Jev model (via OpenRouter) decides the rest. With no
key or on any error it falls back to rules alone, so the skill always works.
"""

import argparse
import fnmatch
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "hooks"))
import jev_client as jev  # noqa: E402

LEVELS = ["light", "standard", "deep"]
DOC_GLOBS = ("*.md", "*.txt", "*.rst", "docs/*", "*.lock", "*lock.json", "*.svg", "LICENSE*")
SENSITIVE_GLOBS = (
    "*migration*", "*auth*", "*secret*", "*crypto*", "*permission*", "*security*",
    ".github/workflows/*", "Dockerfile*", "*.tf", ".claude/settings*.json", ".agents/hooks/*",
    "*.env*", "railway.toml", "*schema*.sql",
)
BIG_LINES, BIG_FILES = 600, 25


def sh(*args: str) -> str:
    try:
        out = subprocess.run(args, capture_output=True, text=True, timeout=30)
        return out.stdout if out.returncode == 0 else ""
    except Exception:  # noqa: BLE001
        return ""


def default_base() -> str:
    head = sh("git", "symbolic-ref", "--short", "refs/remotes/origin/HEAD").strip()
    if head:
        return head
    for name in ("origin/main", "main", "origin/master", "master"):
        if sh("git", "rev-parse", "--verify", name).strip():
            return name
    return "HEAD~1"


def gather(base: str) -> dict:
    numstat = sh("git", "diff", "--numstat", f"{base}...HEAD") or sh("git", "diff", "--numstat", "HEAD")
    diff = sh("git", "diff", f"{base}...HEAD") or sh("git", "diff", "HEAD")
    files, added, deleted = [], 0, 0
    for line in numstat.splitlines():
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        a, d, path = parts
        a = int(a) if a.isdigit() else 0
        d = int(d) if d.isdigit() else 0
        files.append({"path": path, "added": a, "deleted": d})
        added, deleted = added + a, deleted + d
    return {"files": files, "added": added, "deleted": deleted, "diff": diff}


def matches(path: str, globs) -> bool:
    low = path.lower()
    return any(fnmatch.fnmatch(low, g.lower()) or fnmatch.fnmatch(Path(low).name, g.lower()) for g in globs)


def heuristic(change: dict) -> tuple:
    files = change["files"]
    total = change["added"] + change["deleted"]
    reasons = []
    sensitive = [f["path"] for f in files if matches(f["path"], SENSITIVE_GLOBS)]
    if sensitive:
        reasons.append("sensitive paths: " + ", ".join(sensitive[:5]))
    if total >= BIG_LINES:
        reasons.append(f"large diff ({total} lines)")
    if len(files) >= BIG_FILES:
        reasons.append(f"many files ({len(files)})")
    if reasons:
        return "deep", reasons, True
    if files and all(matches(f["path"], DOC_GLOBS) for f in files) and total <= 200:
        return "light", ["docs/lockfile-only change"], False
    if total <= 30 and len(files) <= 2:
        return "light", [f"tiny change ({total} lines, {len(files)} files)"], False
    return "standard", [f"{total} lines in {len(files)} files"], False


def ask_jev(change: dict, title: str, body: str) -> dict:
    listing = "\n".join(f"{f['path']} +{f['added']} -{f['deleted']}" for f in change["files"][:150])
    state = {
        "title": jev.redact(title),
        "description": jev.clip(jev.redact(body), 1500),
        "files_changed": listing,
        "total_added": change["added"],
        "total_deleted": change["deleted"],
        "diff_excerpt": jev.clip(jev.redact(change["diff"]), 5000),
    }
    questions = {
        "review_depth": jev.choice("How much review effort does this change deserve?", {
            "light": "Docs, comments, formatting, trivial rename or config tweak. A quick skim is enough.",
            "standard": "Ordinary bug fix or small feature with clear scope and tests.",
            "deep": "Architecture changes, security-relevant logic, data model or API contract changes, concurrency, or risky refactors.",
        }),
        "touches_security": jev.noul(
            "Does the change touch authentication, authorization, secrets, crypto, input validation or trust boundaries?",
            "Yes, security-relevant logic is modified.", "No."),
        "changes_contract": jev.noul(
            "Does the change alter a database schema, migration, public API or data format other code depends on?",
            "Yes, a contract or schema changes.", "No."),
        "change_type": jev.choice("What kind of change is this?", {
            "docs_chore": "Docs, comments, formatting, dependency bumps, config.",
            "bugfix": "Fixes incorrect behavior.",
            "feature": "Adds new behavior.",
            "refactor": "Restructures code without changing behavior.",
        }),
    }
    return jev.decide(state, questions, timeout=15.0)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default=None)
    parser.add_argument("--pr", default=None, help="PR number: fetch title/body via gh")
    args = parser.parse_args()

    base = args.base or default_base()
    change = gather(base)
    title = body = ""
    if args.pr:
        info = sh("gh", "pr", "view", str(args.pr), "--json", "title,body")
        try:
            meta = json.loads(info)
            title, body = meta.get("title", ""), meta.get("body", "")
        except Exception:  # noqa: BLE001
            pass
    if not title:
        title = sh("git", "log", "-1", "--pretty=%s").strip()

    depth, reasons, floor = heuristic(change)
    result = {"base": base, "files": len(change["files"]), "lines": change["added"] + change["deleted"]}
    source = "rules"

    if change["files"] and not floor:
        try:
            verdict = ask_jev(change, title, body)
            answers = verdict["answers"]
            choice = answers["review_depth"]
            jev_depth = choice.get("choice", "standard")
            confidence = float(choice.get("confidence", 1.0) or 0.0)
            risky = []
            if float(answers["touches_security"].get("noul", 0)) >= 0.6:
                risky.append("touches security")
            if float(answers["changes_contract"].get("noul", 0)) >= 0.6:
                risky.append("changes a schema/API contract")
            if jev_depth not in LEVELS:
                jev_depth = "standard"
            if risky:
                jev_depth = "deep"
                reasons = risky
            elif confidence < 0.6 and jev_depth != "deep":
                jev_depth = LEVELS[LEVELS.index(jev_depth) + 1]
                reasons = [f"low confidence ({confidence:.2f}), raised one level"]
            else:
                reasons = [f"jev: {jev_depth} (confidence {confidence:.2f})"]
            depth, source = jev_depth, "jev"
            result["change_type"] = answers["change_type"].get("choice")
            result["cost_usd"] = (verdict.get("usage") or {}).get("cost")
        except Exception as error:  # noqa: BLE001
            reasons = reasons + [f"jev unavailable ({error}); rules only"]

    result.update({"depth": depth, "source": source, "reasons": reasons})
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
