---
name: websearch
description: Operator-controlled web search CLI (SearXNG + cloakbrowser) to use instead of built-in WebSearch. Covers general/meta/image search and OSINT dorks (github, wayback, linkedin, breach, pastebin, filetype), with caller-defined output structure (json/jsonl/csv/template). Run the installed `websearch` command via Bash.
---

# websearch (CLI)

SearXNG 集約を使う自前検索。インストール済みの `websearch` コマンド(PATH 上)を Bash で叩く。
MCP ではないので常時トークンは 0(このスキルの説明分のみ)。結果の構造は呼び出し側が決める。

未インストールなら: `uv tool install /path/to/tools/websearch`(または `pipx install`)。

## 設定

`~/.config/websearch/config.json`(無ければ組み込み既定)。優先順:
環境変数 > このファイル > `~/.aggressor/searxng.conf`(URLのみ) > 既定。

```json
{ "searxng_url": "http://127.0.0.1:8484", "mode": "json",
  "max_results": 5, "default_engines": [], "safesearch": 0 }
```

`mode`: `json`(~1s)/ `browser`(cloak headless、public 鯖のフロント越え用)。env 即席上書き:
`SEARXNG_URL` / `WEBSEARCH_SEARXNG_MODE`。

## コマンド

| command | 引数 | 内容 |
|---|---|---|
| `search`   | `<query> [--engines a,b] [--categories a,b]` | 汎用。`site:` `filetype:` 等の演算子可 |
| `meta`     | `<query>` | 主要エンジン横断 + URL dedupe |
| `image`    | `<query>` | 画像(img_src+page+resolution) |
| `dork`     | `<query>` | google+bing+ddg 集約 |
| `ddg`      | `<query>` | **DuckDuckGo を pure HTTP**(ddgs/primp のブラウザTLS偽装)。ブラウザ不要・proxy不要・~4.5s・安定 |
| `github`   | `<query>` | GitHub コード検索 |
| `wayback`  | `<target>` | web.archive.org |
| `linkedin` | `<domain>` | 社員プロフィール dork |
| `breach`   | `<domain>` | HIBP/DeHashed/LeakIX/IntelX 言及 |
| `pastebin` | `<domain>` | pastebin/ghostbin/paste.ee |
| `filetype` | `<domain> [--ext pdf,sql,env]` | 漏えい文書 |

## 出力構造(呼び出し側が定義)

- `--format text|json|jsonl|csv`(既定 text)
- `--fields title,url,content` — キーと順序を限定
- `--template "{title}\t{url}"` — 1件の構造を完全指定(Python format)
- `-n/--max N`(既定は config の max_results) / `--time day|week|month|year`
- `--rerank` — ローカル LLM(Ollama embeddinggemma)で意味的に並べ替え。google cse のキーワード一致ミスを矯正(~2s)。`rerank_score` が各 hit に付く。config `"rerank": true` で常時有効

hit キー: text系 `title,url,content,engine,score` / 画像 `title,url,img_src,resolution,source,engine`。

## 例

```bash
websearch meta "claude code mcp" -n 5 --format jsonl --fields url
websearch search 'site:github.com searxng' --template "{score}\t{title}\t{url}"
websearch github "org:anthropics claude" --format csv --fields title,url
websearch image "anthropic logo" -n 3 --format json --fields img_src
websearch filetype acme-corp.com --ext pdf,xlsx,sql,env -n 10 --format jsonl
```

## fetch(組み込み WebFetch の置き換え)

URL 本文取得は `webfetch`(単独コマンド)か `websearch fetch`。組み込み WebFetch と違い要約せず返す
(要約はモデル側)。既定はリーダービュー抽出 = Mozilla Readability + Turndown(ナビ/広告を除去した
クリーンな Markdown、browser 不要)。

```bash
webfetch https://example.com                      # Markdown(リーダー抽出・既定)
webfetch <url> --format text|html|json|links      # プレーン / 生HTML / {url,status,title,markdown} / リンク一覧
webfetch <url> --render                            # cloakbrowser headless で JS 実行後 DOM・anti-bot 越え
webfetch <url> --max-chars 4000                    # 本文を N 文字で切る
```

リーダー抽出器は `~/.config/websearch/extract/`(`setup-extractor.sh` で配置)。未設置なら stdlib の
近似にフォールバック(品質は落ちる)。

## 組み込みを上書きする(WebSearch / WebFetch 両方)

組み込みは `--disallowedTools` で消し、このツールに寄せる:

```bash
claude --disallowedTools WebSearch WebFetch ...
```

WebSearch はサーバ側ツールなので定義ごと消える。WebFetch はクライアント側だが同様に無効化され、
代わりに `websearch` / `webfetch` を使う。

## 拡張(プラグイン)

`~/.config/websearch/plugins/*.py` に `register(reg)` を置くとサブコマンドが増える
(例 `tools/websearch/examples/plugin_news.py`)。トークン増なし。

## 注意

- DDG/Brave/素Google は SearXNG サーバの出口IPが焼けてると 0件(bot判定・UAでは直らない)。
  `default_engines` を生きてる物(bing/wikipedia/github 等)に寄せるか出口IPを変える。
- `mode: browser` は SearXNG フロントの anti-bot を越えるだけで、上流エンジンの弾きは越えられない。
- このスキルは claudehac プロジェクト固有。他プロジェクトでも使うなら `~/.claude/skills/websearch/` にコピー
  (コマンド自体は PATH 上なのでどこでも動く)。
