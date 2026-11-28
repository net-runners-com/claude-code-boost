# profile（環境定義 manifest）

`mode`（どう働くか）と `policy`（データ取扱）を**パス参照で束ねる 1 ファイル**。
pipeline・環境設定ファイル・追加 settings も全部パスで宣言し、`claude --profile <name>` 一発で再現する。

```
claude --profile prod-secure     # ~/.claude/profiles/prod-secure.json で起動
claude --profiles                # 一覧
claude-profile --dry-run prod-secure   # 合成結果と exec コマンドを確認
claude-profile ./some/path.json  # パス直指定も可
```

`~/.zshrc` の `claude()` ラッパーが `--profile` を `bin/claude-profile` に振り分ける（`install.sh` が配線）。

## schema（`profiles/<name>.json`）

```jsonc
{
  "name": "prod-secure",                 // プロファイル名（省略時はファイル名）
  "include":  ["~/.claude/modes/prod",   // mode/policy "ディレクトリ" をパス参照。
               "~/.claude/policies/secure"], //   中の settings.json / system-prompt.md / env /
                                          //   forbidden-args / setting-sources を拾う
  "settings": ["./extra.settings.json"], // 追加 settings.json をパスで重ねる。plugin は enabledPlugins でここ
  "env":      ["~/.config/claude/x.env"],// 環境設定ファイルをパスで source（後勝ち、リポジトリ外OK）
  "pipeline": ["./pipelines/legal.json"] // パイプライン spec をパス（先頭をアクティブ化）
}
```

- **全てパス**。`~` / 絶対 / **profile ファイルからの相対**。存在しなければ **fail-closed で起動中止**。
- `name` 以外は任意。配列は空でよい。
- 合成ルールは `bin/lib/compose.sh`（`claude-mode` と共有）: settings は深いマージ（`permissions.{allow,ask,deny}` と `hooks.<event>` は結合、他は後勝ち）、`system-prompt.md` 連結、`env` を順に source、`forbidden-args` 和集合で起動引数を検査、`setting-sources` があれば `--setting-sources`。

## 名前キーを持たない理由

`mode` / `policy` / `mask` の**名前キーは作らない**（参照の実体はパスに一本化）:

- **mode / policy** → `include` にディレクトリのパスを並べる。
- **mask**（`SECRET_GUARD_PROFILE`）→ `env` ファイルに `export SECRET_GUARD_PROFILE=contacts` と書く。
- **plugin / MCP の有効化** → 参照する settings ファイルの `enabledPlugins` に書く（profile 側に専用キーは持たない）。

## pipeline

- `pipeline` は配列だが、エンジンのアクティブは単一なので**先頭 1 本だけ**を有効化する（2 本以上は警告して先頭を採用）。1 本の spec に classic stage と function-hook stage を両方書けるので通常これで足りる。
- classic は `CLAUDE_PIPELINE_SPEC`（spec の絶対パス）を export して有効化。function-hook は `pipeline env --path <spec>` を `eval` して `PIPELINE_FUNCHOOKS` + `CLAUDE_CODE_ENABLE_FUNCTION_HOOKS` を立てる。
- function-hook を実際に動かすには `register.mjs` をプラグインとしてロードする配線が別途必要（`tools/pipeline/README.md` 参照）。

## launch.env との違い

`.claude/launch.env` 自動探索（`ANTHROPIC_BASE_URL` 等の注入）は、**profile/mode を付けない素の `claude`** にだけ効く。profile を使うときは env を `env` キーのパスで明示する。
