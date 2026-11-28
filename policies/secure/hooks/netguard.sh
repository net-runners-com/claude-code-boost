#!/bin/bash
# PreToolUse(Bash): 外向き通信と、secret-guard.mjs が拾わない経路を止める（secure policy）
# 秘密情報ファイル・環境変数・PII は secret-guard.mjs 側で処理する
INPUT="$(cat)"
CMD="$(printf '%s' "$INPUT" | jq -r '.tool_input.command // ""')"
deny() { jq -n --arg r "[SECURE POLICY] $1" '{hookSpecificOutput:{hookEventName:"PreToolUse",permissionDecision:"deny",permissionDecisionReason:$r}}'; exit 0; }
g() { printf '%s' "$CMD" | grep -Eq "$1"; }
LOCAL='^(localhost|127\.[0-9.]+|0\.0\.0\.0|\[?::1\]?|10\.[0-9.]+|192\.168\.[0-9.]+|172\.(1[6-9]|2[0-9]|3[01])\.[0-9.]+|[a-zA-Z0-9.-]+\.(local|internal|localdomain|test))(:[0-9]+)?$'

# --- 無条件に禁止する送信経路 ---
g '(^|[[:space:];&|(])(ssh|scp|sftp|rsync|ftp|lftp|nc|ncat|netcat|telnet|socat|rclone|croc|ngrok|cloudflared|localtunnel|magic-wormhole|wormhole|transfer\.sh|mail|sendmail|mutt|msmtp)([[:space:]]|$)' && deny "外部へのファイル転送/リモートシェル/トンネルは禁止 (ssh, scp, rsync, nc, rclone, ngrok 等)"
g '\b(aws[[:space:]]+s3[[:space:]]+(cp|sync|mv)|gsutil[[:space:]]+(cp|rsync|mv)|az[[:space:]]+storage[[:space:]]+blob[[:space:]]+upload|gh[[:space:]]+gist|gh[[:space:]]+release[[:space:]]+upload|wrangler[[:space:]]+r2[[:space:]]+object[[:space:]]+put|firebase[[:space:]]+storage)\b' && deny "クラウドストレージ/gist へのアップロードは禁止"
g '(^|[[:space:];&|])open[[:space:]]+(-a[[:space:]]+[^[:space:]]+[[:space:]]+)?https?://' && deny "ブラウザで外部 URL を開くのは禁止"
g '(python[3]?[[:space:]]+-c|node[[:space:]]+(-e|--eval)|ruby[[:space:]]+-e|perl[[:space:]]+-e|php[[:space:]]+-r)[[:space:]].*(requests\.|urllib|httpx|aiohttp|fetch\(|http\.request|https\.request|axios|net\.connect|socket\.)' && deny "インラインスクリプトからのネットワーク通信は禁止"

# --- curl/wget 系は接続先が localhost/プライベート IP のみなら許可 ---
if g '(^|[[:space:];&|(])(curl|wget|http|https|xh|httpie|aria2c)([[:space:]]|$)'; then
  HOSTS="$(printf '%s' "$CMD" | grep -Eo '(https?|ftp|wss?)://[^/[:space:]"'"'"'"]+' | sed -E 's#^[a-z]+://##; s#^[^@]*@##')"
  BARE="$(printf '%s' "$CMD" | grep -Eo '(^|[[:space:]])(curl|wget|http|https|xh|httpie|aria2c)[[:space:]][^;|&]*' | grep -Eo '(^|[[:space:]])(localhost|[0-9]{1,3}(\.[0-9]{1,3}){3}|[a-zA-Z0-9-]+(\.[a-zA-Z0-9-]+)+)(:[0-9]+)?(/|[[:space:]]|$)' | sed -E 's#^[[:space:]]*##; s#/$##' | sed -E 's/[[:space:]]$//')"
  ALL="$(printf '%s\n%s\n' "$HOSTS" "$BARE" | grep -v '^$' | sort -u)"
  [ -z "$ALL" ] && deny "curl/wget の接続先が特定できない（変数や設定ファイル経由）。secure policy では外向き通信は禁止"
  while IFS= read -r h; do
    printf '%s' "$h" | grep -Eq "$LOCAL" || deny "外部ホスト '$h' への通信は禁止（localhost / プライベート IP のみ可）"
  done <<< "$ALL"
fi

# --- secret-guard.mjs が対象外のもの ---
g '(^|[[:space:];&|(])(base64|xxd|od|hexdump|strings|uuencode|openssl[[:space:]]+base64)[[:space:]][^|;&]*[.](png|jpe?g|gif|webp|bmp|tiff?|heic|heif|avif|pdf)([[:space:]]|$|["'\''])' && deny "画像/PDF のバイナリ読み出しは禁止（Read ツールで検査付きで読む）"
g '\bsecurity[[:space:]]+(find|dump)-[a-z-]*(password|keychain)|\bgpg[[:space:]]+(--export-secret|--decrypt|-d)\b|\bop[[:space:]]+(read|item[[:space:]]+get)|\bvault[[:space:]]+(kv[[:space:]]+get|read)|\bpass[[:space:]]+(show|ls)\b|\bdoppler[[:space:]]+secrets|\bgcloud[[:space:]]+secrets[[:space:]]+versions[[:space:]]+access|\baws[[:space:]]+(secretsmanager|ssm[[:space:]]+get-parameter)' && deny "シークレットマネージャ/キーチェーンからの値取得は禁止"
g '(^|[[:space:];&|(])(sqlite3|pg_dump|mysqldump|mongodump|pg_restore|redis-cli[[:space:]]+--rdb)([[:space:]]|$)' && deny "DB ダンプ/直接読み出しは禁止（実データがコンテキストに入る）"
g '\bgit[[:space:]]+(log|show|diff)\b.*(-p\b|--patch|-S)' && g '(\.env|secret|credential|password|token)' && deny "秘密情報を含みうる git 履歴の検索は禁止"
exit 0
