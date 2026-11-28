# claude モード切り替え

`~/.claude/modes/<name>/` に 1 モード 1 ディレクトリ。`claude --mode <name>` で起動。

```
claude --mode prod        # = claude --prod
claude --mode dev         # = claude --dev
claude --mode review      # = claude --review
claude --modes            # 一覧
claude                    # 通常起動（素通し）
claude --mode prod --policy secure   # policy（データ取扱）と重ねる。--secure は短縮形
```

`mode` = どう働くか、`policy` = データをどう扱うか（`../policies/README.md`）。ランチャーが両方の
settings.json を合成（deny/ask/hooks は結合、それ以外は後勝ち）して 1 ファイルで `--settings` に渡す。

`~/.zshrc` の `claude()` ラッパーが `bin/claude-mode` に振り分ける。`claude-mode --dry-run ...` で合成結果を確認できる。

## モードディレクトリの中身

| ファイル | 必須 | 役割 |
|---|---|---|
| `settings.json` | ✅ | `--settings` で注入。permissions / hooks / env |
| `system-prompt.md` | | `--append-system-prompt-file` で注入。1 行目がモード一覧の説明になる |
| `forbidden-args` | | 1 行 1 正規表現（全体一致）。一致する起動引数を拒否 |
| `env` | | 起動前に source される bash |
| `setting-sources` | | `--setting-sources` に渡す値（例 `project,local`）。ユーザー設定のフックとの競合を避けたい policy で使う |
| `hooks/` | | settings.json から `$HOME/.claude/modes/<name>/hooks/...` で参照 |

新しいモードを足す = ディレクトリを作って `settings.json` を置くだけ。

## prod モード（本番運用プロジェクト向け）

### 止めるもの（PreToolUse `hooks/guard.sh` + `permissions.deny`）
- `sudo`、`curl | sh`、`rm -r`（node_modules/dist/build/coverage/tmp 等の生成物以外）、`/` `~` `..` への rm/mv
- git: force push、`reset --hard`、`clean -f`、`checkout -- .`、`branch -D`、`stash drop`、main/master への rebase/merge、`--no-verify`
- DB: `DROP`/`TRUNCATE`/WHERE なし `DELETE`、`prisma migrate reset`、`rails db:drop` 等
- IaC/インフラ: `terraform apply|destroy`、`kubectl delete|apply|…`、`helm install|…`、aws/gcloud/az の変更系
- デプロイ/publish: `wrangler deploy`、`vercel --prod`、`fly deploy`、`gh pr merge`、`npm publish` 等
- 秘密情報: `.env*`/`*.pem`/`*.key`/`id_rsa` の読み書き、`printenv`、`echo $…KEY`
- `NODE_ENV=production` 等を付けた実行

### 確認を挟むもの（`ask`）
`git push`、`git tag`/`--amend`、`terraform plan`、DB クライアント直叩き、変更系 curl、
CI 設定 / Dockerfile / *.tf / migrations / package.json 等の編集。

### テスト強制（`test-gate.mjs` — createskill 製）
`~/.claude/hooks/test-gate.mjs`（install.sh が `createskill/hooks/` からリンク）。HEAD との差分規模で要求を段階化:

| level | 条件（ソース行数 / ファイル数） | 要求 |
|---|---|---|
| trivial | ≤20 / ≤2 | なし |
| small | ≤80 / ≤5 | 変更ソース全てに対応テスト or テストを触っている |
| medium | ≤300 / ≤10 | テストを触っている and テストが通る |
| large | それ以上 | medium + 新規ソース全てに対応テスト |

- **Stop**: 未達なら差し戻し（1 ターン 1 回、`stop_hook_active` で打ち止め）
- **PreToolUse(Bash) `git commit`**: ステージ差分で評価、未達なら deny。`--no-verify` は test-gate では素通しだが prod の guard.sh が deny する
- 設定: `~/.claude/test-gate.json` → `<project>/.claude/test-gate.json`。免除: `TEST_GATE=off` / `.claude/test-gate.off`

### 起動時に拒否する引数
`--dangerously-skip-permissions`、`--bare`、`--safe-mode`、`--permission-mode bypassPermissions|dontAsk|acceptEdits|auto`

### 既知の限界
- 判定は正規表現。未知のコマンドは通る。`permissions.deny` は二重化のため。
- test-gate のテスト実行は自動検出（package.json scripts.test / pytest / go.mod 等）。見つからなければ構造チェックのみ。
- セッション途中でモードは切り替えられない（`--settings` は起動時のみ）。
