#!/bin/bash
# PreToolUse(Read): 画像/PDF を imageguard.py で検査。venv が無ければ deny (fail-closed)
V="${SECURE_VENV:-$HOME/.cache/claude-secure-venv}"
if [ ! -x "$V/bin/python" ]; then
  cat <<'JSON'
{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny","permissionDecisionReason":"[SECURE POLICY/image] 画像検査環境 (~/.cache/claude-secure-venv) が無いため画像/PDF は読めません。claude --secure を一度起動すると自動作成されます。"}}
JSON
  exit 0
fi
exec "$V/bin/python" "$(dirname "$0")/imageguard.py"
