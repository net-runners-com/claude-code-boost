---
description: 起動中のローカルサーバーとホスティング URL の一覧（ダッシュボード起動 / CLI 表示）
---

ローカルで LISTEN 中のサーバー一覧を表示する。手順:

1. `node ${CLAUDE_PLUGIN_ROOT}/bin/serverdash --list` を実行し、結果の表をそのままユーザーに見せる
2. ダッシュボード（ブラウザ表示）が未起動なら `nohup node ${CLAUDE_PLUGIN_ROOT}/bin/serverdash > /tmp/serverdash.log 2>&1 &` で起動し、http://127.0.0.1:3999/ を案内する
3. 引数に `add <URL> [名前]` が付いていたら、`~/.superset/hosted-urls.json` に {title, url} を追記して登録完了を報告する

引数: $ARGUMENTS
