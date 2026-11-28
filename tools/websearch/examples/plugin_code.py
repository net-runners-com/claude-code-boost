"""ソース/ライブラリ/セキュリティ検索の addon。~/.config/websearch/plugins/ に置くと `websearch code <q>` が生える。

  websearch code "http client"                       # 全ホスト横断（ホストごとに n 件）
  websearch code "http client" --hosts forge,npm     # グループ(forge/pkg/vuln/research)・ホスト個別

特殊クエリ（クエリ内でも、同名の CLI オプションでも指定できる）:
  lang:python            言語             --lang python
  since:2025-01-01       この日以降       --since 2025-01-01 | 30d | 2w | 6m | 1y   （--time day|week|month|year も可）
  until:2025-06-30       この日まで       --until ...
  stars:>100             スター/いいね数  --stars 100
  owner:torvalds         ユーザー/組織    --owner torvalds
  sort:recent|stars      並び順           --sort recent|stars
  "exact phrase"         フレーズ一致（結果の title/content/url に含まれるものだけ）
  -word                  除外語（同上）
例: websearch code 'parser lang:rust since:6m stars:>50 -deprecated "zero copy"' --hosts github,crates

検索エンジンは使わず、各ホストの公開 API / 検索ページを直接叩く。ホストが対応しない条件は stderr に出して無視する
（日付は、日付つきで返るホストでは取得後に絞る）。検索するだけ。取得・実行はしない（中身は `webfetch`）。
"""
import datetime
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

UA = "websearch-code/1.0 (+source search addon)"

# name: (group, host)  ※ 全て BACKENDS に実装あり。増やすときは HOSTS と BACKENDS を揃える
HOSTS = {
    "github": ("forge", "github.com"), "sourceforge": ("forge", "sourceforge.net"),
    "gitea": ("forge", "gitea.com"), "gitlab": ("forge", "gitlab.com"),
    "npm": ("pkg", "npmjs.com"), "crates": ("pkg", "crates.io"),
    "rubygems": ("pkg", "rubygems.org"), "packagist": ("pkg", "packagist.org"),
    "nuget": ("pkg", "nuget.org"), "huggingface": ("pkg", "huggingface.co"),
    "nvd": ("vuln", "nvd.nist.gov"),
    "arxiv": ("research", "arxiv.org"),
}
GROUPS = {g for g, _ in HOSTS.values()}


_CACHE_DIR = os.path.join(os.environ.get("XDG_CACHE_HOME", os.path.expanduser("~/.cache")), "websearch-code")
_CACHE_TTL = 600        # 秒。同じ URL の再取得を避ける
_MIN_GAP = 1.0          # 秒。同一ホストへの連続リクエストの最小間隔
_last = {}


def _get(url, accept="application/json", timeout=20, retries=3):
    import hashlib
    import random
    import time
    key = os.path.join(_CACHE_DIR, hashlib.sha1(url.encode()).hexdigest())
    try:
        if time.time() - os.path.getmtime(key) < _CACHE_TTL:
            return open(key, encoding="utf-8").read()
    except OSError:
        pass
    headers = {"User-Agent": UA, "Accept": accept}
    tok = os.environ.get("GITHUB_TOKEN")
    if tok and "api.github.com" in url:
        headers["Authorization"] = f"Bearer {tok}"
    host = urllib.parse.urlparse(url).netloc
    for attempt in range(retries + 1):
        wait = _MIN_GAP - (time.time() - _last.get(host, 0))
        if wait > 0:
            time.sleep(wait)
        _last[host] = time.time()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout) as r:
                body = r.read().decode("utf-8", "replace")
            break
        except urllib.error.HTTPError as e:
            if e.code not in (429, 502, 503) or attempt == retries:
                raise
            ra = e.headers.get("Retry-After", "")
            delay = float(ra) if ra.isdigit() else (2 ** attempt)  # 指定があれば従い、無ければ指数バックオフ
            time.sleep(min(delay, 30) + random.uniform(0, 0.5))
    try:
        os.makedirs(_CACHE_DIR, exist_ok=True)
        open(key, "w", encoding="utf-8").write(body)
    except OSError:
        pass
    return body


def _json(url):
    return json.loads(_get(url))


def _q(s):
    return urllib.parse.quote(s)


def _hit(title, url, content="", date="", stars=None):
    return {"title": title, "url": url, "content": (content or "")[:300], "date": (date or "")[:10],
            "stars": stars}


# ---- 特殊クエリの解析 --------------------------------------------------------
_KEYS = {"lang": "lang", "since": "since", "until": "until", "stars": "stars", "sort": "sort",
         "owner": "owner", "user": "owner", "org": "owner"}
_REL = {"d": 1, "w": 7, "m": 30, "y": 365}
_TIME = {"day": "1d", "week": "7d", "month": "30d", "year": "365d"}


def _date(v):
    """YYYY-MM-DD | Nd/Nw/Nm/Ny（今日から遡る） -> date"""
    v = str(v).strip().lower()
    m = re.fullmatch(r"(\d+)([dwmy])", v)
    if m:
        return datetime.date.today() - datetime.timedelta(days=int(m.group(1)) * _REL[m.group(2)])
    return datetime.date.fromisoformat(v)


def parse_query(raw, a):
    """raw から特殊条件を抜き、(検索語, 条件 dict, フレーズ, 除外語) を返す。CLI オプションが先、クエリ内が補完。"""
    o = {"lang": a.lang, "since": a.since, "until": a.until, "stars": a.stars,
         "sort": a.sort, "owner": a.owner}
    if a.time and not o["since"]:
        o["since"] = _TIME[a.time]
    words, phrases, excl = [], [], []
    for tok in re.findall(r'-?"[^"]+"|\S+', raw):
        neg = tok.startswith("-") and len(tok) > 1
        t = tok[1:] if neg else tok
        m = re.fullmatch(r"(\w+):(.+)", t)
        if not neg and m and m.group(1).lower() in _KEYS:
            k = _KEYS[m.group(1).lower()]
            o[k] = o[k] or m.group(2).strip('"')
        elif t.startswith('"'):
            (excl if neg else phrases).append(t.strip('"').lower())
            if not neg:
                words.append(t.strip('"'))
        elif neg:
            excl.append(t.lower())
        else:
            words.append(t)
    o["since"] = _date(o["since"]) if o["since"] else None
    o["until"] = _date(o["until"]) if o["until"] else None
    o["stars"] = int(re.sub(r"[^0-9]", "", str(o["stars"]))) if o["stars"] else None
    return " ".join(words), o, phrases, excl


def _post_filter(hits, o, phrases, excl):
    out = []
    for h in hits:
        d = h.get("date")
        if d:  # 日付が分かるものだけ絞る（不明なものは残す）
            try:
                dd = datetime.date.fromisoformat(d)
                if (o["since"] and dd < o["since"]) or (o["until"] and dd > o["until"]):
                    continue
            except ValueError:
                pass
        if o["stars"] and h.get("stars") is not None and h["stars"] < o["stars"]:
            continue
        text = " ".join(str(h.get(k) or "") for k in ("title", "content", "url")).lower()
        if any(p not in text for p in phrases) or any(x in text for x in excl):
            continue
        out.append(h)
    return out


# ---- backends: fn(terms, n, o) -> [hit]  ------------------------------------
def b_github(q, n, o):
    qq = q
    if o["lang"]:
        qq += f" language:{o['lang']}"
    if o["owner"]:
        qq += f" user:{o['owner']}"
    if o["stars"]:
        qq += f" stars:>={o['stars']}"
    if o["since"] or o["until"]:
        qq += f" pushed:{o['since'] or '*'}..{o['until'] or '*'}"
    srt = {"recent": "&sort=updated&order=desc", "stars": "&sort=stars&order=desc"}.get(o["sort"], "")
    d = _json(f"https://api.github.com/search/repositories?q={_q(qq)}&per_page={n}{srt}")
    return [_hit(i["full_name"], i["html_url"], i.get("description"), i.get("pushed_at"),
                 i.get("stargazers_count")) for i in d.get("items", [])]


def _gitea(base):
    def f(q, n, o):
        srt = {"recent": "&sort=updated&order=desc", "stars": "&sort=stars&order=desc"}.get(o["sort"], "")
        own = f"&owner={_q(o['owner'])}" if o["owner"] else ""
        def run(text):
            return _json(f"{base}/api/v1/repos/search?q={_q(text)}&limit={max(n, 20)}{srt}{own}").get("data", [])
        d = run(q)
        if not d and " " in q.strip():  # Gitea はフレーズ一致なので、空なら最長の語で引き直す
            d = run(max(q.split(), key=len))
        return [_hit(i["full_name"], i["html_url"], i.get("description"), i.get("updated_at"),
                     i.get("stars_count")) for i in d]
    return f


def b_gitlab(q, n, o):
    p = f"search={_q(q)}&per_page={max(n, 20)}"
    p += "&order_by=" + {"recent": "last_activity_at"}.get(o["sort"], "star_count")
    if o["since"]:
        p += f"&last_activity_after={o['since']}T00:00:00Z"
    if o["until"]:
        p += f"&last_activity_before={o['until']}T23:59:59Z"
    d = _json(f"https://gitlab.com/api/v4/projects?{p}")
    return [_hit(i["path_with_namespace"], i["web_url"], i.get("description"), i.get("last_activity_at"),
                 i.get("star_count")) for i in d]


def b_sourceforge(q, n, o):
    html = _get(f"https://sourceforge.net/directory/?q={_q(q)}", accept="text/html")
    seen, out = set(), []
    for m in re.finditer(r'href="/projects/([A-Za-z0-9._-]+)/"', html):
        name = m.group(1)
        if name not in seen:
            seen.add(name)
            out.append(_hit(name, f"https://sourceforge.net/projects/{name}/"))
    return out


def b_npm(q, n, o):
    qq = q + (f" maintainer:{o['owner']}" if o["owner"] else "")
    d = _json(f"https://registry.npmjs.org/-/v1/search?text={_q(qq)}&size={max(n, 20)}")
    return [_hit(x["package"]["name"], f"https://www.npmjs.com/package/{x['package']['name']}",
                 x["package"].get("description"), x["package"].get("date")) for x in d.get("objects", [])]


def b_crates(q, n, o):
    srt = {"recent": "&sort=recent-updates", "stars": "&sort=downloads"}.get(o["sort"], "")
    d = _json(f"https://crates.io/api/v1/crates?q={_q(q)}&per_page={max(n, 20)}{srt}")
    return [_hit(c["id"], f"https://crates.io/crates/{c['id']}", c.get("description"), c.get("updated_at"))
            for c in d.get("crates", [])]


def b_packagist(q, n, o):
    d = _json(f"https://packagist.org/search.json?q={_q(q)}&per_page={n}")
    return [_hit(r["name"], r["url"], r.get("description")) for r in d.get("results", [])]


def b_rubygems(q, n, o):
    d = _json(f"https://rubygems.org/api/v1/search.json?query={_q(q)}")
    return [_hit(g["name"], g["project_uri"], g.get("info")) for g in d]


def b_nuget(q, n, o):
    d = _json(f"https://azuresearch-usnc.nuget.org/query?q={_q(q)}&take={n}")
    return [_hit(x["id"], f"https://www.nuget.org/packages/{x['id']}", x.get("description"))
            for x in d.get("data", [])]


def b_huggingface(q, n, o):
    srt = {"recent": "&sort=lastModified&direction=-1", "stars": "&sort=likes&direction=-1"}.get(o["sort"], "")
    au = f"&author={_q(o['owner'])}" if o["owner"] else ""
    d = _json(f"https://huggingface.co/api/models?search={_q(q)}&limit={max(n, 20)}{srt}{au}")
    return [_hit(m["id"], f"https://huggingface.co/{m['id']}", "", m.get("lastModified"), m.get("likes"))
            for m in d]


def b_nvd(q, n, o):
    until = o["until"] or datetime.date.today()
    since = o["since"]
    p = f"keywordSearch={_q(q)}&resultsPerPage={n}"
    if since or o["until"]:
        since = since or (until - datetime.timedelta(days=120))
        if (until - since).days > 120:  # NVD API は公開日の範囲が最大 120 日
            print(f"code[nvd]: 期間が 120 日を超えるので since を {until - datetime.timedelta(days=120)} に狭めた",
                  file=sys.stderr)
            since = until - datetime.timedelta(days=120)
        p += f"&pubStartDate={since}T00:00:00.000&pubEndDate={until}T23:59:59.999"
    d = _json(f"https://services.nvd.nist.gov/rest/json/cves/2.0?{p}")
    out = []
    for v in d.get("vulnerabilities", []):
        c = v["cve"]
        desc = next((x["value"] for x in c.get("descriptions", []) if x.get("lang") == "en"), "")
        out.append(_hit(c["id"], f"https://nvd.nist.gov/vuln/detail/{c['id']}", desc, c.get("published")))
    return out


def b_arxiv(q, n, o):
    sq = " AND ".join(f"all:{w}" for w in q.split())  # 各語を AND（空白のままだと最初の語にしか all: が掛からない）
    if o["since"] or o["until"]:
        lo = (o["since"] or datetime.date(1991, 1, 1)).strftime("%Y%m%d") + "0000"
        hi = (o["until"] or datetime.date.today()).strftime("%Y%m%d") + "2359"
        sq += f" AND submittedDate:[{lo} TO {hi}]"
    srt = "&sortBy=submittedDate&sortOrder=descending" if o["sort"] == "recent" else ""
    xml = _get(f"http://export.arxiv.org/api/query?search_query={_q(sq)}&max_results={n}{srt}",
               accept="application/atom+xml")
    out = []
    for e in re.findall(r"<entry>(.*?)</entry>", xml, re.S):
        t = re.search(r"<title>(.*?)</title>", e, re.S)
        u = re.search(r"<id>(.*?)</id>", e, re.S)
        s_ = re.search(r"<summary>(.*?)</summary>", e, re.S)
        pub = re.search(r"<published>(.*?)</published>", e, re.S)
        if t and u:
            out.append(_hit(" ".join(t.group(1).split()), u.group(1).strip(),
                            " ".join(s_.group(1).split()) if s_ else "", pub.group(1) if pub else ""))
    return out


BACKENDS = {
    "github": b_github, "gitea": _gitea("https://gitea.com"), "gitlab": b_gitlab, "sourceforge": b_sourceforge,
    "npm": b_npm, "crates": b_crates, "packagist": b_packagist, "rubygems": b_rubygems,
    "nuget": b_nuget, "huggingface": b_huggingface, "nvd": b_nvd, "arxiv": b_arxiv,
}
# ホストが「検索側で」解釈する条件（これ以外は無視される。日付は日付つきで返るホストのみ取得後に絞る）
SUPPORT = {
    "github": {"lang", "owner", "stars", "since", "until", "sort"},
    "gitea": {"owner", "sort", "since", "until", "stars"},
    "gitlab": {"since", "until", "sort", "stars"},
    "sourceforge": set(), "packagist": set(), "rubygems": set(), "nuget": set(),
    "npm": {"owner", "since", "until"},
    "crates": {"sort", "since", "until"},
    "huggingface": {"owner", "sort", "stars", "since", "until"},
    "nvd": {"since", "until"},
    "arxiv": {"since", "until", "sort"},
}


def _select(spec):
    if not spec or spec == "all":
        return list(BACKENDS)
    names = []
    for tok in (t.strip() for t in spec.split(",") if t.strip()):
        if tok in GROUPS:
            names += [k for k, (g, _) in HOSTS.items() if g == tok]
        elif tok in HOSTS:
            names.append(tok)
        else:
            raise SystemExit(f"code: 不明なホスト/グループ '{tok}'（{', '.join(sorted(GROUPS | set(HOSTS)))}）")
    return list(dict.fromkeys(names))


def register(reg):
    def h_code(a, core):
        n = a.max or core.CONFIG["max_results"]
        terms, o, phrases, excl = parse_query(a.query, a)
        if not terms:
            raise SystemExit("code: 検索語が空（条件だけでは検索できない）")
        out = []
        for name in _select(a.hosts):
            ignored = [k for k in ("lang", "owner", "stars", "since", "until", "sort")
                       if o[k] and k not in SUPPORT[name]]
            if ignored:
                print(f"code[{name}]: 未対応の条件を無視: {', '.join(ignored)}", file=sys.stderr)
            try:
                hits = BACKENDS[name](terms, n, o)
            except Exception as e:  # 1 ホストの失敗で全体を落とさない
                print(f"code[{name}]: {type(e).__name__}: {e}", file=sys.stderr)
                continue
            hits = _post_filter(hits, {**o, "stars": o["stars"] if "stars" in SUPPORT[name] else None},
                                phrases, excl)
            for h in hits[:n]:
                h["engine"] = name
                out.append(h)
        return out

    reg.command("code", h_code, help="source/library/security search via each host's own API; "
                "supports lang:/since:/until:/stars:/owner:/sort:, \"phrase\", -exclude",
                positionals=[("query", {})],
                options=[("--hosts", {"help": "all | forge,pkg,vuln,research | github,npm,..."}),
                         ("--stars", {"help": "最小スター/いいね数"}),
                         ("--owner", {"help": "ユーザー/組織"}),
                         ("--sort", {"choices": ["recent", "stars"], "help": "並び順"})])
