# CDP Bridge — browser-use を Chrome 拡張経由で動かす

Chrome を再起動せず（ログイン済みセッションのまま）、browser-use に稼働中タブを操作させる。
claude.ai 拡張は流用できないので自前の最小拡張 + ブリッジを使う。

```
browser-use --(CDP over ws)--> bridge.py --(ws /ext)--> 拡張(chrome.debugger) --> Chrome タブ
```

## 1. ブリッジを起動（常駐）

```bash
./tools/cdp-bridge/run.sh         # 127.0.0.1:9333 で待受
```

## 2. 拡張をロード（初回だけ・手動）

1. Chrome で `chrome://extensions` を開く
2. 右上「デベロッパーモード」を ON
3. 「パッケージ化されていない拡張機能を読み込む」→ `tools/cdp-bridge/extension/` を選ぶ
4. 拡張がブリッジに自動接続する（ブリッジのログに `extension connected`）

## 3. 操作したいタブに attach

- 対象タブを開いた状態で、**ツールバーの拡張アイコンをクリック** → そのタブに `chrome.debugger` が attach
- Chrome に「"CDP Bridge" がデバッグしています」バナーが出る（chrome.debugger の仕様。消せない）
- ブリッジログに `attach_result: True <url>`

## 4. browser-use を繋ぐ

```bash
BU_CDP_WS='ws://127.0.0.1:9333/devtools/page/cdpbridge-page-1' \
  browser-use <<'PY'
print(page_info())
PY
```

ブリッジログに browser-use が送る CDP コマンド（`C-> <id> <method>`）が流れる。
対象タブがそのまま操作される。

## 注意・制約

- chrome.debugger は一部 CDP ドメイン非対応。未対応コマンドに当たるとそのコマンドだけ error になる（ログで分かる）→ 個別に埋める
- 対象タブで DevTools を開いていると attach 不可
- バナーは消せない（Chrome のセキュリティ仕様）
- ブリッジ・拡張とも 1 タブ/1 クライアント想定の最小実装

## ファイル

- `bridge.py` — CDP↔拡張 中継 + /json ディスカバリ。全メッセージをログ（`--quiet` で抑制）
- `extension/manifest.json` / `extension/background.js` — chrome.debugger で CDP を流す拡張
- `run.sh` — ブリッジ起動
