# Profile manifest — 設計ドキュメント

日付: 2026-11-23 / 承認: ユーザー（schema 確定・実装+push まで委任）

## intent / why

今は `claude --mode prod --policy secure --mask contacts` に加え、pipeline の有効化
(`.claude/pipeline.active` + `eval "$(pipeline env)"`)、plugin 有効化（settings の `enabledPlugins`）、
env ファイルの読み込みを**別々の手順**で組んでいる。1 環境 = 1 ファイルで宣言し、`claude --profile <name>`
一発で完全再現したい。クラウドセッション/他マシンへの持ち出し（self-contained 方針）にも効く。

## goals
- `profiles/<name>.json`（参照の束）1 枚で mode/policy/pipeline/env/settings を**パス参照**で合成し `claude` を起動。
- 既存の合成ロジック（`bin/claude-mode` の jq 深いマージ、system-prompt 連結、env source、forbidden-args、setting-sources）を**再利用**。
- `claude --profile <name>` / `--profiles`（一覧）/ `--dry-run` 対応。

## non-goals
- mode/policy ディレクトリ構造の廃止・移行（実体はそのまま。profile は参照のみ）。
- plugin 有効化の独自機構（settings の `enabledPlugins` に任せる）。
- セッション途中の切替（`--settings` は起動時のみ、の制約は不変）。

## anti-goals
- profile に設定の実体をインライン展開して mode/policy と二重管理になること。
- 名前解決の魔法（mode 名→ディレクトリの暗黙変換）を profile 層に持ち込むこと。**全てパス**。

## constraints
- パスは `~` / 相対（profile ファイルからの相対 or cwd？ → **profile ファイルからの相対**に統一）/ 絶対を許可。
- function-hook pipeline は launch 前 env 固定（`CLAUDE_CODE_ENABLE_FUNCTION_HOOKS` + `PIPELINE_FUNCHOOKS`）。profile 起動時に export。
- fail-closed: 参照パスが存在しなければ起動中止（黙ってスキップしない）。

## approach（案1: manifest → 既存合成に展開するリゾルバ、採用）

却下: 案2（profile を第一級ディレクトリ化＝過剰）、案3（mode に畳む＝mode/policy の直交性を壊す）。

### profile schema
```jsonc
// profiles/clinic.json   →   claude --profile clinic
{
  "name": "clinic",
  "include":  ["~/.claude/modes/prod", "~/.claude/policies/secure"], // ディレクトリをパス参照。中の
                                                                      // settings.json/system-prompt.md/env/
                                                                      // forbidden-args/setting-sources を拾う
  "settings": ["./clinic.settings.json"],   // 追加 settings をパスで重ねる（plugin は enabledPlugins でここ）
  "env":      ["~/.config/claude/clinic.env"], // 環境設定ファイルをパスで source（後勝ち、リポジトリ外OK）
  "pipeline": ["./pipelines/legal.json"]    // パイプライン spec をパス。classic 有効化 + function-hook env
}
```
- `mode`/`policy`/`mask` という**名前キーは持たない**。mode/policy は `include` のパスで、mask は env ファイルで `export SECRET_GUARD_PROFILE=...`。
- 全キー任意（`name` 以外）。配列は後勝ち合成。

### 合成の順序（リゾルバ = `bin/claude-profile`、`claude-mode` のロジックを共有）
1. `include` 各ディレクトリ → `settings.json` を収集。続いて `settings` 各ファイルを収集。
2. 収集した settings を既存 jq で深いマージ（`permissions.{allow,ask,deny}` と `hooks.<event>` は結合、他は後勝ち）→ `$CACHE/<name>.settings.json`。
3. `include` の `system-prompt.md` を連結 → `--append-system-prompt-file`。
4. `include` の `env` → `env`（profile の `env`）の順に source（後勝ち）。
5. `include` の `forbidden-args` 和集合で起動引数を検査。`setting-sources` があれば `--setting-sources`。
6. `pipeline` 各パス: 先頭を `.claude/pipeline.active`（classic アクティブ）にし、`pipeline env` 相当（function-hook env）を export。
   - 実装注: `tools/pipeline/bin/pipeline` に「spec パス指定で env を emit / アクティブ化」する口が無ければ足す（`pipeline use <path>` / `pipeline env <path>`）。
7. `CLAUDE_PROFILE=<name>` を export して `exec claude --settings ... [args]`。

### claude-mode との関係
- `bin/claude-mode` の合成関数（jq マージ・prompt 連結・env source・forbidden-args・setting-sources）を共有ライブラリ `bin/lib/compose.sh` に抽出し、`claude-mode` と `claude-profile` の両方が source する（重複排除）。
- `claude-mode` は後方互換で残す（`--mode/--policy/--mask` はそのまま）。

## 必須リファクタリング（実装発見・2026-11-23）
`~/.zshrc` に `claude()` が**2つ**定義され、後の `BARNOWL_CLAUDE_WRAPPER`(96行〜) が
`claude-modes-wrapper-v2`(63行〜) を上書きしている。結果 `claude --mode prod` は claude-mode を通らず
素の `claude` に `--mode` が渡り**事実上機能していない**。
→ 2 つを**1 つの wrapper に統合**する:
- `--profile <name>` / `--profiles`、既存の `--mode/--policy/--mask/--prod/--dev/--review/--secure/--modes` を解釈 → `claude-profile`/`claude-mode` に委譲。
- 加えて barnowl の `.claude/launch.env` 自動探索 + `CLAUDE_EXTRA_ARGS` 注入も同一 wrapper 内で行う。
- `install.sh` の zshrc パッチもこの統合版を書くよう更新。マーカー（`claude-modes-wrapper` / `BARNOWL_CLAUDE_WRAPPER`）で冪等に置換。

## install / 配線
- `install.sh` に `profiles` を追加（`~/.claude/profiles` → repo `profiles/` の symlink、既存の modes/policies と同じ扱い）。
- `bin/claude-profile` を `~/.local/bin` にリンク。
- 統合 zshrc wrapper を書き込み。

## builder に委ねる点
- `compose.sh` 抽出の粒度、`pipeline` CLI に足す口の正確な名前/シグネチャ。
- `include` エントリがファイル（ディレクトリでなく単一 settings）だった場合に許容するか（まずはディレクトリ前提、単一 settings は `settings` キーで）。
- サンプル profile を `profiles/` に 1 つ置く（dev か prod+secure）。

## 検証
- `claude-profile --dry-run <name>` で合成 settings / prompt / exec コマンド / export される pipeline env を表示し、手で確認。
- 既存 `claude-mode --dry-run prod --policy secure` が壊れていないこと。
- zshrc 統合後、`claude --mode prod` が claude-mode を通ること（従来 dead だったのが直る）。
</content>
