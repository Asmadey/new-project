#!/bin/bash
# Machine-level guard for coding agents: refuses commands that can wreck the computer,
# an account or a secret store, in every project. Policy and rules: deny_dangerous.py.
#   Claude Code / Codex: PreToolUse hook, payload on stdin, block = exit 2 (reason on stderr)
#   Cursor:              deny-dangerous.sh cursor, block = {"permission":"deny"} on stdout
# Installed to ~/.agents/hooks by `new-project --setup`. Test: ./test-guard.sh
DIR="$(cd "$(dirname "$0")" && pwd)"
for PY in python3 /usr/bin/python3; do
  if command -v "$PY" >/dev/null 2>&1; then exec "$PY" "$DIR/deny_dangerous.py" "$@"; fi
done
echo "deny-dangerous: python3 not found, the guard did NOT run" >&2
if [ "${1:-}" = "cursor" ]; then echo '{"permission":"allow"}'; exit 0; fi
exit 1
