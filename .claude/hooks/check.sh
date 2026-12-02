#!/bin/sh
# Fast project checks. Used by the Claude Code Stop hook, and safe to run by hand: sh .claude/hooks/check.sh
# Prints problems to stdout and exits 1 if anything failed.
set -u
ROOT="${CLAUDE_PROJECT_DIR:-$(cd "$(dirname "$0")/../.." && pwd)}"
cd "$ROOT" || exit 1
fail=0

if [ -x backend/.venv/bin/python ]; then
  PY="$ROOT/backend/.venv/bin/python"
else
  PY=python3
fi

# 1. Every backend Python file compiles
if ! out=$("$PY" -m compileall -q backend/app backend/tests backend/alembic 2>&1); then
  echo "Python syntax errors:"; echo "$out"; fail=1
fi

# 2. Backend tests (SQLite, configured by backend/tests/conftest.py)
if "$PY" -c "import pytest" 2>/dev/null; then
  if ! out=$(cd backend && "$PY" -m pytest -q -x -p no:warnings 2>&1); then
    echo "pytest failed:"; echo "$out" | tail -40; fail=1
  fi
else
  echo "note: pytest not installed, backend tests skipped"
fi

# 3 and 4. Frontend type check and tests. Hooks run in a non-interactive shell, where nvm's node is not on PATH.
if ! command -v node >/dev/null 2>&1; then
  for node_bin in "$HOME"/.nvm/versions/node/*/bin; do
    [ -x "$node_bin/node" ] && PATH="$node_bin:$PATH"
  done
fi
if [ ! -d frontend/node_modules ]; then
  echo "note: frontend/node_modules missing, tsc and vitest skipped"
elif ! command -v node >/dev/null 2>&1; then
  echo "note: node not found, tsc and vitest skipped"
else
  if ! out=$(cd frontend && node_modules/.bin/tsc --noEmit 2>&1); then
    echo "TypeScript errors:"; echo "$out" | tail -40; fail=1
  fi
  if ! out=$(cd frontend && node_modules/.bin/vitest run 2>&1); then
    echo "vitest failed:"; echo "$out" | tail -40; fail=1
  fi
fi

exit $fail
