#!/bin/bash
# PreToolUse: 破壊的・本番影響のある操作を止める。
# 出力は hookSpecificOutput.permissionDecision（deny は理由がモデルに渡る）
. "$(dirname "$0")/lib.sh"

TOOL="$(printf '%s' "$INPUT" | jq -r '.tool_name')"
deny() { local r="$1"; case "$r" in "[PROD MODE]"*) ;; *) r="[PROD MODE] $r";; esac; jq -n --arg r "$r" '{hookSpecificOutput:{hookEventName:"PreToolUse",permissionDecision:"deny",permissionDecisionReason:$r}}'; exit 0; }
ask()  { jq -n --arg r "[PROD MODE] $1" '{hookSpecificOutput:{hookEventName:"PreToolUse",permissionDecision:"ask",permissionDecisionReason:$r}}'; exit 0; }

case "$TOOL" in
Bash)
  CMD="$(printf '%s' "$INPUT" | jq -r '.tool_input.command // ""')"
  g() { printf '%s' "$CMD" | grep -Eq "$1"; }

  # --- 絶対禁止 ---
  g '(^|[[:space:];&|])sudo[[:space:]]'                                   && deny "sudo は禁止。必要ならユーザーが手動で実行する"
  g '(curl|wget)[^|]*\|[[:space:]]*(sudo[[:space:]]+)?(ba|z)?sh\b'          && deny "リモートスクリプトのパイプ実行は禁止"
  if g '(^|[[:space:];&|])rm[[:space:]]+(-[a-zA-Z]*[rR]|--recursive)'; then
    BAD=""
    for w in $(printf '%s' "$CMD" | grep -Eo '(^|[;&|][[:space:]]*)rm[[:space:]]+[^;|&]*' | sed -E 's/^[;&|]*[[:space:]]*rm[[:space:]]+//'); do
      case "$w" in -*) continue;; esac
      w="${w#\"}"; w="${w%\"}"; w="${w#\'}"; w="${w%\'}"; w="${w#./}"
      case "$w" in
        node_modules|node_modules/*|dist|dist/*|build|build/*|out|out/*|coverage|coverage/*|.next|.next/*|.cache|.cache/*|.turbo|.turbo/*|target|target/*|tmp|tmp/*|.tmp|.tmp/*|__pycache__|.pytest_cache|.venv|venv|/tmp/*|/private/tmp/*|"$TMPDIR"*|*/scratchpad/*) ;;
        *) BAD="$BAD $w";;
      esac
    done
    [ -n "$BAD" ] && deny "rm -r は生成物ディレクトリ(node_modules/dist/build/coverage/tmp 等)以外に対して禁止。対象:$BAD"
  fi
  g '(^|[[:space:];&|])(rm|rmdir|mv)[[:space:]].*[[:space:]](/|~|\$HOME|\.\.)([[:space:]]|$|/\*)' && deny "ルート/ホーム/親ディレクトリに対する削除・移動は禁止"
  g 'chmod[[:space:]]+(-R[[:space:]]+)?[0-7]*777|chown[[:space:]]+-R'      && deny "chmod 777 / chown -R は禁止"
  g '\bgit[[:space:]]+push\b.*(--force\b|[[:space:]]-f\b|--force-with-lease|--delete|[[:space:]]:[a-zA-Z])' && deny "force push / リモートブランチ削除は禁止"
  g '\bgit[[:space:]]+(reset[[:space:]]+--hard|clean[[:space:]]+-[a-z]*f|checkout[[:space:]]+--[[:space:]]+\.|restore[[:space:]]+\.|branch[[:space:]]+-D|stash[[:space:]]+(drop|clear)|filter-branch|reflog[[:space:]]+expire)' && deny "作業ツリー/履歴を破壊する git 操作は禁止（reset --hard, clean -f, checkout -- ., branch -D, stash drop 等）"
  g '\bgit[[:space:]]+(rebase|merge)\b.*\b(main|master|production|release)\b' && deny "main/master/production への rebase/merge はユーザーが行う"
  g '(^|[[:space:]])--no-verify\b|(^|[[:space:]])--no-gpg-sign\b'                                     && deny "--no-verify で pre-commit/pre-push フックを迂回するのは禁止"
  g '\b(DROP[[:space:]]+(TABLE|DATABASE|SCHEMA|INDEX)|TRUNCATE[[:space:]]+(TABLE)?|ALTER[[:space:]]+TABLE[^;]*DROP)\b' && deny "DROP/TRUNCATE/ALTER DROP は禁止。マイグレーションファイルを書いてユーザーがレビューする"
  g '\bDELETE[[:space:]]+FROM\b' && ! g '\bDELETE[[:space:]]+FROM\b[^;]*\bWHERE\b' && deny "WHERE 句なしの DELETE は禁止"
  g '\b(prisma[[:space:]]+(migrate[[:space:]]+reset|db[[:space:]]+push)|drizzle-kit[[:space:]]+push|rails[[:space:]]+db:(drop|reset|schema:load)|rake[[:space:]]+db:(drop|reset)|alembic[[:space:]]+downgrade|flask[[:space:]]+db[[:space:]]+downgrade|manage\.py[[:space:]]+(flush|reset_db)|knex[[:space:]]+migrate:rollback)\b' && deny "DB のリセット/ロールバック/スキーマ直接反映は禁止。マイグレーションを作成してユーザーが適用する"
  g '\b(terraform[[:space:]]+(apply|destroy|import|taint|state[[:space:]]+rm)|pulumi[[:space:]]+(up|destroy|refresh)|cdk[[:space:]]+(deploy|destroy)|sam[[:space:]]+deploy|serverless[[:space:]]+(deploy|remove))\b' && deny "IaC の apply/destroy はユーザーが行う（plan/diff までは可）"
  g '\b(kubectl[[:space:]]+(delete|apply|replace|patch|rollout|scale|drain|cordon|exec)|helm[[:space:]]+(install|upgrade|uninstall|rollback|delete))\b' && deny "Kubernetes への変更操作は禁止（get/describe/logs は可）"
  g '\b(aws[[:space:]]+[a-z0-9-]+[[:space:]]+(delete|terminate|remove|put|update|create|modify|stop|reboot)[a-z-]*|gcloud[[:space:]]+[a-z-]+.*[[:space:]](delete|create|update|deploy)\b|az[[:space:]]+[a-z]+[[:space:]]+(delete|create|update))' && deny "クラウド CLI の変更系操作は禁止（list/describe/get は可）"
  g '\b(wrangler[[:space:]]+(deploy|publish|delete|d1[[:space:]]+execute|kv:key[[:space:]]+delete|r2[[:space:]]+object[[:space:]]+delete|secret[[:space:]]+put)|vercel[[:space:]]+(--prod|deploy|env[[:space:]]+(add|rm))|netlify[[:space:]]+deploy|fly[[:space:]]+(deploy|scale|secrets)|heroku[[:space:]]+(config:set|run|ps:|releases:rollback)|railway[[:space:]]+(up|run)|firebase[[:space:]]+deploy|gh[[:space:]]+(release[[:space:]]+create|pr[[:space:]]+merge|repo[[:space:]]+delete)|cap[[:space:]]+(production|prod)[[:space:]]+deploy)\b' && deny "デプロイ/本番リソース変更はユーザーが行う"
  g '\b(npm|pnpm|yarn|bun)[[:space:]]+publish\b|\bcargo[[:space:]]+publish\b|\bgem[[:space:]]+push\b|\btwine[[:space:]]+upload\b|\bpoetry[[:space:]]+publish\b' && deny "パッケージの publish は禁止"
  g '\bdocker[[:space:]]+(rm|rmi|system[[:space:]]+prune|volume[[:space:]]+(rm|prune)|push)\b|\bdocker[[:space:]]+compose[[:space:]]+down[^|]*(-v|--volumes)' && deny "docker のリソース削除/push は禁止"
  g '(^|[[:space:];&|(])(cat|less|more|head|tail|bat|grep|rg|awk|sed|cp|scp|base64|xxd|od|source|\.)[[:space:]][^|;&]*(\.env([[:space:]]|$|\.(local|production|prod|staging|development|dev)\b)|\.pem\b|\.key\b|id_rsa|id_ed25519|credentials\.json|\.npmrc|\.netrc|\.pgpass)' \
    && deny "秘密情報ファイルの読み取りは禁止（内容がトランスクリプトと API に流れる）。必要なキー名だけ grep -o で確認するか、ユーザーに聞く"
  g '\b(printenv|env)([[:space:]]|$)|echo[[:space:]]+"?\$[A-Z_]*(KEY|TOKEN|SECRET|PASSWORD|PASS|DATABASE_URL)' && deny "環境変数のダンプは禁止（秘密情報が流出する）"
  g '(^|[[:space:];&|])(shutdown|reboot|halt|kill[[:space:]]+-9[[:space:]]+-1|killall|pkill[[:space:]]+-9|mkfs|dd[[:space:]]+if=|:\(\)\{)' && deny "システムに影響する操作は禁止"
  g '\b(NODE_ENV|RAILS_ENV|APP_ENV|ENV|ENVIRONMENT|STAGE)=(production|prod)\b' && deny "production 環境を指定した実行は禁止"

  # --- 確認を挟む ---
  g '\bgit[[:space:]]+push\b'  && ask "git push はユーザー確認が必要"
  g '\bgit[[:space:]]+(tag|commit[[:space:]]+--amend)\b' && ask "タグ付け / amend はユーザー確認が必要"
  g '\b(terraform|pulumi|cdk)[[:space:]]+(plan|diff|preview)\b' && ask "IaC の plan/diff はユーザー確認が必要（バックエンドに接続する）"
  g '\b(psql|mysql|mongosh|mongo|redis-cli|sqlite3)\b' && ask "DB クライアントの直接実行はユーザー確認が必要"
  g '\b(curl|wget|http|httpie)\b.*(-X[[:space:]]*(POST|PUT|PATCH|DELETE)|--request[[:space:]]+(POST|PUT|PATCH|DELETE)|--data|-d[[:space:]])' && ask "変更系 HTTP リクエストはユーザー確認が必要"
  ;;

Edit|Write|MultiEdit|NotebookEdit)
  F="$(printf '%s' "$INPUT" | jq -r '.tool_input.file_path // .tool_input.notebook_path // ""')"
  B="$(basename "$F")"
  case "$B" in
    .env|.env.local|.env.production|.env.prod|.env.staging|.env.development|.env.dev|*.pem|*.key|*.p12|*.pfx|id_rsa|id_ed25519|credentials.json|.npmrc|.netrc|.pgpass|service-account*.json)
      deny "秘密情報ファイル ($B) の編集は禁止。.env.example にキー名だけ追加し、値はユーザーが設定する";;
  esac
  case "$F" in
    */.github/workflows/*|*/.gitlab-ci.yml|*/Jenkinsfile|*/.circleci/*|*/bitbucket-pipelines.yml)
      ask "CI 設定 ($B) の変更はユーザー確認が必要";;
    */Dockerfile|*/docker-compose*.yml|*/docker-compose*.yaml|*.tf|*.tfvars|*/k8s/*|*/kubernetes/*|*/helm/*|*/wrangler.toml|*/wrangler.json*|*/vercel.json|*/fly.toml|*/serverless.yml|*/Procfile)
      ask "インフラ/デプロイ設定 ($B) の変更はユーザー確認が必要";;
    */migrations/*|*/migrate/*|*/db/schema.rb|*/schema.prisma|*/alembic/versions/*)
      ask "スキーマ/マイグレーション ($B) の変更はユーザー確認が必要（本番データに影響する）";;
    */package.json|*/pyproject.toml|*/Cargo.toml|*/go.mod|*/Gemfile|*/composer.json|*/requirements*.txt)
      ask "依存関係定義 ($B) の変更はユーザー確認が必要";;
  esac
  ;;
esac
exit 0
