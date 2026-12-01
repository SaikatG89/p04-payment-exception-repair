#!/usr/bin/env bash
# Launch a Claude Code hook script with a working Python, or block.
#
# Claude Code treats any hook exit code other than 2 as "allow" (fail open). A bare `python` can
# be missing or be the Windows Store stub, so the hook would silently stop protecting anything.
# This launcher prefers the repo's .venv, then py / python3 / python that really run Python 3.10+,
# and exits 2 (block) with an explanation when none works.
#
# Usage (from .claude/settings.json):  bash "$CLAUDE_PROJECT_DIR/.claude/hooks/run_hook.sh" secret_guard.py
HOOK="$1"
DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$DIR/../.." && pwd)"

for PY in "$ROOT/.venv/Scripts/python.exe" "$ROOT/.venv/bin/python"; do
  if [ -x "$PY" ]; then exec "$PY" "$DIR/$HOOK"; fi
done

# HOOK_PYTHON_CANDIDATES exists only so the fail-closed path can be tested; it can only remove
# candidates, never weaken the check.
for PY in ${HOOK_PYTHON_CANDIDATES-py python3 python}; do
  ARGS=""
  if [ "$PY" = "py" ]; then ARGS="-3"; fi
  if command -v "$PY" >/dev/null 2>&1 &&
     "$PY" $ARGS -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" </dev/null >/dev/null 2>&1; then
    exec "$PY" $ARGS "$DIR/$HOOK"
  fi
done

echo "Blocked: no working Python found to run the $HOOK guardrail hook. Create the repo venv (python -m venv .venv) - see ONBOARDING.md." >&2
exit 2
