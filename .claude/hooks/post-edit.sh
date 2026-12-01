#!/bin/sh
# PostToolUse hook for Edit|Write: instant syntax check of the file Claude just changed.
# Exit 2 shows the error to Claude right away (the edit itself already happened).
file=$(python3 -c 'import sys, json; print(json.load(sys.stdin).get("tool_input", {}).get("file_path", ""))' 2>/dev/null)
[ -n "$file" ] && [ -f "$file" ] || exit 0

ROOT="${CLAUDE_PROJECT_DIR:-$(cd "$(dirname "$0")/../.." && pwd)}"
if [ -x "$ROOT/backend/.venv/bin/python" ]; then
  PY="$ROOT/backend/.venv/bin/python"
else
  PY=python3
fi

# create_all() runs before alembic on deploy, so unguarded creates fail with DuplicateTable/DuplicateColumn,
# and SQLite (local dev and tests) cannot ALTER COLUMN ... TYPE.
check_migration() {
  if grep -qE 'op\.(create_table|add_column)' "$file" && ! grep -qE 'get_table_names|get_columns' "$file"; then
    echo "Migration $file calls op.create_table/op.add_column without an inspector.get_table_names()/get_columns() existence check. start.sh runs create_all() first, so this fails on deploy." >&2
    return 1
  fi
  if grep -q 'alter_column' "$file" && grep -q 'type_=' "$file" && ! grep -q 'dialect.name' "$file"; then
    echo "Migration $file changes a column type without a conn.dialect.name != \"sqlite\" guard (see 0025)." >&2
    return 1
  fi
  return 0
}

case "$file" in
  *.py)
    if ! out=$("$PY" -m py_compile "$file" 2>&1); then
      echo "Syntax error in $file:" >&2; echo "$out" >&2; exit 2
    fi
    case "$file" in
      */backend/alembic/versions/*.py) check_migration || exit 2 ;;
    esac ;;
  *.sh)
    if ! out=$(sh -n "$file" 2>&1); then
      echo "Shell syntax error in $file:" >&2; echo "$out" >&2; exit 2
    fi ;;
  *.json)
    if ! out=$(python3 -m json.tool "$file" 2>&1 >/dev/null); then
      echo "Invalid JSON in $file:" >&2; echo "$out" >&2; exit 2
    fi ;;
esac
exit 0
