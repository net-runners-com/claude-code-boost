# kgauth

Kaggle の API トークンをアカウント単位で保存し、プロジェクトごとに使い分ける Claude Code プラグイン。cfauth（Cloudflare 用、別レポ）の Kaggle 版。

## 何を解決するか

kaggle CLI のトークンは `~/.kaggle/access_token` に**ひとつだけ**置かれる。複数アカウントを使い分けていると、
直前に置いたトークンのまま別プロジェクトのカーネルを push し、別アカウントの GPU 枠（週 30 時間・同時 2 セッション）を食う。

## 仕組み

`kagglesdk/kaggle_env.py` の `get_access_token_from_env()` はトークンを次の順に探す。

1. `KAGGLE_API_V1_TOKEN_PATH`
2. `KAGGLE_API_TOKEN`（値でもファイルのパスでもよい）
3. `~/.kaggle/access_token`

`kgauth` は 1 を外し、2 にアカウントのトークンファイルのパスを入れて実行する。

```
~/.kgauth/accounts/<名前>/access_token   ← アカウントごとのトークン (600)
<project>/.kgauth/account                ← そのプロジェクトが使うアカウント名
```

## 使う

```
kgauth add --as runnersnet                 # トークンを貼り付けて登録 (表示されない)
kgauth add --as runnersnet --from-default  # ~/.kaggle/access_token を取り込む
kgauth accounts                            # 一覧と Kaggle のユーザー名
kgauth use runnersnet                      # このプロジェクトで使う (.kgauth を作り .gitignore に追記)
kgauth status
kgauth kaggle kernels push -p .
kgauth run -- ./push_queue.sh k-gsv
```

スラッシュコマンド: `/kgauth:add` `/kgauth:use` `/kgauth:status` `/kgauth:run`

## ガード

PreToolUse(Bash) フックが、`.kgauth` を持つプロジェクトで `kgauth` を通さない kaggle の書き込み
（push / create / version / delete / init / submit / upload）を deny する。list・status・output などの読み取りは素通し。
シェルスクリプトの中から呼ぶ kaggle は見えないので、スクリプトは `kgauth run -- ./script.sh` で包む。

## 対象外

- 旧形式の `kaggle.json`（ユーザー名 + キー）。新形式のアクセストークン（`KGAT_`）だけを扱う。

## 注意

- 編集後は `claude plugin install kgauth@hiroto-local` で再インストールしないとフック/コマンドに反映されない。
  `kgauth` 本体は `~/.local/bin/kgauth` からの symlink なので即反映。
