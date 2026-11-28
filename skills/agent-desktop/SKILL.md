---
name: agent-desktop
description: Use when the task needs computer use — seeing or operating desktop apps (macOS/Windows/Linux). Replaces cua-computer-use. Drives the agent-desktop CLI via Bash over the OS accessibility tree (no screenshots, no pixel matching).
---

# agent-desktop (computer use via CLI)

デスクトップアプリを**アクセシビリティツリー**で操作する。スクショ・座標マッチ不要。
モデルは内蔵しない＝ループはこちら側で回す: **snapshot → act on ref → snapshot で確認 → 繰り返す**。
1 コマンド＝1 JSON エンベロープ。Bash ツールで叩く。

## 前提

- インストール: `npm install -g agent-desktop`（または `brew install agent-desktop`）
- 初回: `agent-desktop status`（platform/権限/対応サーフェス）、
  macOS は `agent-desktop permissions --guide` で Accessibility 許可を通す
- **全サブコマンド・フラグは `agent-desktop --help` と各 `agent-desktop <cmd> --help` で確認する**（下記は最小セット。推測で未知フラグを使わない）

## 基本ループ

```bash
agent-desktop snapshot --app Finder -i      # 操作可能な要素。各要素に ref（例 @s8f3k2p9:e8）
agent-desktop click @s8f3k2p9:e8            # その snapshot の ref に対して操作
agent-desktop snapshot --app Finder -i      # もう一度観測して結果を確認
```

## 重要な制約（README 実測）

- **ref は snapshot に属す。** `@e8` の裸 ref は `INVALID_ARGS` で拒否。UI が変わったら ref は無効 → 取り直す
- **秘密を含む入力は `--stdin` で渡す**（`type` / `set-value` / `clipboard-set`）。プロセス引数に秘密を出さない。秘密ステップは単独コマンドで
- snapshot・clipboard 読み・スクショ・コマンド出力・デバッグ生成物には**私的なデスクトップ内容が入りうる**。公開ログ・アップロードに出さない

## 使い分け

- デスクトップアプリ操作 = この skill（agent-desktop）
- Web ブラウザ操作 = browser-use（MCP）
- 旧 `cua-computer-use` は起動時に `--disallowedTools 'mcp__cua-computer-use__*'` で無効化する前提
