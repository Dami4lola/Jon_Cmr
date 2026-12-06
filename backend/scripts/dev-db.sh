#!/bin/bash
# Bootstrap or update a local development database, the same way start.sh does in production.
set -e
cd "$(dirname "$0")/.."

# Prefer the project venv, then whatever python is on PATH.
if [ -x .venv/bin/python ]; then
  PY=.venv/bin/python
elif command -v python >/dev/null 2>&1; then
  PY=python
else
  PY=python3
fi

"$PY" -m alembic upgrade head
echo "Local database is at the latest migration."
