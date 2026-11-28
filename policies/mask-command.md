---
description: secret-guard のマスク対象プロファイルを切り替える (full / standard / contacts / names / secrets-only)。profileLock の policy (secure) では無効
---
!mkdir -p .claude && printf '%s' "$ARGUMENTS" > .claude/secret-guard.profile && echo "profile → $ARGUMENTS" && node ~/.claude/hooks/secret-guard.mjs profiles

マスク対象プロファイルを `$ARGUMENTS` に切り替えた（上の一覧で `*` が現在値）。以降の Bash 出力・Read 判定はこのプロファイルに従う。ユーザーにそれだけ報告して終わる。
