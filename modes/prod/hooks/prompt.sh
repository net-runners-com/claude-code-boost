#!/bin/bash
# UserPromptSubmit: 毎ターン PROD MODE を短く再注入
jq -n --arg c "[PROD MODE] 本番運用プロジェクト。破壊的操作・デプロイ・秘密情報の読み書きは禁止（フックで拒否される）。本番コードを変更したら対応するテストを追加/更新し、テストを通してから終了する（test-gate が差分規模に応じて Stop / git commit を止める）。テストの削除・skip・期待値の書き換えで通すのは禁止。" \
  '{hookSpecificOutput:{hookEventName:"UserPromptSubmit",additionalContext:$c}}'
