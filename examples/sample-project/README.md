# hac-sample

[claudehac](../claudehac) の読み込み機構を一通り載せたサンプル。コード本体は `src/greet.js` だけ。

```bash
npm test                 # node --test
claude --env dev         # dev | staging | prod。CLAUDE_ENV と .claude/env/<name>.env が効く
```

## `.claude/` の中身

| パス | 役割 |
|---|---|
| `CLAUDE.md` / `system.md` | プロジェクトの指示 / システムプロンプト追加分 |
| `settings.json` | 権限、hooks、`hac`（ルートから読み込む項目のホワイトリスト） |
| `mcp.json` | MCP サーバー（`enabledMcpjsonServers` で有効化） |
| `env/*.env` | `--env` で切り替わる環境変数 |
| `rules/` | コードスタイル、テストの規約 |
| `agents/` | プロジェクト専用のサブエージェント（`code-simplifier`、`verify-app`） |
| `skills/` `commands/` | プロジェクト専用のスキル（`greet-style`）とコマンド（`commit-push-pr`、`techdebt`） |
| `pipelines/` | `sample`（基本）、`lint`、`verify-agent`（サブエージェントを含む） |
| `workflows/` | `verify-and-ship.js`（Workflow 用。トップレベル `return` を使うので `node` 単体では動かない） |
| `hooks/` | `syntax-check.sh`（Edit/Write 後の構文チェック） |

`hac.skills / agents / plugins / pipelines / commands` に書いたものだけが、ルート側（`~/.claude` 等）から読み込まれる。

## 未検証
実際の `claude` を起動しての読み込み確認はしていない。
