---
description: このプロジェクトで使う Kaggle アカウントを決める（.kgauth を作る）
allowed-tools: Bash(kgauth:*), Bash(git:*)
---

1. `kgauth accounts` で登録済みのアカウントとユーザー名を確認する。
2. 使うアカウントが登録済みなら `kgauth use <名前>` を実行する。どれか分からなければ一覧を見せて選んでもらう。推測で選ばない。
3. 未登録なら `/kgauth:add` に進む。
4. `.gitignore` に `.kgauth/` が入ったことと、`kgauth status` で意図したユーザーになったことを確認する。

$ARGUMENTS があればアカウント名として `kgauth use <名前>` に渡す。
