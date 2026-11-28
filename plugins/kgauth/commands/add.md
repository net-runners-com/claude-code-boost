---
description: Kaggle アカウントのトークンを登録する（アカウントごとに 1 回）
allowed-tools: Bash(kgauth:*)
---

トークンは会話に貼らせない。ユーザーに次のどちらかを案内する:

- 端末で `! kgauth add --as <名前>` を実行してもらい、プロンプトにトークンを貼る（表示されない）。
  トークンは https://www.kaggle.com/settings の API → Create New Token で作る。
- 既に `~/.kaggle/access_token` があるなら `kgauth add --as <名前> --from-default` で取り込める（こちらは Claude が実行してよい）。

登録後 `kgauth accounts` で Kaggle のユーザー名が出ることを確認する。$ARGUMENTS があればアカウント名に使う。
