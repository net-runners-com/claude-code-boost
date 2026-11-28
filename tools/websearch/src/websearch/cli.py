"""websearch CLI — SearXNG 集約検索を Bash から叩く実行層。

出力構造は呼び出し側が定義する:
  --format text|json|jsonl|csv   (既定 text)
  --fields title,url,content     出す/並べるキーを限定
  --template "{title}\\t{url}"   1件の構造を完全指定(Python format)
  -n/--max N                     件数(既定は config.json max_results)
  --time day|week|month|year     期間

組み込みコマンド: search / meta / image と OSINT(dork/github/wayback/linkedin/
breach/pastebin/filetype)。追加コマンドは ~/.config/websearch/plugins/*.py で拡張可。
設定は config モジュール経由(config.json / 環境変数)。
"""
import argparse
import csv
import importlib.util
import io
import json
import os
import sys
from pathlib import Path

from . import core, readability
from .config import CONFIG, config_home


def _csv_list(s):
    return [x.strip() for x in s.split(",") if x.strip()]


def _n(a):
    return a.max or CONFIG["max_results"]


# -------------------------------------------------- 組み込みハンドラ (a, core) -> hits
def _dork(query, n):
    return core.search_searxng(query, n, engines=["google", "bing", "duckduckgo"])


def h_search(a, core):
    q, o = core.web_query(a.query, a)
    kw = {}
    if a.engines:
        kw["engines"] = _csv_list(a.engines)
    if a.categories:
        kw["categories"] = _csv_list(a.categories)
    tr = core.time_range_for(o["since"])
    if tr:
        kw["time_range"] = tr
    if o["lang"]:
        kw["language"] = o["lang"]
    return core.date_filter(core.search_searxng(q, _n(a), **kw), o)


def h_meta(a, core):
    q, o = core.web_query(a.query, a)
    return core.date_filter(core.meta_search(q, _n(a), time_range=core.time_range_for(o["since"]),
                                             language=o["lang"] or ""), o)


def h_image(a, core):
    return core.searxng_images(a.query, _n(a), time_range=a.time)


def h_dork(a, core):
    q, o = core.web_query(a.query, a)
    return core.date_filter(core.search_searxng(q, _n(a), engines=["google", "bing", "duckduckgo"],
                                                time_range=core.time_range_for(o["since"]),
                                                language=o["lang"] or ""), o)


def h_github(a, core):
    return core.search_searxng(a.query, _n(a), engines=["github"], categories=["it"])


def h_ddg(a, core):
    q, o = core.web_query(a.query, a)
    tl = {"day": "d", "week": "w", "month": "m", "year": "y"}.get(core.time_range_for(o["since"]), "")
    return core.date_filter(core.search_ddg(q, _n(a), timelimit=tl), o)


def h_wayback(a, core):
    return core.search_searxng(f"site:web.archive.org {a.target}", _n(a),
                               engines=["google", "bing"])


def h_linkedin(a, core):
    return _dork(f'site:linkedin.com/in "{a.domain}"', _n(a))


def h_breach(a, core):
    return _dork(f'"{a.domain}" (haveibeenpwned OR dehashed OR leakix OR intelx)', _n(a))


def h_pastebin(a, core):
    return _dork(f'site:pastebin.com OR site:ghostbin.com OR site:paste.ee "{a.domain}"', _n(a))


def h_filetype(a, core):
    exts = _csv_list(a.ext) if a.ext else \
        ["pdf", "doc", "docx", "xls", "xlsx", "sql", "env", "config", "log"]
    types = " OR ".join(f"filetype:{e}" for e in exts)
    return _dork(f'({types}) "{a.domain}"', _n(a))


# -------------------------------------------------- fetch(組み込み WebFetch 置き換え)
# raw=True: 整形済み文字列を返す。--format text|html|json|links。--render で cloak。
FETCH_OPTIONS = [
    ("--render", {"action": "store_true", "help": "cloakbrowser headless で JS 実行後 DOM を取る"}),
    ("--format", {"choices": ["markdown", "text", "html", "json", "links"],
                  "default": "markdown"}),
    ("--max-chars", {"type": int, "default": 0, "help": "本文を N 文字で切る(0=無制限)"}),
    ("--wait", {"type": int, "default": 6000, "help": "--render 時の待ち(ms)"}),
]


def _readable(doc, url):
    """Readability.js(node, browser不要)→ pure-Python readability → プレーンの順でフォールバック。"""
    md = core.reader_markdown(doc, base=url)          # 実エンジン(Readability+Turndown)
    if md:
        return md
    md = readability.extract_markdown(doc, base=url)  # stdlib の本文抽出(スコアリング)
    return md or core.html_to_text(doc)               # 最終: プレーンテキスト


def h_fetch(a, core):
    status, ct, doc = core.fetch_url(a.url, render=bool(a.render), wait_ms=a.wait or 6000)
    if a.format == "html":
        return doc if not a.max_chars else doc[:a.max_chars]
    if a.format == "links":
        links = core.html_links(doc, a.url)
        return "\n".join(f"{x['text']}\t{x['url']}" for x in links) or "No links."
    if a.format == "text":
        body = core.html_to_text(doc)
    else:  # markdown(既定): リーダービュー抽出
        body = _readable(doc, a.url)
    if a.max_chars:
        body = body[:a.max_chars]
    if a.format == "json":
        return json.dumps({"url": a.url, "status": status, "content_type": ct,
                           "title": core.html_title(doc), "chars": len(body),
                           "markdown": body}, ensure_ascii=False, indent=2)
    title = core.html_title(doc)
    head = f"# {title}\n{a.url}\n\n" if title else f"{a.url}\n\n"
    return head + body


# -------------------------------------------------- コマンド登録
class Registry:
    """組み込み・プラグイン共通のサブコマンド登録。
    handler(args, core) -> list[hits]。positionals/options は argparse の (name, kwargs)。"""

    def __init__(self):
        self.cmds = {}

    def command(self, name, handler, help="", positionals=(), options=(),
                use_common=True, raw=False):
        # use_common=False: 検索用の共通オプション(--format text|json|.. 等)を付けない
        # raw=True: handler は整形済み文字列を返し、emit() を通さずそのまま出力
        self.cmds[name] = {"handler": handler, "help": help,
                           "positionals": list(positionals), "options": list(options),
                           "use_common": use_common, "raw": raw}


def _register_builtins(reg):
    reg.command("search", h_search, help="general search",
                positionals=[("query", {})],
                options=[("--engines", {"help": "e.g. google,bing,github"}),
                         ("--categories", {"help": "e.g. news,it,science"})])
    reg.command("meta", h_meta, help="meta-search across engines + dedupe",
                positionals=[("query", {})])
    reg.command("image", h_image, help="image search", positionals=[("query", {})])
    reg.command("dork", h_dork, help="google+bing+ddg dork", positionals=[("query", {})])
    reg.command("github", h_github, help="GitHub code search", positionals=[("query", {})])
    reg.command("ddg", h_ddg, help="DuckDuckGo (direct HTTP, no browser; ~1s)",
                positionals=[("query", {})])
    reg.command("wayback", h_wayback, help="web.archive.org", positionals=[("target", {})])
    reg.command("linkedin", h_linkedin, help="LinkedIn employee dork",
                positionals=[("domain", {})])
    reg.command("breach", h_breach, help="breach-aggregator mentions",
                positionals=[("domain", {})])
    reg.command("pastebin", h_pastebin, help="pastebin leaks", positionals=[("domain", {})])
    reg.command("filetype", h_filetype, help="leaked documents",
                positionals=[("domain", {})], options=[("--ext", {"help": "pdf,sql,env"})])
    reg.command("fetch", h_fetch, help="fetch a URL (built-in WebFetch replacement)",
                positionals=[("url", {})], options=FETCH_OPTIONS,
                use_common=False, raw=True)


def _plugin_dirs():
    dirs = [config_home() / "plugins"]
    for d in (os.environ.get("WEBSEARCH_PLUGIN_PATH") or "").split(":"):
        if d.strip():
            dirs.append(Path(d.strip()).expanduser())
    return [d for d in dirs if d.is_dir()]


def _load_plugins(reg):
    """外部 *.py の register(reg) を呼ぶ。失敗しても CLI は止めない。"""
    for d in _plugin_dirs():
        for path in sorted(d.glob("*.py")):
            if path.stem.startswith("_"):
                continue
            try:
                spec = importlib.util.spec_from_file_location(f"ws_plugin_{path.stem}", path)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                mod.register(reg)
            except Exception as e:
                sys.stderr.write(f"[websearch] plugin {path.name} load failed: {e}\n")


# -------------------------------------------------- 出力(呼び出し側が構造を定義)
def _project(hits, fields):
    if not fields:
        return hits
    return [{k: h.get(k, "") for k in fields} for h in hits]


def emit(hits, fmt, fields, template):
    fields = _csv_list(fields) if fields else None
    if template:
        for h in hits:
            try:
                print(template.format(**h))
            except KeyError as e:
                print(f"# template key missing: {e}", file=sys.stderr)
        return
    if fmt == "json":
        print(json.dumps(_project(hits, fields), ensure_ascii=False, indent=2))
    elif fmt == "jsonl":
        for h in _project(hits, fields):
            print(json.dumps(h, ensure_ascii=False))
    elif fmt == "csv":
        rows = _project(hits, fields)
        cols = fields or (list(rows[0].keys()) if rows else [])
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)
        sys.stdout.write(buf.getvalue())
    else:  # text
        if not hits:
            print("No results.")
            return
        for i, h in enumerate(hits, 1):
            if fields:
                print(" | ".join(str(h.get(k, "")) for k in fields))
            else:
                tag = f" [{h['engine']}]" if h.get("engine") else ""
                img = f"\n   img: {h['img_src']}" if h.get("img_src") else ""
                print(f"{i}. {h.get('title','')}{tag}\n   {h.get('url','')}{img}")
                if h.get("content"):
                    print(f"   {h['content']}")


# -------------------------------------------------- パーサ構築
def build_parser(reg):
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--format", choices=["text", "json", "jsonl", "csv"], default="text")
    common.add_argument("--fields", help="comma list to project/order, e.g. title,url,content")
    common.add_argument("--template", help="per-hit Python format, e.g. '{title}\\t{url}'")
    common.add_argument("-n", "--max", type=int, default=None,
                        help="result count (default from config max_results)")
    common.add_argument("--time", choices=["day", "week", "month", "year"], default="")
    common.add_argument("--since", help="この日以降: YYYY-MM-DD | 30d | 2w | 6m | 1y（クエリ内 since: でも可）")
    common.add_argument("--until", help="この日まで: YYYY-MM-DD | 30d ...（クエリ内 until: でも可）")
    common.add_argument("--lang", help="言語（SearXNG の language / code コマンドでは言語フィルタ）")
    common.add_argument("--rerank", action="store_true", default=None,
                        help="local LLM (Ollama) semantic rerank of results")

    p = argparse.ArgumentParser(prog="websearch", parents=[common],
                                description="operator-controlled web search (SearXNG)")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name, spec in reg.cmds.items():
        parents = [common] if spec["use_common"] else []
        sp = sub.add_parser(name, parents=parents, help=spec["help"])
        for pname, kw in spec["positionals"]:
            sp.add_argument(pname, **kw)
        for oname, kw in spec["options"]:
            sp.add_argument(oname, **kw)
    return p


def main(argv=None):
    reg = Registry()
    _register_builtins(reg)
    _load_plugins(reg)
    a = build_parser(reg).parse_args(argv)
    # 無い属性は None 埋め(ハンドラが getattr せず a.x で読めるように)
    for attr in ("engines", "categories", "ext", "query", "target", "domain",
                 "url", "render", "max_chars", "wait"):
        if not hasattr(a, attr):
            setattr(a, attr, None)
    spec = reg.cmds[a.cmd]
    try:
        res = spec["handler"](a, core)
    except Exception as e:
        print(f"{a.cmd} failed: {type(e).__name__}: {e}", file=sys.stderr)
        return 2
    if spec["raw"]:                    # fetch 等: handler が整形済み文字列を返す
        print(res)
    else:
        do_rerank = a.rerank if a.rerank is not None else CONFIG["rerank"]
        if do_rerank:
            q = a.query or a.target or a.domain or ""
            res = core.rerank(q, res)
        emit(res, a.format, a.fields, a.template)
    return 0


def fetch_main(argv=None):
    """`webfetch <url>` ドロップイン(組み込み WebFetch 置き換えの単独コマンド)。"""
    p = argparse.ArgumentParser(prog="webfetch",
                                description="fetch a URL (built-in WebFetch replacement)")
    p.add_argument("url")
    for oname, kw in FETCH_OPTIONS:
        p.add_argument(oname, **kw)
    a = p.parse_args(argv)
    try:
        print(h_fetch(a, core))
    except Exception as e:
        print(f"fetch failed: {type(e).__name__}: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
