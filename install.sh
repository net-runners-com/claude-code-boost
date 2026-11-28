#!/usr/bin/env bash
# ~/.claude/{modes,policies,profiles} をこのリポジトリへ symlink し、bin/ のコマンドを ~/.local/bin に張る。
# 既存の実ディレクトリは触らない（symlink でなければ中断）。冪等。zshrc は編集しない。
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"
for n in modes policies profiles; do
  if [ -e "$HOME/.claude/$n" ] && [ ! -L "$HOME/.claude/$n" ]; then
    echo "install: ~/.claude/$n が実ディレクトリ。退避してから再実行" >&2; exit 1
  fi
  ln -sfn "$SRC/$n" "$HOME/.claude/$n"; echo "linked: ~/.claude/$n -> $SRC/$n"
done
mkdir -p "$HOME/.local/bin"
for c in claude-mode claude-up agent env-sync mcp-link plugins-link skills-link mod-sync; do
  ln -sfn "$SRC/bin/$c" "$HOME/.local/bin/$c"; echo "linked: ~/.local/bin/$c"
done
echo "done。プラグインは: mod-sync --add $SRC/plugins/<name>（~/.claude/local-plugins に置いて登録）"
