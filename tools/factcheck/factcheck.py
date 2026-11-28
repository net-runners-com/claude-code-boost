#!/usr/bin/env python3
"""成果物の markdown から機械検証できる主張を抜き出し、一次ソースに当てる。

  factcheck.py <dir-or-file>...            全チェック
  factcheck.py --only cve,rfc <dir>        種類を絞る
  factcheck.py --tsv out.tsv <dir>         結果を TSV に残す
  factcheck.py --no-net <dir>              抽出だけ（件数を数える）

終了コード: 0=FAIL なし / 1=FAIL あり / 2=使い方エラー
FAIL は「一次ソースと矛盾した」ものだけ。引けなかったものは SKIP（FAIL にしない）。

チェッカ:
  cve   CVE-YYYY-NNNN が NVD に実在するか / 併記された CVSS が一致するか
  kev   「KEV」と書いてある CVE が CISA KEV に実在するか・登録日が一致するか
  rfc   RFC NNNN が rfc-editor に実在するか・obsolete 関係が書いたとおりか
  url   引用 URL が生きているか（example.com / localhost は除外）
"""
import argparse, json, os, re, sys, time, urllib.error, urllib.request

UA = "factcheck/1.0 (+local verification)"
NVD = "https://services.nvd.nist.gov/rest/json/cves/2.0?cveId="
KEV_URL = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
RFCJSON = "https://www.rfc-editor.org/rfc/rfc{}.json"
PLACEHOLDER = re.compile(r"(localhost|127\.0\.0\.1|example\.(com|org|net)|attacker|\byour-)", re.I)

rows = []  # (status, kind, claim, detail)
NVD_VERIFIED = set()  # check_cve が API 実在を確認した CVE。check_url が再問い合わせを省くため


def rec(status, kind, claim, detail=""):
    rows.append((status, kind, claim, detail))


def get(url, timeout=25, tries=3):
    for n in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (403, 429, 503) and n < tries - 1:
                time.sleep(31)  # NVD は無鍵 5req/30s
                continue
            raise
        except Exception:
            if n < tries - 1:
                time.sleep(3)
                continue
            raise
    return None


def read_docs(targets):
    docs = {}
    for t in targets:
        if os.path.isdir(t):
            for fn in sorted(os.listdir(t)):
                if fn.endswith(".md"):
                    p = os.path.join(t, fn)
                    docs[p] = open(p, encoding="utf-8", errors="replace").read()
        else:
            docs[t] = open(t, encoding="utf-8", errors="replace").read()
    return docs


# ---------- 抽出 ----------

def blocks(s):
    """文字数の近傍ではなくブロック単位で切る。

    表の行（`|` 始まり）は 1 行で 1 ブロック、それ以外は空行区切りの段落。
    近傍 N 字で拾うと表の隣の行の数値を取り違える（実測で誤検出した）。
    """
    out, para = [], []
    for line in s.split("\n"):
        if line.lstrip().startswith("|"):
            if para:
                out.append("\n".join(para)); para = []
            out.append(line)
        elif line.strip() == "":
            if para:
                out.append("\n".join(para)); para = []
        else:
            para.append(line)
    if para:
        out.append("\n".join(para))
    return out


def extract(docs):
    cves, cvss, kev, rfcs, rfc_obs, urls = {}, {}, set(), {}, {}, {}
    for path, s in docs.items():
        for b in blocks(s):
            found = re.findall(r"CVE-\d{4}-\d{4,7}", b)
            for cve in found:
                cves.setdefault(cve, path)
            # CVSS / KEV の帰属はブロック内に CVE が 1 つだけのときに限る。
            # 複数あるブロック（一覧表の行や比較段落）はどちらの主張か決められない。
            if len(set(found)) == 1:
                cve = found[0]
                sc = re.search(r"CVSS\s*[^0-9]{0,4}(10\.0|[0-9]\.[0-9])", b)
                if sc:
                    cvss.setdefault(cve, sc.group(1))
                if "KEV" in b:
                    kev.add(cve)
        for m in re.finditer(r"RFC\s?(\d{3,5})", s):
            rfcs.setdefault(m.group(1), path)
            line = s[s.rfind("\n", 0, m.start()) + 1: s.find("\n", m.start())]
            o = re.search(r"旧\s*RFC\s?(\d{3,5})", line)
            # 「RFC 9989（…旧 RFC 7489）」の形だけ拾う。
            # 「旧 RFC」自身にマッチした番号は主語ではないので除外する。
            if o and o.group(1) != m.group(1) and m.start() < s.rfind("\n", 0, m.start()) + 1 + o.start():
                rfc_obs[m.group(1)] = o.group(1)
        for m in re.finditer(r"https?://[^\s)>\"'`|]+", s):
            u = m.group(0).rstrip(".,)")
            if not PLACEHOLDER.search(u):
                urls.setdefault(u, path)
    return cves, cvss, kev, rfcs, rfc_obs, urls


# ---------- 検証 ----------

def check_cve(cves, cvss):
    for i, (cve, path) in enumerate(sorted(cves.items())):
        if i and i % 5 == 0:
            time.sleep(31)
        try:
            d = json.loads(get(NVD + cve))
        except Exception as e:
            rec("SKIP", "cve", cve, f"NVD 取得失敗: {e}")
            continue
        if not d.get("totalResults"):
            rec("FAIL", "cve", cve, f"NVD に存在しない ({os.path.basename(path)})")
            continue
        c = d["vulnerabilities"][0]["cve"]
        score = None
        for k in ("cvssMetricV40", "cvssMetricV31", "cvssMetricV30"):
            if c.get("metrics", {}).get(k):
                score = c["metrics"][k][0]["cvssData"]["baseScore"]
                break
        NVD_VERIFIED.add(cve)
        rec("OK", "cve", cve, f"NVD 実在 published={c.get('published','')[:10]} cvss={score}")
        if cve in cvss and score is not None:
            if abs(float(cvss[cve]) - float(score)) > 0.05:
                rec("FAIL", "cvss", cve, f"本文 {cvss[cve]} ≠ NVD {score}")
            else:
                rec("OK", "cvss", cve, f"{score} 一致")


def check_kev(kev_claimed, all_cves):
    try:
        d = json.loads(get(KEV_URL, timeout=60))
    except Exception as e:
        rec("SKIP", "kev", "catalog", f"取得失敗: {e}")
        return
    cat = {v["cveID"]: v for v in d["vulnerabilities"]}
    rec("OK", "kev", "catalog", f"version={d.get('catalogVersion')} count={d.get('count')}")
    for cve in sorted(kev_claimed):
        if cve in cat:
            rec("OK", "kev", cve, f"KEV 実在 dateAdded={cat[cve]['dateAdded']}")
        else:
            rec("FAIL", "kev", cve, "KEV と書いてあるがカタログに無い")
    # 逆向き: KEV なのに触れていない CVE（漏れの検出。FAIL ではない）
    for cve in sorted(set(all_cves) - kev_claimed):
        if cve in cat:
            rec("WARN", "kev", cve, f"KEV 登録済み({cat[cve]['dateAdded']})だが本文に KEV 記載なし")


def check_rfc(rfcs, obs):
    for n, path in sorted(rfcs.items()):
        try:
            d = json.loads(get(RFCJSON.format(n)))
        except Exception as e:
            rec("FAIL", "rfc", f"RFC{n}", f"rfc-editor に無い/取得失敗: {e}")
            continue
        rec("OK", "rfc", f"RFC{n}", f"{d.get('title','')[:60]} ({d.get('pub_date')})")
        if n in obs:
            want = "RFC" + obs[n]
            got = d.get("obsoletes") or []
            if want in got:
                rec("OK", "rfc-obsoletes", f"RFC{n}", f"obsoletes {want} 一致")
            else:
                rec("FAIL", "rfc-obsoletes", f"RFC{n}", f"本文は旧={want} だが NVD/rfc-editor は {got}")


def _dropped_segment(req_url, final_url):
    """引用 URL の最後のパスセグメントがリダイレクト後に消えていたら True。"""
    if req_url == final_url:
        return False
    import urllib.parse as up
    a = [x for x in up.urlsplit(req_url).path.strip("/").split("/") if x]
    b = [x for x in up.urlsplit(final_url).path.strip("/").split("/") if x]
    if not a:
        return False
    return a[-1].lower() not in [x.lower() for x in b]


def check_url(urls):
    """生存確認だけでは引用の正しさを測れない。

    実測: https://nvd.nist.gov/vuln/detail/CVE-2026-99999-does-not-exist は
    GET で HTTP 200 を返す（soft 404）。URL に識別子（CVE-/rfcNNNN）が含まれる場合は
    本文にその識別子が出るかまで見る。403 は bot 遮断であって死んでいるとは限らないので SKIP。
    """
    for u, path in sorted(urls.items()):
        token = None
        m = re.search(r"(CVE-\d{4}-\d{4,7})", u)
        if m:
            token = m.group(1)
        else:
            m = re.search(r"rfc(\d{3,5})", u, re.I)
            if m:
                token = m.group(1)
        # nvd.nist.gov の詳細ページは非ブラウザだと小文字 URL へ 301 したうえで
        # トップページ（"NVD - Home", 2.2KB）を返す（実測）。本文照合は無意味なので
        # 実在確認は API 側（check_cve）に任せる。
        if "nvd.nist.gov/vuln/detail" in u:
            if not token:
                rec("SKIP", "url", u, "NVD 詳細ページだが CVE 番号を含まない")
            elif token in NVD_VERIFIED:
                rec("OK", "url", u, f"NVD API で {token} 実在を確認済み")
            else:
                try:
                    d = json.loads(get(NVD + token))
                    if d.get("totalResults"):
                        rec("OK", "url", u, f"NVD API で {token} 実在を確認")
                    else:
                        rec("FAIL", "url", u, f"{token} は NVD に存在しない（引用先が架空）")
                except Exception as e:
                    rec("SKIP", "url", u, f"NVD API 取得失敗: {e}")
            continue
        body, code, final = None, None, u
        try:
            req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=15) as r:
                code = r.status
                final = r.geturl()
                if token:
                    body = r.read(400_000).decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            code = e.code
        except Exception as e:
            rec("FAIL", "url", u, f"到達不能: {e} ({os.path.basename(path)})")
            continue
        if code == 403:
            rec("SKIP", "url", u, "403（bot 遮断の可能性。手で確認）")
        elif code not in (200, 301, 302):
            rec("FAIL", "url", u, f"HTTP {code} ({os.path.basename(path)})")
        elif _dropped_segment(u, final):
            # 実測: wordpress.org は存在しないパスを /news/2026/ に 301 して 200 を返す。
            # 生存確認だけでは架空の引用先を見逃す。最終 URL で最後のセグメントが消えたら疑う。
            rec("FAIL", "url", u, f"リダイレクトで別ページへ: {final}（引用先が存在しない可能性）")
        elif token and body is not None and token not in body:
            rec("FAIL", "url", u, f"HTTP 200 だが本文に {token} が無い（soft 404 / 引用先違い）")
        else:
            rec("OK", "url", u, f"{code}" + (f" / {token} を本文で確認" if token else ""))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("targets", nargs="+")
    ap.add_argument("--only", default="cve,kev,rfc,url")
    ap.add_argument("--tsv")
    ap.add_argument("--no-net", action="store_true")
    a = ap.parse_args()

    docs = read_docs(a.targets)
    if not docs:
        print("factcheck: md が見つからない", file=sys.stderr)
        return 2
    cves, cvss, kev, rfcs, rfc_obs, urls = extract(docs)
    only = set(a.only.split(","))

    print(f"対象 {len(docs)} ファイル / 抽出: CVE {len(cves)} (CVSS 併記 {len(cvss)}) "
          f"KEV主張 {len(kev)} RFC {len(rfcs)} URL {len(urls)}", file=sys.stderr)
    if a.no_net:
        return 0

    if "cve" in only:
        check_cve(cves, cvss)
    if "kev" in only:
        check_kev(kev, cves)
    if "rfc" in only:
        check_rfc(rfcs, rfc_obs)
    if "url" in only:
        check_url(urls)

    if a.tsv:
        with open(a.tsv, "w") as f:
            f.write("status\tkind\tclaim\tdetail\n")
            for r in rows:
                f.write("\t".join(r) + "\n")
    n = {}
    for st, kind, claim, detail in rows:
        n[st] = n.get(st, 0) + 1
        if st in ("FAIL", "WARN"):
            print(f"{st}\t{kind}\t{claim}\t{detail}")
    print("—— " + " ".join(f"{k}={v}" for k, v in sorted(n.items())), file=sys.stderr)
    return 1 if n.get("FAIL") else 0


if __name__ == "__main__":
    sys.exit(main())
