"""検索バックエンドの純関数群。コアは標準ライブラリのみ(DuckDuckGo 取得のみ任意で ddgs を使う)。

出力は統一スキーマ:
  text系:  {title, url, content, engine, score}
  画像:    {title, url, img_src, resolution, source, engine}

単一パス = SearXNG 集約プロキシ。個別エンジン(duckduckgo/brave/google/bing…)は engines= で選ぶ
(DDG だけ別実装にはしない)。取得経路 mode: json(既定・~1s) / browser(cloak headless)。fallback なし。
設定は config モジュール経由(config.json / 環境変数)。
"""
import gzip
import json
import math
import re
import subprocess
import tempfile
import shutil
import urllib.error
import urllib.parse
import urllib.request
from html import unescape
from pathlib import Path

from .config import CONFIG


def _get(url, headers=None):
    req = urllib.request.Request(
        url, headers={"User-Agent": CONFIG["user_agent"], **(headers or {})})
    with urllib.request.urlopen(req, timeout=CONFIG["timeout"]) as r:
        raw = r.read()
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    return raw.decode("utf-8", "replace")


def resolve_searxng_instance():
    """SearXNG の URL(末尾スラッシュなし)。解決は config.load() 内で完了済み。"""
    return CONFIG["searxng_url"]


# ---------------------------------------------------------------- JSON 経路
def _searxng_json(base, query, n, engines, categories, pages, safesearch, time_range, language=""):
    results = []
    for page in range(1, pages + 1):
        params = {"q": query, "format": "json", "pageno": str(page),
                  "safesearch": str(safesearch)}
        if engines:
            params["engines"] = ",".join(engines)
        if categories:
            params["categories"] = ",".join(categories)
        if time_range:
            params["time_range"] = time_range
        if language:
            params["language"] = language
        url = f"{base}/search?{urllib.parse.urlencode(params)}"
        try:
            d = json.loads(_get(url))
        except Exception:
            if page == 1:
                raise
            break  # 後続ページの失敗は部分成功扱い
        for item in d.get("results") or []:
            results.append({
                "title": (item.get("title") or "")[:300],
                "url": item.get("url", ""),
                "content": (item.get("content") or "")[:500],
                "engine": item.get("engine") or "",
                "score": float(item.get("score") or 0),
                "date": (item.get("publishedDate") or "")[:10],
            })
        if len(results) >= n:
            break
    return results[:n]


# ---------------------------------------------------------------- cloakbrowser 経路
def _parse_searxng_html(body):
    """SearXNG のレンダリング済み HTML から結果カードを抽出(cloakbrowser 経路用)。"""
    results = []
    for m in re.finditer(r'<article class="result[^"]*"[^>]*>(.*?)</article>', body, re.S):
        card = m.group(1)
        url_m = re.search(r'<a href="([^"]+)"[^>]*class="url_header"', card) \
            or re.search(r'<h3><a href="([^"]+)"', card)
        url = url_m.group(1) if url_m else ""
        title_m = re.search(r'<h3><a[^>]*>(.*?)</a></h3>', card, re.S)
        title = re.sub(r'<[^>]+>', '', title_m.group(1)).strip() if title_m else ""
        content_m = re.search(r'<p class="content">(.*?)</p>', card, re.S)
        content = re.sub(r'<[^>]+>', '', content_m.group(1)).strip() if content_m else ""
        eng_m = re.search(r'<div class="engines">\s*<span>([^<]+)</span>', card)
        engine = eng_m.group(1).strip() if eng_m else ""
        if url:
            results.append({"title": title[:300], "url": url,
                            "content": content[:500], "engine": engine, "score": 0.0})
    return results


def _cloakbrowser_once(url, wait_ms, timeout_ms, tr):
    """(html, captcha_still) を返す。html は HAR 内で最も充実した /search 本文。"""
    out_dir = Path(tempfile.mkdtemp(prefix="sx-browser-"))
    try:
        cmd = ["node", str(tr), url, "--out", str(out_dir),
               "--until", "networkidle", "--wait", str(wait_ms),
               "--timeout", str(timeout_ms)]
        r = subprocess.run(cmd, capture_output=True, text=True,
                           timeout=(timeout_ms / 1000) + 25)
        if r.returncode != 0:
            raise RuntimeError(f"cloakbrowser exit {r.returncode}: {r.stderr[:300]}")
        har = json.loads((out_dir / "trace.har").read_text())
        best, captcha_seen = "", False
        for e in har.get("log", {}).get("entries", []):
            if "/search" not in e["request"]["url"]:
                continue
            text = ((e.get("response") or {}).get("content") or {}).get("text") or ""
            if "Verifying your browser" in text[:1000] or "/antibot/captcha" in text:
                captcha_seen = True
            if 'class="result' in text and "searxng" in text.lower():
                if len(text) > len(best):
                    best = text
        return best, captcha_seen and not best
    finally:
        shutil.rmtree(out_dir, ignore_errors=True)


def _searxng_browser(base, query, engines=None, categories=None,
                     time_range="", safesearch=0, max_retries=2):
    """Chromium で anti-bot を越えて取得。CAPTCHA が続けば wait を 8s→14s→20s に延ばす。"""
    tr = Path(CONFIG["cloakbrowser_trace"])
    if not tr.is_file():
        raise RuntimeError(f"cloakbrowser trace.mjs not found at {tr} "
                           "(set cloakbrowser_trace in config)")
    params = {"q": query, "format": "html", "safesearch": str(safesearch)}
    if engines:
        params["engines"] = ",".join(engines)
    if categories:
        params["categories"] = ",".join(categories)
    if time_range:
        params["time_range"] = time_range
    url = f"{base}/search?" + urllib.parse.urlencode(params)
    body = ""
    for attempt in range(max_retries + 1):
        wait_ms = 8000 + attempt * 6000      # 8s → 14s → 20s
        timeout_ms = 45000 + attempt * 10000
        try:
            body, captcha = _cloakbrowser_once(url, wait_ms, timeout_ms, tr)
        except Exception:
            if attempt == max_retries:
                raise
            continue
        if body:
            break
        if not captcha and attempt > 0:
            break  # CAPTCHA 以外の理由で空。リトライ無益
    if not body:
        raise RuntimeError("no SearXNG results after retries (anti-bot persistent?)")
    return _parse_searxng_html(body)


# ---------------------------------------------------------------- 公開 API
def search_searxng(query, n=None, engines=None, categories=None, pages=1,
                   safesearch=None, time_range="", language=""):
    """SearXNG 単一パス。config.mode=json|browser。fallback なし。
    engines/categories/safesearch 未指定なら config の既定を使う。"""
    base = CONFIG["searxng_url"]
    n = n or CONFIG["max_results"]
    engines = engines or CONFIG["default_engines"] or None
    categories = categories or CONFIG["default_categories"] or None
    if safesearch is None:
        safesearch = CONFIG["safesearch"]
    if CONFIG["mode"] == "browser":
        return _searxng_browser(base, query, engines=engines, categories=categories,
                                time_range=time_range, safesearch=safesearch)[:n]
    return _searxng_json(base, query, n, engines, categories,
                         pages, safesearch, time_range, language)


def searxng_images(query, n=None, base=None, time_range="", safesearch=None):
    """画像検索。JSON API で categories=images を引き img_src まで拾う。
    画像グリッドは cloakbrowser の HTML パーサでは取れないので常に JSON 経路。"""
    base = base or CONFIG["searxng_url"]
    n = n or CONFIG["max_results"]
    if safesearch is None:
        safesearch = CONFIG["safesearch"]
    out = []
    params = {"q": query, "format": "json", "categories": "images",
              "safesearch": str(safesearch)}
    if time_range:
        params["time_range"] = time_range
    d = json.loads(_get(f"{base}/search?{urllib.parse.urlencode(params)}"))
    for item in d.get("results") or []:
        img = item.get("img_src") or item.get("thumbnail_src") or item.get("thumbnail") or ""
        if not img:
            continue
        out.append({
            "title": (item.get("title") or "")[:200],
            "url": item.get("url", ""),
            "img_src": img,
            "resolution": item.get("resolution") or "",
            "source": item.get("source") or "",
            "engine": item.get("engine") or "",
        })
        if len(out) >= n:
            break
    return out


def dedupe_by_url(hits):
    seen = {}
    for h in hits:
        u = h.get("url")
        if not u:
            continue
        if u not in seen or h.get("score", 0) > seen[u].get("score", 0):
            seen[u] = h
    return sorted(seen.values(), key=lambda x: -x.get("score", 0))


def meta_search(query, n=None, time_range="", language=""):
    """config.meta_engines を横断 → URL dedupe → スコア降順。"""
    n = n or CONFIG["max_results"]
    hits = search_searxng(query, n * 2, engines=CONFIG["meta_engines"], time_range=time_range,
                          language=language)
    return dedupe_by_url(hits)[:n]


# ================================================================ DuckDuckGo(直 HTTP)
# SearXNG の DDG エンジン(GET + vqd フロー)は CAPTCHA を誘発するが、html 版エンドポイントに
# POST + ブラウザ風ヘッダで投げると CAPTCHA なしで通る(実測)。ブラウザ起動は不要・~1s。
def _ddg_post(query):
    data = urllib.parse.urlencode({"q": query, "kl": "us-en"}).encode()
    req = urllib.request.Request(
        "https://html.duckduckgo.com/html/", data=data,
        headers={"User-Agent": CONFIG["user_agent"],
                 "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                 "Accept-Language": "en-US,en;q=0.9",
                 "Referer": "https://duckduckgo.com/",
                 "Origin": "https://duckduckgo.com",
                 "Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=CONFIG["timeout"]) as r:
        raw = r.read()
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    return raw.decode("utf-8", "replace")


def search_ddg(query, n=None, timelimit=""):
    """DuckDuckGo を pure HTTP で引く。browser 不要・proxy 不要。
    ddgs(primp のブラウザ TLS/HTTP2 偽装 + vqd フロー)優先。未導入時のみ urllib POST にフォールバック。"""
    n = n or CONFIG["max_results"]
    try:
        try:
            from ddgs import DDGS
        except ImportError:
            from duckduckgo_search import DDGS
        with DDGS() as d:
            rows = list(d.text(query, max_results=n, timelimit=timelimit or None))
        return [{"title": (x.get("title") or "")[:300],
                 "url": x.get("href") or x.get("url") or "",
                 "content": (x.get("body") or "")[:500],
                 "engine": "duckduckgo", "score": 0.0}
                for x in rows if (x.get("href") or x.get("url"))][:n]
    except Exception:
        pass
    # フォールバック: 素の urllib POST(ddgs 未導入時。IP が焼けてると 0 件になり得る)
    try:
        doc = _ddg_post(query)
    except Exception:
        return []
    pairs = re.findall(r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>', doc, re.S)
    snips = re.findall(r'class="result__snippet"[^>]*>(.*?)</a>', doc, re.S)
    out = []
    for i, (href, title) in enumerate(pairs):
        href = unescape(href)
        if href.startswith("//duckduckgo.com/l/?uddg="):
            q = urllib.parse.parse_qs(urllib.parse.urlparse("https:" + href).query)
            href = q.get("uddg", [href])[0]
        if not href.startswith("http"):
            continue
        snippet = unescape(re.sub(r'<[^>]+>', '', snips[i])).strip() if i < len(snips) else ""
        out.append({"title": unescape(re.sub(r'<[^>]+>', '', title)).strip()[:300],
                    "url": href, "content": snippet[:500],
                    "engine": "duckduckgo", "score": 0.0})
        if len(out) >= n:
            break
    return out


# ================================================================ Ollama rerank
def _embed_batch(texts, model=None):
    """Ollama /api/embed で複数テキストを1リクエストで埋め込む。失敗時 None。"""
    if not texts:
        return []
    model = model or CONFIG["rerank_model"]
    body = json.dumps({"model": model, "input": texts}).encode()
    req = urllib.request.Request(CONFIG["ollama_url"] + "/api/embed", data=body,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=max(CONFIG["timeout"], 30)) as r:
            return json.loads(r.read()).get("embeddings") or None
    except Exception:
        return None


def _cosine(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def rerank(query, hits, top_k=None, model=None):
    """ローカル LLM(Ollama)で意味的に並べ替え。query と全 hit を1バッチで埋め込む。
    埋め込み不達なら元順のまま返す。"""
    if not hits:
        return hits
    vecs = _embed_batch([query] + [f"{h.get('title','')} {h.get('content','')}".strip()
                                   for h in hits], model)
    if not vecs or len(vecs) != len(hits) + 1:
        return hits[:top_k] if top_k else hits
    qv = vecs[0]
    scored = []
    for h, rv in zip(hits, vecs[1:]):
        cos = _cosine(qv, rv)
        e = dict(h)
        e["rerank_score"] = round(cos, 4)
        scored.append((cos, e))
    scored.sort(key=lambda x: -x[0])
    out = [e for _, e in scored]
    return out[:top_k] if top_k else out


# ================================================================ fetch
# 組み込み WebFetch(client側: domain_info 事前チェック → GET → /v1/messages で要約)の
# 置き換え。こちらは要約せず素の本文/テキストを返す(要約はモデル自身がやる)。
# render=True で cloakbrowser(headless Chromium)経由=JS 実行後 DOM / anti-bot 越え。
def fetch_url(url, render=False, wait_ms=6000):
    """(status, content_type, html) を返す。status は render 時 None。"""
    if render:
        return None, "text/html", _cloak_fetch(url, wait_ms)
    req = urllib.request.Request(url, headers={"User-Agent": CONFIG["user_agent"]})
    try:
        with urllib.request.urlopen(req, timeout=CONFIG["timeout"]) as r:
            raw, ct, status = r.read(), r.headers.get("Content-Type", ""), r.status
    except urllib.error.HTTPError as e:                      # 4xx/5xx も本文を返す
        raw, ct, status = e.read(), e.headers.get("Content-Type", ""), e.code
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    m = re.search(r'charset=([\w-]+)', ct)
    return status, ct, raw.decode(m.group(1) if m else "utf-8", "replace")


def _cloak_fetch(url, wait_ms):
    """cloakbrowser で navigation 後の page.content()(レンダリング済み DOM)を取る。"""
    tr = Path(CONFIG["cloakbrowser_trace"])
    if not tr.is_file():
        raise RuntimeError(f"cloakbrowser trace.mjs not found at {tr}")
    out_dir = Path(tempfile.mkdtemp(prefix="wf-browser-"))
    try:
        script = out_dir / "_dump.mjs"
        script.write_text("export default async ({page, outDir}) => {\n"
                          "  const fs = await import('fs');\n"
                          "  fs.writeFileSync(outDir + '/page.html', await page.content());\n"
                          "};\n")
        cmd = ["node", str(tr), url, "--out", str(out_dir), "--until", "networkidle",
               "--wait", str(wait_ms), "--script", str(script)]
        r = subprocess.run(cmd, capture_output=True, text=True,
                           timeout=(wait_ms / 1000) + 60)
        page = out_dir / "page.html"
        if not page.is_file():
            raise RuntimeError(f"cloak fetch produced no page (exit {r.returncode}): "
                               f"{r.stderr[:300]}")
        return page.read_text(errors="replace")
    finally:
        shutil.rmtree(out_dir, ignore_errors=True)


def html_to_text(html_doc):
    """可読テキストに落とす。script/style 除去 → ブロックを改行 → タグ剥がし → 空白圧縮。"""
    s = re.sub(r'(?is)<(script|style|noscript|template|svg)[^>]*>.*?</\1>', ' ', html_doc)
    s = re.sub(r'(?is)<br\s*/?>', '\n', s)
    s = re.sub(r'(?is)</(p|div|h[1-6]|li|tr|section|article|header|footer)>', '\n', s)
    s = re.sub(r'(?s)<[^>]+>', ' ', s)
    s = unescape(s)
    s = re.sub(r'[ \t]+', ' ', s)
    s = re.sub(r'\n[ \t]*\n[ \t]*\n+', '\n\n', s)
    return s.strip()


def reader_markdown(html_doc, base=""):
    """Readability+Turndown(node, browser 不要)で本文を Markdown 抽出。
    抽出器が無い/失敗したら "" を返す(呼び出し側がフォールバック)。"""
    mjs = Path(CONFIG.get("reader_mjs", "")).expanduser()
    if not mjs.is_file():
        return ""
    try:
        r = subprocess.run(["node", str(mjs), base], input=html_doc,
                           capture_output=True, text=True, timeout=30)
        if r.returncode != 0 or not r.stdout:
            return ""
        d = json.loads(r.stdout)
        return d.get("markdown", "") if d.get("ok") else ""
    except Exception:
        return ""



def html_title(html_doc):
    m = re.search(r'(?is)<title[^>]*>(.*?)</title>', html_doc)
    return unescape(re.sub(r'\s+', ' ', m.group(1)).strip()) if m else ""


def html_links(html_doc, base):
    out, seen = [], set()
    for m in re.finditer(r'(?is)<a\s[^>]*?href="([^"]+)"[^>]*>(.*?)</a>', html_doc):
        href = urllib.parse.urljoin(base, unescape(m.group(1).strip()))
        if not href.startswith(("http://", "https://")) or href in seen:
            continue
        seen.add(href)
        text = unescape(re.sub(r'<[^>]+>', '', m.group(2))).strip()
        out.append({"text": text, "url": href})
    return out


# ================================================================ 特殊クエリ（期間・言語）
# クエリ内の `since:30d` `until:2025-06-30` `lang:ja` と、CLI の --since/--until/--lang/--time を同じ扱いにする。
# site: / filetype: / "phrase" / -word は検索エンジン側が解釈するのでそのまま残す。
import datetime as _dt

_OPKEYS = ("lang", "since", "until", "stars", "sort", "owner", "user", "org")
_REL_DAYS = {"d": 1, "w": 7, "m": 30, "y": 365}
_TIME_DAYS = {"day": "1d", "week": "7d", "month": "30d", "year": "365d"}


def parse_date(v):
    """YYYY-MM-DD | Nd/Nw/Nm/Ny（今日から遡る） -> date"""
    v = str(v).strip().lower()
    m = re.fullmatch(r"(\d+)([dwmy])", v)
    if m:
        return _dt.date.today() - _dt.timedelta(days=int(m.group(1)) * _REL_DAYS[m.group(2)])
    return _dt.date.fromisoformat(v)


def web_query(raw, a):
    """raw から lang:/since:/until: 等を抜く -> (検索語, {lang, since, until})。CLI オプションが優先。"""
    o = {"lang": getattr(a, "lang", None), "since": getattr(a, "since", None),
         "until": getattr(a, "until", None)}
    t = getattr(a, "time", "")
    if t and not o["since"]:
        o["since"] = _TIME_DAYS[t]
    keep = []
    for tok in re.findall(r'-?"[^"]+"|\S+', raw):
        m = re.fullmatch(r"(\w+):(.+)", tok)
        if m and m.group(1).lower() in _OPKEYS:
            k = m.group(1).lower()
            if k in o and not o[k]:
                o[k] = m.group(2).strip('"')
            continue  # stars/sort/owner は Web 検索では使わない（捨てる）
        keep.append(tok)
    o["since"] = parse_date(o["since"]) if o["since"] else None
    o["until"] = parse_date(o["until"]) if o["until"] else None
    return " ".join(keep), o


def time_range_for(since):
    """since を覆う SearXNG の time_range（day/week/month/year）。1 年超は指定なし。"""
    if not since:
        return ""
    d = (_dt.date.today() - since).days
    return "day" if d <= 1 else "week" if d <= 7 else "month" if d <= 31 else "year" if d <= 366 else ""


def date_filter(hits, o):
    """since/until で絞る。日付の無い結果は残す。"""
    if not (o["since"] or o["until"]):
        return hits
    out = []
    for h in hits:
        try:
            d = _dt.date.fromisoformat((h.get("date") or "")[:10])
        except ValueError:
            out.append(h)
            continue
        if (o["since"] and d < o["since"]) or (o["until"] and d > o["until"]):
            continue
        out.append(h)
    return out
