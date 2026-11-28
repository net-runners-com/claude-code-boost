# websearch

Operator-controlled web search over a **SearXNG** aggregator, with a **cloakbrowser** (headless
Chromium) path for anti-bot fronts. Core is stdlib-only; the `ddg` command uses `ddgs` for pure-HTTP DuckDuckGo. Ships a `websearch` CLI you call
from anywhere; the caller defines the output structure.

## Install

```bash
uv tool install --editable /path/to/tools/websearch   # editable recommended (avoids uv build-cache staleness)
# or: pipx install /path/to/tools/websearch  (bump version on each change)
./setup-extractor.sh                                   # one-time: reader extractor + config template
```

`uv tool install` puts `websearch` + `webfetch` on PATH. `setup-extractor.sh` installs the reader
extractor (Readability + linkedom + Turndown, **no browser**) to `~/.config/websearch/extract/` and
seeds `~/.config/websearch/config.json`. Uninstall: `uv tool uninstall websearch`.

Reader extraction is optional — without the extractor, `fetch --format markdown` falls back to a
stdlib approximation (lower quality). It needs `node` (already required for cloak/`--render`).

## Configure

Create `~/.config/websearch/config.json` (copy `config.example.json`). Everything has a built-in
default, so the file is optional.

```json
{
  "searxng_url": "http://127.0.0.1:8484",
  "mode": "json",                 // json(~1s) | browser(cloak headless)
  "max_results": 5,
  "safesearch": 0,
  "default_engines": [],          // [] = SearXNG defaults; e.g. ["bing","wikipedia"]
  "meta_engines": ["google","bing","duckduckgo","brave","startpage","qwant","wikipedia"],
  "user_agent": "...Chrome/120...",
  "cloakbrowser_trace": "~/.claude/skills/webtrace/scripts/trace.mjs"
}
```

Precedence: **env > config file > `~/.aggressor/searxng.conf` (url only) > defaults**.
Config file lookup: `$WEBSEARCH_CONFIG` → `$XDG_CONFIG_HOME/websearch/config.json` →
`./websearch.config.json`. Env overrides: `SEARXNG_URL`, `WEBSEARCH_SEARXNG_MODE`,
`WEBSEARCH_TIMEOUT`, `WEBSEARCH_UA`.

## Use

```bash
websearch search "claude code mcp" -n 5
websearch search 'site:github.com searxng' --template "{score}\t{title}\t{url}"
websearch meta "anthropic" --format jsonl --fields title,url
websearch image "anthropic logo" -n 3 --format json --fields img_src
websearch github "org:anthropics claude" --format csv --fields title,url
websearch filetype acme-corp.com --ext pdf,xlsx,sql,env -n 10 --format jsonl
```

Commands: `search`, `meta`, `image`, `ddg`, `dork`, `github`, `wayback <target>`,
`linkedin <domain>`, `breach <domain>`, `pastebin <domain>`, `filetype <domain>`.

- `ddg <query>` — DuckDuckGo via **pure HTTP** (the `ddgs` library + `primp`, which impersonates a
  browser's TLS/HTTP2 fingerprint and runs DDG's vqd flow). No browser, no proxy, ~4.5s, stable even
  when a plain-urllib scrape would be velocity-blocked. Bing-lineage index (complements google cse).
- `--rerank` — local-LLM semantic rerank (Ollama embeddinggemma, 768-dim cosine). Fixes
  keyword-literal mismatches from google cse. Adds `rerank_score` per hit (~2s). Needs Ollama
  (`ollama_url`, `rerank_model` in config, or `"rerank": true` to always apply).

Output (caller-defined): `--format text|json|jsonl|csv`, `--fields a,b,c`,
`--template "{k}..."`, `-n/--max`, `--time day|week|month|year`.
Hit keys: text `title,url,content,engine,score` / image `title,url,img_src,resolution,source,engine`.

## Fetch (built-in WebFetch replacement)

```bash
webfetch https://example.com                 # readable text (default)
webfetch <url> --format html|json|links      # raw HTML / {url,status,title,text} / link list
webfetch <url> --render                       # cloakbrowser headless: post-JS DOM, anti-bot fronts
webfetch <url> --max-chars 4000               # truncate body
# same via: websearch fetch <url> ...
```

Unlike built-in WebFetch it does not summarize — it returns the text and the model reads it.

## Override the built-ins

```bash
claude --disallowedTools WebSearch WebFetch ...
```

Drops both built-ins; the model uses `websearch` / `webfetch` instead (document this in a skill).

## Extend (plugins)

Drop a `*.py` in `~/.config/websearch/plugins/` (or a dir on `$WEBSEARCH_PLUGIN_PATH`) exposing
`register(reg)`. See `examples/plugin_news.py`. It adds subcommands — no token cost, no MCP.

Bundled examples: `plugin_news.py`, `plugin_code.py` (12 hosts' native APIs), `plugin_osint.py` (31 passive / consent-gated OSINT kinds — see [docs/osint.md](docs/osint.md)).

## Notes

- `mode: browser` only helps when the SearXNG **front** is behind anti-bot (public instances).
  It cannot bypass **upstream** engine blocks (a server IP that DDG/Brave/Google have flagged) —
  that needs a different exit IP or a working engine set via `default_engines`.
- SearXNG itself can run in Docker (colima) or bare; `websearch` only needs its URL.
