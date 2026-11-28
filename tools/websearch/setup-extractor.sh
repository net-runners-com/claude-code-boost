#!/usr/bin/env bash
# リーダー抽出器(Readability + linkedom + Turndown, browser 不要)を XDG に配置する。
# 別マシンでも `websearch`/`webfetch` の markdown 抽出が効くようにするための一回だけの手順。
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" >/dev/null 2>&1 && pwd)"
dest="${XDG_CONFIG_HOME:-$HOME/.config}/websearch/extract"
command -v node >/dev/null || { echo "node が要る" >&2; exit 1; }
command -v npm  >/dev/null || { echo "npm が要る" >&2; exit 1; }
mkdir -p "$dest"
cp "$here/js/package.json" "$here/js/extract.mjs" "$dest/"
( cd "$dest" && npm install --no-audit --no-fund --silent )
# config 雛形(無ければ)
cfg="${XDG_CONFIG_HOME:-$HOME/.config}/websearch/config.json"
[ -f "$cfg" ] || cp "$here/config.example.json" "$cfg"
echo "reader extractor -> $dest"
echo "config           -> $cfg"
