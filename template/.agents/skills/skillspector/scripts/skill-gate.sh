#!/usr/bin/env bash
# Skill pre-install gate: NVIDIA SkillSpector static scan + a verdict that code enforces.
#
#   skill-gate.sh audit   <git-url|path> [--subdir DIR] [--baseline FILE]
#   skill-gate.sh install <git-url|path> <name> [--subdir DIR] [--baseline FILE] [--approved "who and why"] [--project DIR]
#
# A URL is cloned into a sandbox under /tmp, never into the working tree. `install` copies
# from the audited sandbox into <project>/.agents/skills/<name> and records the audit in
# <project>/.agents/skill-audits/ledger.jsonl.
#
# Verdict (printed as `SKILL_AUDIT verdict=...`) and exit code:
#   APPROVE  0   no CRITICAL/HIGH/MEDIUM findings; install proceeds
#   CAUTION 10   network, shell or other MEDIUM findings; install only with --approved "<note>"
#   REJECT  20   any CRITICAL/HIGH finding or DO_NOT_INSTALL; install is blocked
#   error    3   the gate could not run (no scanner, clone or scan failed): nothing is installed
# A baseline (reviewed false positives, see SKILL.md) can lift REJECT to CAUTION, never to APPROVE.
set -euo pipefail

SANDBOX_ROOT="${SKILL_GATE_TMP:-/tmp}"
PINNED_VERSION="2.12.0"  # the version the base and the wizard catalog were audited with; a new one is its own PR
PINNED_INSTALL="uv tool install \"git+https://github.com/NVIDIA/skillspector.git@v$PINNED_VERSION\""

fail() { echo "SKILL_GATE_ERROR: $*" >&2; exit 3; }
usage() { sed -n '2,6p' "$0" | sed 's/^# \{0,1\}//'; exit 3; }

MODE="${1:-}"; shift || true
case "$MODE" in audit|install) ;; *) usage ;; esac
SOURCE="${1:-}"; [ -n "$SOURCE" ] || usage; shift
NAME=""
if [ "$MODE" = "install" ]; then NAME="${1:-}"; [ -n "$NAME" ] || usage; shift; fi
SUBDIR=""; BASELINE=""; APPROVED=""; PROJECT=""; SANDBOX=""
while [ $# -gt 0 ]; do
  case "$1" in
    --subdir)   SUBDIR="${2:?}"; shift 2 ;;
    --baseline) BASELINE="${2:?}"; shift 2 ;;
    --approved) APPROVED="${2:?}"; shift 2 ;;
    --project)  PROJECT="${2:?}"; shift 2 ;;
    *) fail "unknown argument: $1" ;;
  esac
done

if [ -z "$PROJECT" ]; then
  PROJECT="${CLAUDE_PROJECT_DIR:-$(git rev-parse --show-toplevel 2>/dev/null || pwd)}"
fi
PROJECT="$(cd -P "$PROJECT" && pwd)"
WORKTREE="$(git -C "$PROJECT" rev-parse --show-toplevel 2>/dev/null || echo "$PROJECT")"
WORKTREE="$(cd -P "$WORKTREE" && pwd)"

command -v skillspector >/dev/null 2>&1 \
  || fail "SKILLSPECTOR_MISSING: the scanner is not installed, so nothing can be approved. Install: $PINNED_INSTALL"
HAVE_VERSION="$(skillspector --version 2>/dev/null | grep -oE '[0-9]+\.[0-9]+\.[0-9]+' | head -n 1 || true)"
[ "$HAVE_VERSION" = "$PINNED_VERSION" ] \
  || echo "SKILLSPECTOR_VERSION have=${HAVE_VERSION:-unknown} pinned=$PINNED_VERSION: verdicts may differ from the audited ones. Pinned: $PINNED_INSTALL" >&2
if [ -n "$BASELINE" ] && [ ! -f "$BASELINE" ]; then fail "baseline not found: $BASELINE"; fi

# 1. Isolation: remote sources land in /tmp only.
COMMIT=""
case "$SOURCE" in
  http://*|https://*|git@*|ssh://*|file://*)
    SANDBOX="$(mktemp -d "$SANDBOX_ROOT/skill-audit-XXXXXX")"
    if [ -n "$SUBDIR" ]; then  # one skill out of a big repo: fetch only that folder
      git clone -q --depth 1 --filter=blob:none --sparse "$SOURCE" "$SANDBOX" 2>/dev/null \
        && git -C "$SANDBOX" sparse-checkout set "$SUBDIR" >/dev/null 2>&1 || fail "clone failed: $SOURCE"
    else
      git clone -q --depth 1 "$SOURCE" "$SANDBOX" 2>/dev/null || fail "clone failed: $SOURCE"
    fi
    COMMIT="$(git -C "$SANDBOX" rev-parse HEAD)"
    TARGET="$SANDBOX"
    ;;
  *)
    [ -e "$SOURCE" ] || fail "no such path: $SOURCE"
    TARGET="$(cd -P "$SOURCE" && pwd)"
    COMMIT="$(git -C "$TARGET" rev-parse HEAD 2>/dev/null || true)"
    ;;
esac
if [ -n "$SUBDIR" ]; then
  [ -d "$TARGET/$SUBDIR" ] || fail "no such subdir in source: $SUBDIR"
  TARGET="$(cd -P "$TARGET/$SUBDIR" && pwd)"
fi
if [ "$MODE" = "install" ]; then
  case "$TARGET/" in "$WORKTREE/"*) fail "SOURCE_IN_WORKTREE: $TARGET is inside the working tree. Download to $SANDBOX_ROOT, audit there, install from there" ;; esac
  echo "$NAME" | grep -Eq '^[a-z0-9][a-z0-9-]*$' || fail "skill name must be kebab-case: $NAME"
  DEST="$PROJECT/.agents/skills/$NAME"
  [ ! -e "$DEST" ] || fail "already installed: $DEST (remove it first if you mean to replace it)"
fi

# 2. Static scan. Scripts from the target are never executed.
REPORT="$(mktemp "$SANDBOX_ROOT/skill-report-XXXXXX")"
set +e
if [ -n "$BASELINE" ]; then
  skillspector scan "$TARGET" --no-llm --format json --output "$REPORT" --baseline "$BASELINE" >/dev/null 2>&1
else
  skillspector scan "$TARGET" --no-llm --format json --output "$REPORT" >/dev/null 2>&1
fi
SCAN_EXIT=$?
set -e
if [ "$SCAN_EXIT" -ge 2 ] || [ ! -s "$REPORT" ]; then fail "SCAN_FAILED: skillspector exited $SCAN_EXIT for $TARGET"; fi

# 3. Verdict.
set +e
python3 - "$REPORT" "${BASELINE:+baseline}" <<'PY'
import json, sys
report = json.load(open(sys.argv[1]))
used_baseline = len(sys.argv) > 2 and sys.argv[2] == "baseline"
risk = report.get("risk_assessment", {})
issues = report.get("issues", [])
count = {s: sum(1 for i in issues if i.get("severity") == s) for s in ("CRITICAL", "HIGH", "MEDIUM", "LOW")}
recommendation = risk.get("recommendation", "")
if not report.get("execution_successful", True):
    print("SKILL_AUDIT verdict=ERROR reason=scan_incomplete"); sys.exit(3)
if count["CRITICAL"] or count["HIGH"] or recommendation == "DO_NOT_INSTALL":
    verdict, code = "REJECT", 20
elif count["MEDIUM"] or recommendation != "SAFE" or used_baseline:
    verdict, code = "CAUTION", 10
else:
    verdict, code = "APPROVE", 0
print(f"SKILL_AUDIT verdict={verdict} score={risk.get('score')} critical={count['CRITICAL']} high={count['HIGH']} "
      f"medium={count['MEDIUM']} low={count['LOW']} suppressed={report.get('suppressed_count', 0)} report={sys.argv[1]}")
shown = 0
for issue in sorted(issues, key=lambda i: ("CRITICAL", "HIGH", "MEDIUM", "LOW").index(i.get("severity", "LOW"))):
    if issue.get("severity") == "LOW" or shown >= 25:
        continue
    where = issue.get("location") or {}
    print(f"  [{issue.get('severity')}] {issue.get('category')}: {issue.get('pattern') or ''} "
          f"@ {where.get('file_path') or where.get('file')}:{where.get('line') or where.get('start_line') or ''} "
          f":: {' '.join(str(issue.get('finding') or '').split())[:90]}")
    shown += 1
sys.exit(code)
PY
CODE=$?
set -e
echo "SOURCE=$SOURCE${SUBDIR:+ subdir=$SUBDIR}${COMMIT:+ commit=$COMMIT}"
echo "AUDITED_PATH=$TARGET"
if [ -n "${SANDBOX:-}" ] && [ "$MODE" = "audit" ]; then echo "SANDBOX=$SANDBOX (read the source there; delete it when the review is done)"; fi
VERDICT="APPROVE"; [ "$CODE" = "10" ] && VERDICT="CAUTION"; [ "$CODE" = "20" ] && VERDICT="REJECT"
[ "$CODE" = "0" ] || [ "$CODE" = "10" ] || [ "$CODE" = "20" ] || exit 3
if [ "$MODE" = "audit" ]; then exit "$CODE"; fi

# 4. Install, only what was just audited.
if [ "$VERDICT" = "REJECT" ]; then
  echo "INSTALL_BLOCKED: verdict REJECT. Read every CRITICAL/HIGH finding in the source; do not install." >&2; exit 20
fi
if [ "$VERDICT" = "CAUTION" ] && [ -z "$APPROVED" ]; then
  echo "APPROVAL_REQUIRED: verdict CAUTION. Show the findings to the human; install only after their explicit yes, then re-run with --approved \"<who, when, why>\"." >&2; exit 10
fi
mkdir -p "$DEST" "$PROJECT/.agents/skill-audits"
(cd "$TARGET" && tar --exclude='.git' --exclude='.DS_Store' --exclude='__pycache__' -cf - .) | (cd "$DEST" && tar -xf -)
if [ -n "$BASELINE" ]; then cp "$BASELINE" "$PROJECT/.agents/skill-audits/$NAME.baseline.yaml"; fi
python3 - "$REPORT" "$PROJECT/.agents/skill-audits/ledger.jsonl" "$NAME" "$SOURCE" "$SUBDIR" "$COMMIT" "$VERDICT" "$APPROVED" "${BASELINE:+yes}" "$DEST" <<'PY'
import datetime, hashlib, json, pathlib, subprocess, sys
report_path, ledger, name, source, subdir, commit, verdict, approved, baseline, dest = sys.argv[1:11]
report = json.load(open(report_path))
issues = report.get("issues", [])
digest = hashlib.sha256()
root = pathlib.Path(dest)
# Root LICENSE*/NOTICE*/COPYING* are attribution, not instructions: outside the digest (tests/test_gates.py does the same).
notice = lambda p: p.parent == root and p.name.upper().startswith(("LICENSE", "NOTICE", "COPYING"))
for path in sorted(p for p in root.rglob("*") if p.is_file() and p.name != ".DS_Store" and "__pycache__" not in p.parts and not notice(p)):
    digest.update(path.relative_to(dest).as_posix().encode()); digest.update(path.read_bytes())
version = subprocess.run(["skillspector", "--version"], capture_output=True, text=True).stdout.strip()
entry = {
    "name": name, "source": source, "subdir": subdir or None, "commit": commit or None,
    "verdict": verdict, "score": report.get("risk_assessment", {}).get("score"),
    "findings": {s: sum(1 for i in issues if i.get("severity") == s) for s in ("CRITICAL", "HIGH", "MEDIUM", "LOW")},
    "suppressed": report.get("suppressed_count", 0), "baseline": bool(baseline),
    "approved": approved or None, "scanner": version, "sha256": digest.hexdigest(),
    "date": datetime.date.today().isoformat(),
}
with open(ledger, "a") as handle:
    handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
PY
if [ -n "${SANDBOX:-}" ]; then rm -rf "$SANDBOX"; fi   # the clone has served its purpose
echo "SKILL_INSTALLED name=$NAME verdict=$VERDICT dest=$DEST"
