#!/usr/bin/env bash
# compose.sh — mode / policy / profile 共通の設定合成ロジック。`.` で source して使う。
# 依存: jq。bash 3.2 互換（mapfile/連想配列を使わない）。

# compose_settings <out> <settings.json>...
#   存在する settings.json だけを深いマージ（後勝ち。permissions.{allow,ask,deny} と
#   hooks.<event> は結合、空になった permissions/hooks は削除）。1つも無ければ {} 。
compose_settings() {
  local out="$1"; shift
  local -a files=(); local f
  for f in "$@"; do [ -f "$f" ] && files+=("$f"); done
  if [ ${#files[@]} -eq 0 ]; then printf '{}\n' > "$out"; return 0; fi
  jq -s '
    def merge($a; $b):
      ($a * $b)
      | .permissions = (($a.permissions // {}) * ($b.permissions // {}))
      | .permissions.allow = ((($a.permissions.allow // []) + ($b.permissions.allow // [])) | unique)
      | .permissions.ask   = ((($a.permissions.ask   // []) + ($b.permissions.ask   // [])) | unique)
      | .permissions.deny  = ((($a.permissions.deny  // []) + ($b.permissions.deny  // [])) | unique)
      | .hooks = (($a.hooks // {}) as $ah | ($b.hooks // {}) as $bh
                 | ($ah + $bh) | with_entries(.value = (($ah[.key] // []) + ($bh[.key] // []))))
      | .permissions |= with_entries(select(.value != [] and .value != null))
      | if .permissions == {} then del(.permissions) else . end
      | if .hooks == {} then del(.hooks) else . end;
    reduce .[1:][] as $s (.[0]; merge(.; $s))
  ' "${files[@]}" > "$out"
}

# compose_prompt <out> <system-prompt.md>...
#   存在するものを連結。連結したファイル数を stdout に返す（0 なら prompt 無し）。
compose_prompt() {
  local out="$1"; shift; : > "$out"; local n=0 f
  for f in "$@"; do [ -f "$f" ] && { cat "$f" >> "$out"; printf '\n' >> "$out"; n=$((n+1)); }; done
  printf '%s' "$n"
}

# compose_env <env-file>...  存在するものを順に source（後勝ち）。※ caller のシェルに反映させるため source 前提。
compose_env() { local f; for f in "$@"; do [ -f "$f" ] && . "$f"; done; return 0; }

# compose_setting_sources <setting-sources-file>...  最後に見つかった非空の中身を空白除去して stdout。
compose_setting_sources() { local f out=""; for f in "$@"; do [ -f "$f" ] && out="$(tr -d '[:space:]' < "$f")"; done; printf '%s' "$out"; }

# compose_check_forbidden <label> <forbidden-file> -- <arg>...
#   forbidden-file（1行1正規表現・全体一致）に一致する arg があれば stderr に出して return 1。
compose_check_forbidden() {
  local label="$1" ff="$2"; shift 2; [ "${1:-}" = "--" ] && shift
  [ -f "$ff" ] || return 0
  local a
  for a in "$@"; do
    if printf '%s\n' "$a" | grep -Eqx -f "$ff"; then
      echo "$label: 引数 '$a' は使えない" >&2; return 1
    fi
  done
  return 0
}
