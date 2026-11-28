# claude-code-boost

Claude Code を「プロジェクトごと・用途ごとに」作り替えるための自作部品を 1 か所にまとめたもの。
元は `claudehac`、`fixer/tools/pipeline`、`~/.claude/{agents,local-plugins}` に散っていた。

| 領域 | 場所 | 中身 |
|---|---|---|
| パイプライン | `plugins/pipeline/` | フック駆動の検証パイプライン（`verifiers/` に検証器、`examples/` に定義例）。`bin/pipeline` で実行 |
| スキル | `skills/` | `agent-desktop` `browser-use` `websearch` `greet-style` |
| プラグイン | `plugins/` | `rewrite`（ツール入力/モデル出力の書き換え）`inject`（毎ターンの文脈注入）`autosave` `kgauth` `serverdash` `barnowl`。`marketplace.json` で束ねる |
| 組み込みツール周り | `tools/` | `websearch`（検索 + `osint` / `code` アドオン）`paramproxy`（リクエストパラメータ変換）`factcheck` `cdp-bridge`（稼働中の Chrome を browser-use に渡す） |
| サブエージェント | `agents/` | `architect`（Opus / high）`routine`（Sonnet / low）`bear`（CLAUDE.md・MCP を読まない最小構成）`code-simplifier` `verify-app` |
| プロンプト上書き | `modes/` `policies/` `profiles/` `prompts/` | モード（dev / prod / review）= 働き方、ポリシー（secure）= データの扱い、プロファイル = それらの組み合わせ。各ディレクトリの `system-prompt.md` が上書き内容 |
| 起動・配線 | `bin/` | `claude`（project 設定だけで起動）`claude-mode`（mode/policy 付き起動）`claude-up` `agent` `env-sync` `mcp-link` `skills-link` `plugins-link` `mod-sync` `cloud` `claude-trace` |
| 見本 | `examples/sample-project/` | 上記を一通り使うプロジェクト（`--env dev|staging|prod`、`hac` ホワイトリスト、複数パイプライン） |
| 資料 | `docs/` | フック・ライフサイクル・環境変数の調査メモ、設計仕様 |

## 使う

```bash
./install.sh                                  # ~/.claude/{modes,policies,profiles} と bin/ を symlink（zshrc は触らない）
claude-mode --mode prod --policy secure       # モード + ポリシー付きで起動（--dry-run で合成結果だけ表示）
mod-sync --add plugins/rewrite                # プラグインを登録（~/.claude/local-plugins に置いて有効化）
websearch osint --help                        # tools/websearch（別途インストール。tools/websearch/README.md）
```

## 含めていないもの
`claudehac` に残してある。範囲外、または機微なため。
- Claude Code バイナリの解析結果（`build-analysis/` 約 467MB）、デスクトップ版のトレース（`desktop/` 約 196MB）
- サーバー側セーフガード通知の除去・検証まわり（`desafeguard`、`graft`、`court-guard`、関連の調査メモ）
- `security-review-limitations.md` など、上記に関する長い調査メモ

## 状態
- 未コミット（`git init` のみ）。リモートなし。
- `install.sh` と `claude-mode` はこの場所からは未実行。`~/.claude/{modes,policies}` は現状 `claudehac` を指している。
- `examples/sample-project/.claude/mcp.json` に絶対パス（`~/Desktop/pentest/...`）が残っている。
- `gitleaks` は `policies/secure/tests/run_matrix.py` のダミートークンだけを検出（`.gitleaksignore` で除外）。
