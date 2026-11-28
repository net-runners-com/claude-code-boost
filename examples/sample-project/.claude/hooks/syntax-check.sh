#!/usr/bin/env bash
# PostToolUse(Edit|Write): 編集した .js を node --check する。失敗は stderr に出して exit 2（Claude に返す）。
f="$(jq -r '.tool_input.file_path // empty')"
case "$f" in
  *.js) out="$(node --check "$f" 2>&1)" || { printf '構文エラー: %s\n%s\n' "$f" "$out" >&2; exit 2; };;
esac
exit 0
