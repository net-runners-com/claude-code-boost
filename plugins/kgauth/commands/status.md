---
description: このプロジェクトで有効な Kaggle アカウントを確認する
allowed-tools: Bash(kgauth:*)
---

`kgauth status` を実行して報告する。`.kgauth` が無ければ ~/.kaggle/access_token のアカウントが使われる（取り違えの危険がある）ことと、`/kgauth:use` で分離できることを伝える。
