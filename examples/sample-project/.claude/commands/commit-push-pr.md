---
description: テスト → コミット → push → PR 作成を一気に行う
allowed-tools: Bash(git status:*), Bash(git diff:*), Bash(git add:*), Bash(git commit:*), Bash(git push:*), Bash(gh pr create:*), Bash(npm test:*)
---
現在の状態: !`git status --short`
差分: !`git diff HEAD --stat`

1. `npm test` が通らなければ中止して理由を報告する。
2. 差分に合わせたコミットメッセージで 1 コミットにまとめる。
3. 現在のブランチを push し、`gh pr create` で PR を作る（main 上なら先にブランチを切る）。
