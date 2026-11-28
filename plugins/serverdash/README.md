# serverdash

ローカルで起動中のサーバー（superset プロジェクト含む）と、ホスティング済み URL を一覧表示。

- `/servers` … 一覧表示 + ダッシュボード起動（http://127.0.0.1:3999）
- `/servers add <URL> [名前]` … ホスティング URL を登録
- 登録先: `~/.superset/hosted-urls.json`
