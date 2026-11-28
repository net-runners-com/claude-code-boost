#!/usr/bin/env python3
"""osint の回帰テスト（録画・再生方式）。リファクタで挙動が変わっていないことを確かめる。

  record: 実環境で全種別を走らせ、ネットワーク / 外部コマンド / DNS / 時刻を録画して出力を保存
  check : 録画だけを再生して plugin_osint.py を走らせ、保存した出力と完全一致するか比べる（ネットワーク不要）

録画は個人の応答を含み得るので ~/.cache/websearch-osint-golden/ に置く（リポジトリには入れない）。
使い方（websearch の venv の python で）:
  ~/.local/share/uv/tools/websearch/bin/python tools/websearch/tests/osint_golden.py record
  ~/.local/share/uv/tools/websearch/bin/python tools/websearch/tests/osint_golden.py check [--only kind,kind]
"""
import argparse
import base64
import importlib.util
import io
import json
import os
import pickle
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import types
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.join(HERE, "..", "examples", "plugin_osint.py")
STORE = os.path.expanduser("~/.cache/websearch-osint-golden")
FIX = os.path.join(STORE, "fixtures.pkl")
GOLD = os.path.join(STORE, "golden.json")
WORK = "/tmp/osint_golden_work"  # 固定パス（出力にパスが出る種別のため）
FROZEN = 1_793_000_000.0  # 時刻は固定（期限までの残り日数などを安定させる）
CONSENT = ["nobody@example.com", "testuser-xyz", "test person", "+14155552671", "example.com", "localhost"]
TMPROOT = re.compile(r"(/[^\s:]*?/tmp[a-z0-9_]{8})(?=/|:|$)")


# ---- 試験ケース -----------------------------------------------------------------------
def cases():
    proj = os.path.join(WORK, "proj")
    return [
        ("subdomains", "example.com"), ("dns", "example.com"), ("rdap", "example.com"), ("asn", "1.1.1.1"),
        ("wayback", "example.com"), ("urlscan", "example.com"), ("cert", "example.com"), ("expiry", "example.com"),
        ("ip", "1.1.1.1"), ("email", "nobody@example.com"), ("phone", "+14155552671"), ("name", "Test Person"),
        ("ghunt", "nobody@example.com"), ("sherlock", "testuser-xyz"), ("bgp", "AS13335"), ("rep", "1.1.1.1"),
        ("bucket", "osint-golden-nonexistent-xyz"), ("crypto", "1BvBMSEYstWetqTFn5Au4m4GFg7xJaNVN2"),
        ("ransom", "Example Corp"), ("mac", "00:1A:2B:3C:4D:5E"), ("pdns", "example.com"), ("rdns", "1.1.1.1"),
        ("hash", os.path.join(WORK, "file.txt")), ("pwpass", "-"), ("emails", "example.com"),
        ("scan", "localhost"), ("vuln", "http://localhost"), ("tech", "example.com"), ("secrets", proj),
        ("exif", os.path.join(WORK, "file.txt")), ("subfinder", "example.com"), ("typo", "example.com"),
        ("waf", "http://localhost"), ("cdn", "example.com"), ("observatory", "example.com"), ("ssllabs", "mozilla.org"),
        ("urls", "example.com"), ("shot", "https://example.com"), ("sast", proj), ("dsecrets", proj),
        ("zap", "http://localhost"), ("maigret", "testuser-xyz"), ("phoneinfoga", "+14155552671"),
        ("all", "example.com"),
        # 異常系（同意なし・不正入力）
        ("email", "stranger@example.org"), ("scan", "10.9.8.7"), ("waf", "http://not-consented.example.org"),
        ("dns", "not a domain"), ("sherlock", "x"), ("maigret", "bad user!"), ("hash", "zzz"), ("secrets", "/nonexistent/dir"),
    ]


def make_work():
    shutil.rmtree(WORK, ignore_errors=True)
    os.makedirs(os.path.join(WORK, "proj"))
    open(os.path.join(WORK, "file.txt"), "w").write("hello osint golden\n")
    open(os.path.join(WORK, "proj", "app.py"), "w").write(
        'import hashlib\ntoken = "ghp_' + "aB3dE5fG7hI9jK1lM3nO5pQ7rS9tU1vW3xY5" + '"\nhashlib.sha1(b"x")\n')
    open(os.path.join(WORK, "consent.txt"), "w").write("\n".join(CONSENT) + "\n")


# ---- 録画・再生 -----------------------------------------------------------------------
class Tape:
    def __init__(self, mode):
        self.mode = mode
        self.data = pickle.load(open(FIX, "rb")) if mode == "check" or (os.path.exists(FIX) and MERGE) else {}
        self.pos, self.fresh = {}, set()

    def call(self, key, real):
        if self.mode == "record":
            try:
                val = ("ok", real())
            except BaseException as e:  # noqa: BLE001  例外も録画する
                val = ("exc", e)
            if key not in self.fresh:  # --only の再録画は、今回呼ばれたキーだけ差し替える
                self.data[key], _ = [], self.fresh.add(key)
            self.data[key].append(val)
        else:
            seq = self.data.get(key)
            if not seq:
                raise KeyError(f"録画に無い呼び出し: {key[0]} {str(key[1:])[:200]}")
            i = self.pos.get(key, 0)
            self.pos[key] = i + 1
            val = seq[min(i, len(seq) - 1)]
        kind, v = val
        if kind == "exc":
            raise v
        return v

    def save(self):
        os.makedirs(STORE, exist_ok=True)
        pickle.dump(self.data, open(FIX, "wb"))


class FakeResp:
    def __init__(self, status, headers, body):
        self.status, self.headers, self._b = status, headers, body

    def read(self, n=-1):
        return self._b if n is None or n < 0 else self._b[:n]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def install(tape):
    real_urlopen, real_run, real_ghbn = urllib.request.urlopen, subprocess.run, socket.gethostbyname
    real_sleep = time.sleep

    def urlopen(req, timeout=None, **kw):
        r = req if isinstance(req, urllib.request.Request) else urllib.request.Request(req)
        key = ("http", r.get_method(), r.full_url, r.data)

        def go():
            try:
                with real_urlopen(req, timeout=timeout, **kw) as resp:
                    return ("resp", resp.status, dict(resp.headers), resp.read())
            except urllib.error.HTTPError as e:
                return ("http", e.code, dict(e.headers), e.read())

        k, code, hdrs, body = tape.call(key, go)
        if k == "http":
            import email.message
            m = email.message.Message()
            for a, b in hdrs.items():
                m[a] = b
            raise urllib.error.HTTPError(r.full_url, code, "", m, io.BytesIO(body))
        import email.message
        m = email.message.Message()
        for a, b in hdrs.items():
            m[a] = b
        return FakeResp(code, m, body)

    def norm(args):
        roots, out = [], []
        for a in args:
            s = str(a)
            for m in TMPROOT.finditer(s):
                if m.group(1) not in roots:
                    roots.append(m.group(1))
            out.append(s)
        for i, r in enumerate(roots):
            out = [s.replace(r, f"<T{i}>") for s in out]
        return tuple(out), roots

    def run(cmd, *a, **kw):
        allv, roots = norm(list(cmd) + [str(kw.get("cwd"))])  # cwd も tmp なら正規化する
        ncmd, ncwd = allv[:-1], allv[-1]
        key = ("run", ncmd, ncwd, kw.get("input"))

        def go():
            try:
                r = real_run(cmd, *a, **kw)
                files = {}
                for i, root in enumerate(roots):
                    for dp, _, fs in os.walk(root) if os.path.isdir(root) else []:
                        for f in fs:
                            p = os.path.join(dp, f)
                            files[(i, os.path.relpath(p, root))] = open(p, "rb").read()
                    if os.path.isfile(root):
                        files[(i, "")] = open(root, "rb").read()
                return ("done", r.returncode, r.stdout, r.stderr, files)
            except subprocess.TimeoutExpired as e:
                return ("timeout", e.cmd, e.timeout, e.stdout, e.stderr)
            except FileNotFoundError as e:
                return ("nofile", str(e))

        res = tape.call(key, go)
        if res[0] == "timeout":
            raise subprocess.TimeoutExpired(res[1], res[2], output=res[3], stderr=res[4])
        if res[0] == "nofile":
            raise FileNotFoundError(res[1])
        _, rc, out, err, files = res
        for (i, rel), data in files.items():  # ツールが tmp に書いたファイルを再現
            p = os.path.join(roots[i], rel) if rel else roots[i]
            os.makedirs(os.path.dirname(p), exist_ok=True)
            open(p, "wb").write(data)
        return subprocess.CompletedProcess(cmd, rc, out, err)

    def ghbn(host):
        return tape.call(("dns", host), lambda: real_ghbn(host))

    urllib.request.urlopen = urlopen
    subprocess.run = run
    socket.gethostbyname = ghbn
    time.time = lambda: FROZEN
    if tape.mode == "check":
        time.sleep = lambda s: None
    return real_sleep


# ---- 実行 -----------------------------------------------------------------------------
def load_plugin(tape):
    real_expand = os.path.expanduser
    os.path.expanduser = lambda p: os.path.join(WORK, "consent.txt") if p.endswith("osint-consent.txt") else real_expand(p)
    cache = tempfile.mkdtemp(prefix="osint-golden-cache-")
    old = os.environ.get("XDG_CACHE_HOME")
    os.environ["XDG_CACHE_HOME"] = cache  # _get のディスクキャッシュを空にして毎回 urlopen を通す
    spec = importlib.util.spec_from_file_location("plugin_osint_under_test", os.path.abspath(PLUGIN))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    if old is None:
        os.environ.pop("XDG_CACHE_HOME")
    else:
        os.environ["XDG_CACHE_HOME"] = old
    return mod


def run_case(mod, core, kind, target):
    a = types.SimpleNamespace(kind=kind, target=target, max=None, since=None, until=None, time=None, lang=None, format="json")
    reg = types.SimpleNamespace(handlers={})
    reg.command = lambda name, fn, **kw: reg.handlers.__setitem__(name, fn)
    mod.register(reg)
    sys.stdin = io.StringIO("correct horse battery staple\n")
    try:
        return {"ok": reg.handlers["osint"](a, core)}
    except SystemExit as e:
        return {"exit": str(e.code)}
    except Exception as e:  # noqa: BLE001
        return {"error": f"{type(e).__name__}: {e}"}
    finally:
        sys.stdin = sys.__stdin__


MERGE = False


def main():
    global MERGE
    if os.environ.get("PYTHONHASHSEED") != "0":  # set の走査順に依存する出力を安定させる
        os.environ["PYTHONHASHSEED"] = "0"
        os.execv(sys.executable, [sys.executable, *sys.argv])
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["record", "check"])
    ap.add_argument("--only", default="")
    args = ap.parse_args()
    MERGE = bool(args.only)
    from websearch import core
    make_work()
    tape = Tape(args.mode)
    install(tape)
    real_search = core.search_searxng
    core.search_searxng = lambda q, n=None, **kw: tape.call(("searx", q, n, tuple(sorted(kw.items()))), lambda: real_search(q, n, **kw))
    mod = load_plugin(tape)
    real_cert = mod._cert_info
    mod._cert_info = lambda h, p: tape.call(("cert", h, p), lambda: real_cert(h, p))
    only = set(filter(None, args.only.split(",")))
    res, t0 = {}, time.perf_counter()
    for kind, target in cases():
        if only and kind not in only:
            continue
        label = f"{kind} {target.replace(WORK, '<W>')}"
        res[label] = run_case(mod, core, kind, target)
        print(f"  {label[:70]:70s} {list(res[label])[0]}", flush=True)
    if args.mode == "record":
        tape.save()
        os.makedirs(STORE, exist_ok=True)
        if MERGE and os.path.exists(GOLD):
            res = {**json.load(open(GOLD)), **res}
        json.dump(res, open(GOLD, "w"), ensure_ascii=False, indent=1, sort_keys=True)
        print(f"recorded {len(res)} cases, {sum(len(v) for v in tape.data.values())} calls -> {STORE}")
        return 0
    gold = json.load(open(GOLD))
    cur = json.loads(json.dumps(res, ensure_ascii=False, sort_keys=True))
    bad = [k for k in cur if gold.get(k) != cur[k]]
    for k in bad:
        print(f"DIFF {k}\n  gold: {json.dumps(gold.get(k), ensure_ascii=False)[:300]}\n  now : {json.dumps(cur[k], ensure_ascii=False)[:300]}")
    print(f"{len(cur) - len(bad)}/{len(cur)} 一致" + ("" if not bad else f"、{len(bad)} 件が不一致"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
