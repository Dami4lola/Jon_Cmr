#!/bin/sh
# Stop hook: Claude can't finish a turn while project checks fail.
# Exit 2 sends Claude back to fix them. After 3 failed attempts in one session it lets
# Claude stop, so a broken environment (e.g. database down) can't trap it in a loop.
input=$(cat)
sid=$(printf '%s' "$input" | python3 -c 'import sys, json; print(json.load(sys.stdin).get("session_id", "none"))' 2>/dev/null || echo none)
counter="${TMPDIR:-/tmp}/obatek-stop-$sid"

if result=$(sh "${CLAUDE_PROJECT_DIR:-.}/.claude/hooks/check.sh" 2>&1); then
  rm -f "$counter"
  exit 0
fi

n=$(( $(cat "$counter" 2>/dev/null || echo 0) + 1 ))
if [ "$n" -ge 3 ]; then
  rm -f "$counter"
  exit 0   # give up blocking; the failures are still visible in the transcript
fi
echo "$n" > "$counter"

{
  echo "Project checks failed (attempt $n of 3). Fix these before finishing:"
  echo "$result"
} >&2
exit 2
