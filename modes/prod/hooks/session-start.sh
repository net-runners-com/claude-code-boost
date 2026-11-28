#!/bin/bash
cat <<'TXT'
[PROD MODE 有効] このセッションは本番運用プロジェクト向けの制限モードで動いている。
- 破壊的コマンド（rm -rf, git reset --hard, force push, DROP TABLE, terraform apply, kubectl delete, デプロイ, publish 等）はフックで拒否される。回避策を探さず、ユーザーに手動実行を依頼する。
- .env / 鍵ファイルの読み書きは拒否される。
- test-gate: HEAD との差分規模に応じて、対応テストの存在・テストファイルの更新・テスト実行成功を要求する。未達なら Stop で差し戻し、git commit は拒否される。
- 免除はユーザーが TEST_GATE=off か .claude/test-gate.off を置いた時のみ（自分で作ってはいけない）。
TXT
