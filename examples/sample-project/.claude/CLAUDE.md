# hac-sample

claudehac の読み込み系（skills / plugins / MCP / agents / system prompt / env）を一通り載せたサンプルプロジェクト。

## 構成
- `src/greet.js` / `test/greet.test.js` — 動作確認用の最小コード。テストは `npm test`。
- `.claude/` — このプロジェクト専用の設定（下記）。

## ルール
- 変更後は `npm test` を通す。
- `npm publish` と `.env*` の読み取りは禁止（`.claude/settings.json` の deny）。
- 環境は `claude --env dev|staging|prod`。`CLAUDE_ENV` と `.claude/env/<name>.env` が効く。
