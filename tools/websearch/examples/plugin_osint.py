"""OSINT addon（ドメイン/IP の公開情報のパッシブ調査）。`websearch osint <kind> <target>` が生える。

  websearch osint subdomains example.com      # 証明書透明性ログ(crt.sh)からサブドメイン列挙
  websearch osint dns example.com             # A/AAAA/MX/NS/TXT/CAA（DNS-over-HTTPS）
  websearch osint rdap example.com            # 登録情報（RDAP）。IP も可
  websearch osint asn 1.1.1.1                 # IP/AS の所属（RIPEstat）。AS番号も可（例: AS13335）
  websearch osint wayback example.com --since 2y -n 20   # Wayback の URL 履歴（CDX）。期間で絞れる
  websearch osint urlscan example.com         # urlscan.io の公開スキャン履歴
  websearch osint all example.com             # domain 向けを一括（subdomains/dns/rdap/urlscan）
  websearch osint cert example.com            # TLS 証明書の期限（残り日数/発行元/SAN）。期限切れでも読む
  websearch osint expiry example.com          # ドメイン期限(RDAP) + 証明書期限を残り日数で
  websearch osint ip me                       # 自分の公開 IP の見え方。IP/ドメインも可（開放ポート・既知脆弱性・所属）
  websearch osint email me@gmail.com          # [同意リスト] MX/SPF/DMARC、Gravatar、漏えい、GitHub 公開、Web 露出
  websearch osint phone +819012345678         # [同意リスト] 国/キャリア/種別/TZ + Web 露出
  websearch osint name "山田 太郎"            # [同意リスト] Web 露出 + GitHub の氏名一致
  websearch osint rep 1.2.3.4                 # AbuseIPDB の代替: FireHOL/Spamhaus DROP/Tor出口/DNSBL/OTX/GreyNoise/OpenPhish（全部無キー）
  websearch osint pdns example.com            # SecurityTrails の代替: 名前と IP の対応（HackerTarget）
  websearch osint rdns 1.2.3.4                # 同じ IP に同居するドメイン
  websearch osint hash <ファイル|sha256>      # VirusTotal の一部代替: CIRCL hashlookup（既知の正規ファイルか。悪性判定ではない）
  websearch osint pwpass -                    # HIBP Pwned Passwords（k-匿名、パスワードは入力で渡す）
  websearch osint emails example.com          # [同意リスト] Hunter.io の代替: 公開されているドメインのアドレス
  websearch osint scan example.com            # [同意リスト] nmap で開放ポート/サービス（Shodan/Censys の自前版）
  websearch osint vuln https://example.com    # [同意リスト] nuclei で既知の脆弱性・設定ミス
  websearch osint bgp AS13335                 # 広告プレフィックス/上流・下流 AS（RIPEstat）。IP も可
  websearch osint rep 1.2.3.4                 # 評判: GreyNoise(無キー) + OpenPhish フィード照合。ドメインも可
  websearch osint bucket my-bucket            # S3/GCS: 存在するか・一覧が公開か（名前の総当たりはしない）
  websearch osint crypto <BTC|ETH アドレス>   # 残高・取引数・直近の取引
  websearch osint ransom "会社名"             # ランサムウェアのリーク掲載に載っていないか（ransomware.live）
  websearch osint mac FC:FB:FB:01:FA:21       # ベンダー（OUI）
  websearch osint tech example.com            # 技術スタック + セキュリティヘッダ/cookie 属性（トップページに GET 1 回）
  websearch osint secrets ~/proj              # ローカルの秘密情報漏れ（gitleaks。値は伏せる）
  websearch osint exif photo.jpg              # 埋め込み GPS/機材/作者（投稿前の確認）
  websearch osint subfinder example.com       # subfinder（パッシブ）
  websearch osint sherlock myname             # Sherlock（要: sherlock-project）。ユーザー名が各サイトに存在するか。同意リスト式
  websearch osint ghunt me@gmail.com          # GHunt（要: 別途インストール+ログイン済み）。同意リストに載った宛先のみ

すべて公開データの読み取りのみ（キー不要）。DNS は Cloudflare の DoH 経由。cert / tech / bucket は対象に直接接続する（cert=TLS ハンドシェイク、tech=GET 1 回、bucket=一覧 GET）。secrets / exif / subfinder はローカルツール。
自分の管理下、または調査を許可された対象に使うこと。
scan / vuln は能動スキャン、emails / email / phone / name / ghunt / sherlock は個人のアカウント情報を引くため、~/.config/websearch/osint-consent.txt（1 行 1 アドレス、# コメント可）に
載っている宛先（sherlock はユーザー名）にしか実行しない。載せるのは自分の宛先か、本人の許可を得たアドレスだけ。
--since/--until/--time は日付つきの結果（subdomains/wayback/urlscan）に効く。
"""
import hashlib
import json
import os
import re
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

UA = "websearch-osint/1.0"
_CACHE = os.path.join(os.environ.get("XDG_CACHE_HOME", os.path.expanduser("~/.cache")), "websearch-osint")


def _get(url, accept="application/json", timeout=45, retries=2, ttl=600):
    key = os.path.join(_CACHE, hashlib.sha1((url + accept).encode()).hexdigest())
    try:
        if time.time() - os.path.getmtime(key) < ttl:
            return open(key, encoding="utf-8").read()
    except OSError:
        pass
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": accept})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                body = r.read().decode("utf-8", "replace")
            break
        except urllib.error.HTTPError as e:
            if e.code not in (429, 502, 503, 504) or attempt == retries:
                raise
            ra = e.headers.get("Retry-After", "")
            time.sleep(min(float(ra) if ra.isdigit() else 2 ** (attempt + 1), 30))  # 指定があれば従う
        except (urllib.error.URLError, TimeoutError):
            if attempt == retries:
                raise
            time.sleep(2 ** (attempt + 1))
    try:
        os.makedirs(_CACHE, exist_ok=True)
        open(key, "w", encoding="utf-8").write(body)
    except OSError:
        pass
    return body


def _hit(title, url="", content="", date=""):
    return {"title": title, "url": url, "content": content[:300], "date": (date or "")[:10]}


def _domain(t):
    t = re.sub(r"^[a-z]+://", "", t.strip().lower()).split("/")[0].split(":")[0]
    if not re.fullmatch(r"[a-z0-9.-]+\.[a-z0-9-]{2,}", t):
        raise SystemExit(f"osint: ドメインとして不正: {t}")
    return t


def _is_ip(t):
    return bool(re.fullmatch(r"(\d{1,3}\.){3}\d{1,3}|[0-9a-fA-F:]+:[0-9a-fA-F:]*", t.strip()))


# ---- kinds: fn(target, n, a, core) -> [hit] ----------------------------------
def k_subdomains(t, n, a, core):
    d = _domain(t)
    rows = json.loads(_get(f"https://crt.sh/?q={urllib.parse.quote('%.' + d)}&output=json", timeout=60))
    seen = {}
    for r in rows:
        for name in r.get("name_value", "").split("\n"):
            name = name.strip().lower().lstrip("*.")
            if "@" in name or " " in name:  # 証明書の email SAN 等はホスト名ではない
                continue
            if (name == d or name.endswith("." + d)) and name not in seen:
                seen[name] = r.get("not_before", "")
    return [_hit(name, f"https://{name}", f"cert first seen {nb[:10]}", nb)
            for name, nb in sorted(seen.items(), key=lambda kv: kv[1], reverse=True)]


def k_dns(t, n, a, core):
    d = _domain(t)
    out = []
    for typ in ("A", "AAAA", "MX", "NS", "TXT", "CAA"):
        j = json.loads(_get(f"https://cloudflare-dns.com/dns-query?name={d}&type={typ}",
                            accept="application/dns-json", timeout=15))
        for ans in j.get("Answer", []) or []:
            if ans.get("type") in (1, 28, 15, 2, 16, 257):  # A AAAA MX NS TXT CAA（CNAME 等は除く）
                out.append(_hit(f"{typ} {ans.get('data', '')}", "", f"{d} ttl={ans.get('TTL')}"))
    return out


def k_rdap(t, n, a, core):
    t = t.strip()
    ip = _is_ip(t)
    kind = "ip" if ip else "domain"
    if not ip:
        t = _domain(t)
    j = json.loads(_get(f"https://rdap.org/{kind}/{urllib.parse.quote(t)}",
                        accept="application/rdap+json", timeout=30))
    name = j.get("ldhName") or j.get("name") or t
    out = [_hit(name, f"https://rdap.org/{kind}/{t}",
                f"status={','.join(j.get('status', []))} handle={j.get('handle', '')}")]
    for e in j.get("events", []):
        out.append(_hit(f"{e.get('eventAction')}", "", name, e.get("eventDate", "")))
    for ns in j.get("nameservers", []):
        out.append(_hit(f"NS {ns.get('ldhName', '')}", "", name))
    for en in j.get("entities", []):
        roles = ",".join(en.get("roles", []))
        if "registrar" in roles:
            vc = en.get("vcardArray", [None, []])[1] if en.get("vcardArray") else []
            fn = next((x[3] for x in vc if x and x[0] == "fn"), en.get("handle", ""))
            out.append(_hit(f"registrar: {fn}", "", name))
    if ip:
        out.append(_hit(f"range {j.get('startAddress', '')} - {j.get('endAddress', '')}", "",
                        f"country={j.get('country', '')} type={j.get('type', '')}"))
    return out


def k_asn(t, n, a, core):
    t = t.strip()
    if t.upper().startswith("AS"):
        j = json.loads(_get(f"https://stat.ripe.net/data/as-overview/data.json?resource={urllib.parse.quote(t)}",
                            timeout=30)).get("data", {})
        return [_hit(f"AS{j.get('resource', t)} {j.get('holder', '')}", "", f"announced={j.get('announced')}")]
    j = json.loads(_get(f"https://stat.ripe.net/data/prefix-overview/data.json?resource={urllib.parse.quote(t)}",
                        timeout=30)).get("data", {})
    return [_hit(f"AS{x.get('asn')} {x.get('holder', '')}", "", f"prefix={j.get('resource', '')}")
            for x in j.get("asns", [])]


def _range(a, core):
    o = {"since": a.since, "until": a.until}
    if a.time and not o["since"]:
        o["since"] = {"day": "1d", "week": "7d", "month": "30d", "year": "365d"}[a.time]
    return {k: (core.parse_date(v) if v else None) for k, v in o.items()}


def k_wayback(t, n, a, core):
    target = re.sub(r"^[a-z]+://", "", t.strip())
    o = _range(a, core)
    p = (f"url={urllib.parse.quote(target)}/*&output=json&fl=timestamp,original,statuscode,mimetype"
         f"&collapse=urlkey&limit={max(n, 1)}")
    if o["since"]:
        p += f"&from={o['since']:%Y%m%d}"
    if o["until"]:
        p += f"&to={o['until']:%Y%m%d}"
    rows = json.loads(_get(f"https://web.archive.org/cdx/search/cdx?{p}", timeout=60) or "[]")
    return [_hit(orig, f"https://web.archive.org/web/{ts}/{orig}", f"{status} {mime}",
                 f"{ts[:4]}-{ts[4:6]}-{ts[6:8]}") for ts, orig, status, mime in rows[1:]]


def k_urlscan(t, n, a, core):
    d = _domain(t)
    j = json.loads(_get(f"https://urlscan.io/api/v1/search/?q=page.domain:{d}&size={max(n, 1)}", timeout=30))
    return [_hit(r.get("page", {}).get("url", ""), f"https://urlscan.io/result/{r.get('_id')}/",
                 f"ip={r.get('page', {}).get('ip', '')} server={r.get('page', {}).get('server', '')}",
                 r.get("task", {}).get("time", "")) for r in j.get("results", [])]


def _consented(value):
    path = os.path.expanduser("~/.config/websearch/osint-consent.txt")
    try:
        lines = [l.split("#")[0].strip().lower() for l in open(path, encoding="utf-8")]
    except OSError:
        return False
    key = value.strip().lower()
    phone = re.compile(r"[+\d\s()-]{7,}")
    digits = re.sub(r"\D", "", key)[-10:] if phone.fullmatch(key) else None  # +81/0 の違いを吸収
    return any(l and (l == key or (digits and phone.fullmatch(l) and re.sub(r"\D", "", l)[-10:] == digits)) for l in lines)


def _ghunt_text(stdout, stderr):
    txt = re.sub(r"\x1b\[[0-9;]*m", "", stdout)
    if "Authenticated" not in txt:
        raise RuntimeError("ghunt が未ログイン/失敗: " + (stderr or txt).strip()[-200:])
    body = txt.split("You have this person in these containers", 1)[-1]
    sec, hits = "", []
    for ln in (l.strip() for l in body.splitlines()):
        if not ln or ln.startswith(("Traceback", "File ", "[!]")):
            continue
        if re.match(r"^[^\w\[-]", ln) and ":" not in ln:  # 絵文字つき見出し
            sec = ln.lstrip("^ ").strip()
        elif ln.startswith("- ") or ":" in ln or ln.startswith(("[+]", "[-]")):
            hits.append(_hit(f"{sec}: {ln}" if sec else ln))
    crashed = "Traceback" in stderr or "Traceback" in stdout
    if crashed:
        hits.append(_hit("note: ghunt が途中で異常終了（Maps/Calendar 以降は未取得）", "", (stderr.strip().splitlines() or [""])[-1]))
    return hits


def k_sherlock(t, n, a, core):
    import shutil
    name = t.strip()
    if not re.fullmatch(r"[A-Za-z0-9._-]{2,40}", name):
        raise SystemExit(f"osint sherlock: ユーザー名として不正: {name}")
    if not _consented(name):
        raise SystemExit("osint sherlock: 同意リストに無い。自分か許可を得た本人のユーザー名だけ "
                         "~/.config/websearch/osint-consent.txt に 1 行で追記してから実行する")
    exe = shutil.which("sherlock")
    if not exe:
        raise SystemExit("osint sherlock: sherlock が無い（uv tool install sherlock-project）")
    with tempfile.TemporaryDirectory() as td:  # 結果ファイルを cwd に残さない
        r = _run([exe, name, "--print-found", "--no-color", "--timeout", "15", "--folderoutput", td],
                 timeout=600, cwd=td)
    hits = []
    for ln in r.stdout.splitlines():
        m = re.match(r"\[\+\]\s+(.+?):\s+(https?://\S+)", ln.strip())
        if m:
            hits.append(_hit(m.group(1), m.group(2), f"username={name}"))
    if not hits and r.returncode:
        raise RuntimeError((r.stderr or r.stdout).strip()[-200:])
    return hits


def k_ghunt(t, n, a, core):
    import shutil
    addr = t.strip()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", addr):
        raise SystemExit(f"osint ghunt: メールアドレスではない: {addr}")
    if not _consented(addr):
        raise SystemExit("osint ghunt: 同意リストに無い宛先。自分か許可を得た本人のアドレスだけ "
                         "~/.config/websearch/osint-consent.txt に 1 行で追記してから実行する")
    exe = shutil.which("ghunt")
    if not exe:
        raise SystemExit("osint ghunt: ghunt が無い（uv tool install ghunt && ghunt login）")
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "ghunt.json")
        r = _run([exe, "email", addr, "--json", out], timeout=120)
        if not os.path.exists(out):
            return _ghunt_text(r.stdout, r.stderr)  # GHunt 側が途中で落ちても、そこまでの出力は拾う
        data = json.load(open(out, encoding="utf-8"))
    hits = []
    for cont, secs in data.items():
        for sec, val in (secs.items() if isinstance(secs, dict) else [("data", secs)]):
            if val in (None, {}, [], ""):
                continue
            if isinstance(val, dict):  # 巨大なもの（カレンダーの全イベント等）は件数だけ添える
                val = {k: (f"<{len(v)} items>" if isinstance(v, (list, dict)) and len(json.dumps(v, default=str)) > 200 else v)
                       for k, v in val.items()}
            hits.append(_hit(f"{cont.replace('_CONTAINER', '')}.{sec}", "",
                             json.dumps(val, ensure_ascii=False, default=str)))
    return hits


def _safe(label, fn):
    """1 ソースの失敗で全体を落とさない。失敗は 1 行のヒットにして返す。"""
    try:
        return fn()
    except SystemExit:
        raise
    except Exception as e:
        return [_hit(f"[{label}] 取得失敗: {type(e).__name__}: {e}"[:200])]


def _exposure(core, query, n, needles=None):
    """公開 Web にその文字列が実際に載っているか。検索エンジンは曖昧一致で返すので、
    本文/タイトルに needle が含まれ、URL がまともなものだけ残す（広告リダイレクトも除外）。"""
    needles = [x.lower() for x in (needles or re.findall(r'"([^"]+)"', query))]

    def go():
        res = core.search_searxng(query, n * 3)
        hits = []
        for h in res:
            u = h.get("url", "")
            if not re.match(r"https?://[^/\s]+\.[^/\s]+", u):
                continue
            text = f"{h.get('title', '')} {h.get('content', '')}".lower()
            if any(x in text for x in needles):
                hits.append(_hit(f"web: {h.get('title', '')}", u, h.get("content", "")))
        return hits[:n] or [_hit(f"web: 完全一致で載っているページなし（検索結果 {len(res)} 件中 0）")]
    return _safe("web", go)


# ---- 証明書 / ドメインの期限 -----------------------------------------------------
def _days_left(ts):
    return int((ts - time.time()) // 86400)


def _status(days):
    return "EXPIRED" if days < 0 else ("WARN(<30日)" if days < 30 else "OK")


def _decode_der(der):
    import ssl
    with tempfile.NamedTemporaryFile("w", suffix=".pem", delete=False) as f:
        f.write(ssl.DER_cert_to_PEM_cert(der))
        path = f.name
    try:
        return ssl._ssl._test_decode_cert(path)  # 検証失敗（期限切れ等）でも中身を読むため
    finally:
        os.unlink(path)


def _cert_info(host, port):
    import socket
    import ssl
    verify = "ok"
    try:
        ctx = ssl.create_default_context()
        with socket.create_connection((host, port), timeout=10) as s, ctx.wrap_socket(s, server_hostname=host) as ss:
            cert = ss.getpeercert()
    except ssl.SSLCertVerificationError as e:
        verify = e.verify_message or str(e)
        ctx = ssl.create_default_context()
        ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
        with socket.create_connection((host, port), timeout=10) as s, ctx.wrap_socket(s, server_hostname=host) as ss:
            cert = _decode_der(ss.getpeercert(binary_form=True))
    return cert, verify


def _host_port(t):
    t = re.sub(r"^[a-z]+://", "", t.strip().lower()).split("/")[0]
    host, _, port = t.partition(":")
    _domain(host)
    return host, int(port or 443)


def k_cert(t, n, a, core):
    import ssl
    host, port = _host_port(t)
    cert, verify = _cert_info(host, port)
    end = ssl.cert_time_to_seconds(cert["notAfter"])
    start = ssl.cert_time_to_seconds(cert["notBefore"])
    days = _days_left(end)
    iso = lambda ts: time.strftime("%Y-%m-%d", time.gmtime(ts))  # noqa: E731
    issuer = " / ".join(v for rdn in cert.get("issuer", ()) for k, v in rdn if k in ("organizationName", "commonName"))
    sans = [v for k, v in cert.get("subjectAltName", ()) if k == "DNS"]
    out = [_hit(f"cert {_status(days)}: 期限 {iso(end)}（残り {days} 日）", f"https://{host}:{port}",
                f"issuer={issuer} verify={verify}", iso(end)),
           _hit(f"cert 発行 {iso(start)}", "", issuer, iso(start))]
    if verify != "ok":
        out.insert(0, _hit(f"cert 検証エラー: {verify}", f"https://{host}:{port}"))
    if sans:
        out.append(_hit(f"cert SAN {len(sans)} 件", "", ", ".join(sans[:20])))
    return out


def k_expiry(t, n, a, core):
    """ドメイン（RDAP）と証明書（TLS）の期限を、残り日数つきで 1 か所に。"""
    d = _domain(t)
    out = []

    def dom():
        for h in k_rdap(d, n, a, core):
            if h["title"] == "expiration":
                end = time.mktime(time.strptime(h["date"], "%Y-%m-%d"))
                days = _days_left(end)
                return [_hit(f"domain {_status(days)}: 期限 {h['date']}（残り {days} 日）", f"https://rdap.org/domain/{d}", d, h["date"])]
        return [_hit("domain: RDAP に期限(expiration)が無い（TLD が非公開の可能性）", "", d)]
    out += _safe("rdap", dom)
    out += _safe("cert", lambda: k_cert(d, n, a, core)[:2])
    return out


# ---- 公開 IP -----------------------------------------------------------------
def _public_ip():
    m = re.search(r"^ip=(\S+)", _get("https://cloudflare.com/cdn-cgi/trace", accept="text/plain", timeout=15, ttl=0), re.M)
    if not m:
        raise RuntimeError("公開 IP を取得できなかった")
    return m.group(1)


def _resolve(d):
    ips = []
    for typ in ("A", "AAAA"):
        j = json.loads(_get(f"https://cloudflare-dns.com/dns-query?name={d}&type={typ}",
                            accept="application/dns-json", timeout=15))
        ips += [x["data"] for x in j.get("Answer", []) or [] if x.get("type") in (1, 28)]
    return ips


def k_ip(t, n, a, core):
    """me=自分の公開 IP / IP / ドメイン。開いているポート・既知の脆弱性・所属を、対象に触れずに見る。"""
    t = t.strip()
    ips = [_public_ip()] if t.lower() in ("me", "-", "myip") else ([t] if _is_ip(t) else _resolve(_domain(t)))
    out = []
    for ip in ips[:4]:
        out.append(_hit(f"ip {ip}", "", "自分の公開 IP" if t.lower() in ("me", "-", "myip") else t))

        def idb(ip=ip):
            try:
                j = json.loads(_get(f"https://internetdb.shodan.io/{ip}", timeout=20, ttl=3600))
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    return [_hit(f"internetdb: {ip} は未索引（公開サービスの記録なし）")]
                raise
            r = [_hit(f"ports: {', '.join(map(str, j.get('ports', []))) or '-'}", f"https://www.shodan.io/host/{ip}", ip)]
            for key in ("vulns", "hostnames", "tags", "cpes"):
                if j.get(key):
                    r.append(_hit(f"{key}: {', '.join(j[key][:15])}", "", ip))
            return r
        out += _safe("internetdb", idb)
        out += _safe("asn", lambda ip=ip: k_asn(ip, n, a, core))
    return out


# ---- 個人情報（同意リスト式）--------------------------------------------------------
def _gate(kind, value):
    if not _consented(value):
        raise SystemExit(f"osint {kind}: 同意リストに無い。自分か許可を得た本人の分だけ "
                         "~/.config/websearch/osint-consent.txt に 1 行で追記してから実行する")


def k_email(t, n, a, core):
    addr = t.strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", addr):
        raise SystemExit(f"osint email: メールアドレスではない: {addr}")
    _gate("email", addr)
    dom = addr.split("@", 1)[1]
    out = []

    def mail_dns():
        r = []
        for typ, name, pat, label in (("MX", dom, None, "MX"), ("TXT", dom, "v=spf1", "SPF"),
                                      ("TXT", f"_dmarc.{dom}", "v=DMARC1", "DMARC")):
            j = json.loads(_get(f"https://cloudflare-dns.com/dns-query?name={name}&type={typ}",
                                accept="application/dns-json", timeout=15))
            vals = [x.get("data", "") for x in j.get("Answer", []) or [] if x.get("type") in (15, 16)]
            vals = [v for v in vals if not pat or pat in v]
            r.append(_hit(f"{label}: {vals[0][:120]}" if vals else f"{label}: なし（なりすまされやすい）", "", dom))
        return r
    out += _safe("mail-dns", mail_dns)

    def gravatar():
        h = hashlib.md5(addr.encode()).hexdigest()
        try:
            urllib.request.urlopen(urllib.request.Request(f"https://www.gravatar.com/avatar/{h}?d=404",
                                                          headers={"User-Agent": UA}), timeout=15)
            return [_hit("gravatar: 登録あり（アドレスのハッシュから画像が引ける）", f"https://www.gravatar.com/{h}")]
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return [_hit("gravatar: 登録なし")]
            raise
    out += _safe("gravatar", gravatar)

    def breach():
        try:
            j = json.loads(_get(f"https://api.xposedornot.com/v1/check-email/{urllib.parse.quote(addr)}", timeout=20, ttl=3600))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return [_hit("breach(XposedOrNot): 漏えい記録なし")]
            raise
        names = [b for grp in j.get("breaches", []) for b in (grp if isinstance(grp, list) else [grp])]
        return [_hit(f"breach(XposedOrNot): {len(names)} 件の漏えいに含まれる", "https://xposedornot.com/", ", ".join(names)[:300])]
    out += _safe("breach", breach)

    def gh():
        j = json.loads(_get(f"https://api.github.com/search/users?q={urllib.parse.quote(addr)}+in:email", timeout=20, ttl=3600))
        return [_hit(f"github: 公開メールで {u['login']} が見つかる", u["html_url"]) for u in j.get("items", [])[:5]] \
            or [_hit("github: このアドレスを公開しているユーザーなし")]
    out += _safe("github", gh)
    out += _exposure(core, f'"{addr}"', 5)
    return out


def k_phone(t, n, a, core):
    raw = t.strip()
    _gate("phone", raw)
    try:
        import phonenumbers
        from phonenumbers import carrier, geocoder, timezone
    except ImportError:
        raise SystemExit("osint phone: phonenumbers が無い（uv pip install --python <websearch の venv> phonenumbers）")
    try:
        p = phonenumbers.parse(raw, None if raw.startswith("+") else os.environ.get("OSINT_PHONE_REGION", "JP"))
    except phonenumbers.NumberParseException as e:
        raise SystemExit(f"osint phone: 番号として解釈できない: {e}")
    fmt = phonenumbers.PhoneNumberFormat
    e164 = phonenumbers.format_number(p, fmt.E164)
    nat = phonenumbers.format_number(p, fmt.NATIONAL)
    types = {0: "固定", 1: "携帯", 2: "固定or携帯", 3: "フリーダイヤル", 4: "有料", 5: "共有", 6: "VoIP", 7: "個人番号",
             8: "ポケベル", 9: "UAN", 10: "音声メール", 99: "不明"}
    out = [_hit(f"phone {e164}", "", f"valid={phonenumbers.is_valid_number(p)} possible={phonenumbers.is_possible_number(p)}"),
           _hit(f"region: {geocoder.description_for_number(p, 'ja') or '-'} / {phonenumbers.region_code_for_number(p)}", "", e164),
           _hit(f"carrier: {carrier.name_for_number(p, 'ja') or '不明（番号ポータビリティで変わる）'}", "", e164),
           _hit(f"type: {types.get(phonenumbers.number_type(p), '不明')}", "", e164),
           _hit(f"timezone: {', '.join(timezone.time_zones_for_number(p))}", "", e164)]
    variants = {e164, nat, nat.replace(" ", "-"), phonenumbers.format_number(p, fmt.INTERNATIONAL)}
    out += _exposure(core, " OR ".join(f'"{v}"' for v in sorted(variants)), 8)
    return out


def k_name(t, n, a, core):
    name = t.strip()
    if not (2 <= len(name) <= 60) or "@" in name:
        raise SystemExit("osint name: 氏名として不正（2〜60 文字、@ を含まない）")
    _gate("name", name)
    out = _exposure(core, f'"{name}"', 10)

    def gh():
        j = json.loads(_get(f"https://api.github.com/search/users?q={urllib.parse.quote(name)}+in:fullname&per_page=5", timeout=20, ttl=3600))
        return [_hit(f"github: {u['login']}（氏名一致）", u["html_url"]) for u in j.get("items", [])] \
            or [_hit("github: 氏名一致のユーザーなし")]
    return out + _safe("github", gh)


def _http(url, method="GET", data=None, headers=None, timeout=20):
    """例外にせずステータスを返す。 -> (code, headers, body)"""
    h = {"User-Agent": UA, **(headers or {})}
    req = urllib.request.Request(url, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.headers, r.read(400_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read(40_000).decode("utf-8", "replace")


def _run(cmd, timeout=300, cwd=None):
    import subprocess
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=cwd)


def _need(tool):
    import shutil
    exe = shutil.which(tool)
    if not exe:
        raise SystemExit(f"osint: {tool} が無い（brew / nix などで入れる）")
    return exe


# ---- BGP / 評判 ------------------------------------------------------------------
def k_bgp(t, n, a, core):
    """AS 番号か IP/プレフィックスから、広告中のプレフィックスと上流/下流 AS（RIPEstat）。"""
    t = t.strip()
    asn = t.upper() if t.upper().startswith("AS") else None
    if not asn:
        j = json.loads(_get(f"https://stat.ripe.net/data/prefix-overview/data.json?resource={urllib.parse.quote(t)}", timeout=30))
        asns = j.get("data", {}).get("asns", [])
        if not asns:
            return [_hit(f"bgp: {t} を広告している AS が無い")]
        asn = f"AS{asns[0]['asn']}"
    out = []
    pre = json.loads(_get(f"https://stat.ripe.net/data/announced-prefixes/data.json?resource={asn}", timeout=30))
    ps = [p["prefix"] for p in pre.get("data", {}).get("prefixes", [])]
    out.append(_hit(f"{asn}: 広告プレフィックス {len(ps)} 件", f"https://bgp.he.net/{asn}", ", ".join(ps[:n])))
    nb = json.loads(_get(f"https://stat.ripe.net/data/asn-neighbours/data.json?resource={asn}", timeout=30)).get("data", {})
    for kind, label in (("left", "上流"), ("right", "下流")):
        xs = sorted((x for x in nb.get("neighbours", []) if x.get("type") == kind), key=lambda x: -x.get("power", 0))
        out.append(_hit(f"{asn}: {label} AS {len(xs)} 件", "", ", ".join(f"AS{x['asn']}" for x in xs[:n])))
    return out


def k_rep(t, n, a, core):
    """IP/ドメインの評判: GreyNoise(コミュニティ、無キー) と OpenPhish の公開フィード照合。"""
    t = t.strip()
    host = t if _is_ip(t) else _domain(t)
    ips = [host] if _is_ip(host) else _safe_list(lambda: _resolve(host))
    out = []
    for ip in [x for x in ips if ":" not in x][:3]:  # community API は IPv4 のみ
        def gn(ip=ip):
            code, _, body = _http(f"https://api.greynoise.io/v3/community/{ip}")
            if code not in (200, 404):
                raise RuntimeError(f"HTTP {code}")
            j = json.loads(body)
            if j.get("noise") or j.get("riot"):
                return [_hit(f"greynoise: {ip} noise={j.get('noise')} riot={j.get('riot')} class={j.get('classification')}",
                             j.get("link", ""), j.get("name", ""))]
            return [_hit(f"greynoise: {ip} 無差別スキャンの観測なし")]
        out += _safe("greynoise", gn)
        out += k_rep_ip(ip)

    def op():
        feed = _get("https://openphish.com/feed.txt", accept="text/plain", timeout=45, ttl=3600).splitlines()

        def matches(u):
            if _is_ip(host):
                return host in u.lower()
            h = (urllib.parse.urlparse(u).hostname or "").lower()
            return h in (host, f"www.{host}") or h.endswith("." + host)
        hits = [u for u in feed if matches(u)]
        return [_hit(f"openphish: フィード掲載 {len(hits)} 件", "", ", ".join(hits[:3]))] if hits else \
            [_hit(f"openphish: {host} はフィード（{len(feed)} URL）に載っていない")]
    return out + _safe("openphish", op)


def _safe_list(fn):
    try:
        return fn()
    except Exception:
        return []


# ---- クラウドストレージの公開状態 ---------------------------------------------------
def k_bucket(t, n, a, core):
    """指定した名前のバケットが存在するか/一覧が公開か（S3・GCS）。名前の総当たりはしない。"""
    name = t.strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{1,61}[a-z0-9]", name):
        raise SystemExit(f"osint bucket: バケット名として不正: {name}")
    out = []
    for label, url in (("S3", f"https://{name}.s3.amazonaws.com/"), ("GCS", f"https://storage.googleapis.com/{name}")):
        code, _, body = _http(url)
        if code == 200 and "ListBucketResult" in body:
            keys = re.findall(r"<Key>([^<]+)</Key>", body)
            out.append(_hit(f"{label}: 一覧が公開されている（要対処）", url, ", ".join(keys[:n]) or "(空)"))
        elif code == 404:
            out.append(_hit(f"{label}: 存在しない"))
        elif code in (403, 401):
            out.append(_hit(f"{label}: 存在する（一覧は非公開）", url))
        else:
            out.append(_hit(f"{label}: HTTP {code}", url, re.sub(r"\s+", " ", body)[:150]))
    return out


# ---- 暗号資産アドレス ------------------------------------------------------------
def k_crypto(t, n, a, core):
    addr = t.strip()
    if re.fullmatch(r"(bc1[a-z0-9]{20,60}|[13][a-km-zA-HJ-NP-Z1-9]{25,40})", addr):
        j = json.loads(_get(f"https://blockchain.info/rawaddr/{addr}?limit=5", timeout=30, ttl=300))
        txs = j.get("txs", [])
        iso = lambda ts: time.strftime("%Y-%m-%d", time.gmtime(ts))  # noqa: E731
        out = [_hit(f"BTC {addr}: 取引 {j.get('n_tx')} 件 / 残高 {j.get('final_balance', 0) / 1e8:.8f} BTC", f"https://www.blockchain.com/btc/address/{addr}",
                    f"累計受取 {j.get('total_received', 0) / 1e8:.4f} BTC / 累計送金 {j.get('total_sent', 0) / 1e8:.4f} BTC")]
        out += [_hit(f"tx {x['hash'][:16]}…", f"https://www.blockchain.com/btc/tx/{x['hash']}", f"in={len(x.get('inputs', []))} out={len(x.get('out', []))}", iso(x["time"])) for x in txs]
        return out
    if re.fullmatch(r"0x[0-9a-fA-F]{40}", addr):
        def rpc(method):
            body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": [addr, "latest"]}).encode()
            code, _, r = _http("https://ethereum-rpc.publicnode.com", "POST", body, {"Content-Type": "application/json"}, 20)
            if code != 200:
                raise RuntimeError(f"HTTP {code}")
            j = json.loads(r)
            if "result" not in j:
                raise RuntimeError(str(j.get("error", j))[:120])
            return int(j["result"], 16)
        bal, txn = rpc("eth_getBalance"), rpc("eth_getTransactionCount")
        return [_hit(f"ETH {addr}: 送信 {txn} 回 / 残高 {bal / 1e18:.6f} ETH", f"https://etherscan.io/address/{addr}")]
    raise SystemExit("osint crypto: BTC か ETH のアドレスではない")


# ---- ランサムウェアのリーク掲載 ------------------------------------------------------
def k_ransom(t, n, a, core):
    """企業名/ドメインのキーワードが、ランサムウェアのリークサイトの被害者一覧に載っていないか（ransomware.live）。"""
    kw = t.strip()
    if not 2 <= len(kw) <= 60:
        raise SystemExit("osint ransom: キーワードは 2〜60 文字")
    rows = json.loads(_get(f"https://api.ransomware.live/v2/searchvictims/{urllib.parse.quote(kw)}", timeout=30, ttl=1800))
    if not isinstance(rows, list) or not rows:
        return [_hit(f"ransom: 「{kw}」に一致する被害掲載なし")]
    return [_hit(f"{r.get('victim') or r.get('post_title', '?')}（{r.get('group', '?')}）", r.get("permalink", ""),
                 f"{r.get('country', '')} {r.get('activity', '')}".strip(), r.get("attackdate") or r.get("discovered", ""))
            for r in rows]


def k_mac(t, n, a, core):
    mac = t.strip()
    if not re.fullmatch(r"([0-9a-fA-F]{2}[:-]?){5}[0-9a-fA-F]{2}|([0-9a-fA-F]{2}[:-]?){2}[0-9a-fA-F]{2}", mac):
        raise SystemExit("osint mac: MAC アドレス/OUI ではない")
    code, _, body = _http(f"https://api.macvendors.com/{urllib.parse.quote(mac)}")
    return [_hit(f"mac {mac}: {body.strip()}" if code == 200 else f"mac {mac}: ベンダー不明（HTTP {code}）")]


# ---- Web の技術スタック（対象のトップページに GET を 1 回）-------------------------------
TECH = (("WordPress", r"wp-content|wp-includes"), ("Next.js", r"/_next/"), ("Nuxt", r"/_nuxt/"), ("Shopify", r"cdn\.shopify\.com"),
        ("Wix", r"wixstatic\.com"), ("Squarespace", r"squarespace"), ("Webflow", r"webflow"), ("React", r"data-reactroot|react(\.|-)"),
        ("Vue", r"vue(\.|-)|data-v-"), ("jQuery", r"jquery"), ("Google Analytics", r"googletagmanager\.com|google-analytics\.com|gtag\("),
        ("Cloudflare", r"cdnjs\.cloudflare\.com|cf-ray"), ("Bootstrap", r"bootstrap"), ("Tailwind", r"tailwind"))
SEC_HEADERS = ("strict-transport-security", "content-security-policy", "x-content-type-options", "x-frame-options", "referrer-policy")


def k_tech(t, n, a, core):
    d = _domain(t)
    code, h, body = _http(f"https://{d}/", headers={"Accept": "text/html"})
    hdr = {k.lower(): v for k, v in h.items()}
    out = [_hit(f"tech {d}: HTTP {code}", f"https://{d}/", f"server={hdr.get('server', '-')} powered-by={hdr.get('x-powered-by', '-')}")]
    hdr_text = " ".join(f"{k}:{v}" for k, v in hdr.items())
    found = [name for name, pat in TECH if re.search(pat, body, re.I) or re.search(pat, hdr_text, re.I)]
    gen = re.search(r'<meta[^>]+name=["\']generator["\'][^>]+content=["\']([^"\']+)', body, re.I)
    if gen:
        found.insert(0, f"generator={gen.group(1)}")
    out.append(_hit(f"stack: {', '.join(found) or '検出なし'}"))
    miss = [x for x in SEC_HEADERS if x not in hdr]
    out.append(_hit(f"セキュリティヘッダ: {'すべてあり' if not miss else '欠落 ' + ', '.join(miss)}"))
    cookies = h.get_all("Set-Cookie") or []
    if cookies:
        bad = [c.split("=")[0] for c in cookies if "secure" not in c.lower() or "httponly" not in c.lower()]
        out.append(_hit(f"cookie {len(cookies)} 個" + (f"（Secure/HttpOnly 不足: {', '.join(bad)}）" if bad else "（Secure/HttpOnly 付き）")))
    return out


# ---- ローカルツールのラッパー（外部には送らない / 自分のファイル用）--------------------------
def k_secrets(t, n, a, core):
    """ローカルのディレクトリ/リポジトリの秘密情報（キー・トークン）漏れを gitleaks で検査。値は伏せる。"""
    path = os.path.abspath(os.path.expanduser(t.strip()))
    if not os.path.isdir(path):
        raise SystemExit(f"osint secrets: ディレクトリではない: {path}")
    exe = _need("gitleaks")
    modes = [["dir", path]] + ([["git", path]] if os.path.isdir(os.path.join(path, ".git")) else [])  # 作業ツリー + 履歴
    rows, errs = [], []
    with tempfile.TemporaryDirectory() as td:
        for i, mode in enumerate(modes):
            rep = os.path.join(td, f"r{i}.json")
            r = _run([exe, *mode, "--redact", "--no-banner", "-f", "json", "-r", rep, "--exit-code", "0"], timeout=900)
            if os.path.exists(rep):
                rows += [dict(x, _mode=mode[0]) for x in json.load(open(rep, encoding="utf-8")) or []]
            elif r.returncode:
                errs.append((r.stderr or r.stdout).strip()[-200:])
    if errs and not rows:
        raise RuntimeError(errs[0])
    label = "+".join(m[0] for m in modes)
    out = [_hit(f"secrets: {len(rows)} 件検出（{label}、値は伏せ字）" if rows else f"secrets: 検出なし（{label}）", "", path)]
    out += [_hit(f"{x.get('RuleID')} {x.get('File')}:{x.get('StartLine')} [{x['_mode']}]", "",
                 f"{x.get('Description', '')} commit={str(x.get('Commit', ''))[:8]}", str(x.get("Date", ""))[:10]) for x in rows]
    return out


def k_exif(t, n, a, core):
    """ファイルに埋め込まれた位置情報・機材・作者などのメタデータ（投稿前に消すべきものの確認）。"""
    path = os.path.expanduser(t.strip())
    if not os.path.isfile(path):
        raise SystemExit(f"osint exif: ファイルではない: {path}")
    r = _run([_need("exiftool"), "-j", "-c", "%.6f", path], timeout=60)
    meta = (json.loads(r.stdout) or [{}])[0]
    want = ("GPSPosition", "GPSLatitude", "GPSLongitude", "Make", "Model", "LensModel", "Software", "CreateDate", "DateTimeOriginal",
            "Artist", "Author", "Creator", "Producer", "Copyright", "OwnerName", "SerialNumber", "BodySerialNumber", "HostComputer")
    got = [(k, meta[k]) for k in want if meta.get(k) not in (None, "")]
    out = [_hit(f"exif {os.path.basename(path)}: 注目フィールド {len(got)} 件" + ("（GPS あり: 公開前に消す）" if any(k.startswith("GPS") for k, _ in got) else ""), "", f"{meta.get('FileType', '')} {meta.get('FileSize', '')}")]
    out += [_hit(f"{k}: {v}") for k, v in got]
    return out


def k_subfinder(t, n, a, core):
    """subfinder（パッシブ）でのサブドメイン列挙。キー不要のソースだけ使われる。"""
    d = _domain(t)
    r = _run([_need("subfinder"), "-d", d, "-silent", "-timeout", "20", "-max-time", "2"], timeout=200)
    names = sorted({x.strip().lower() for x in r.stdout.splitlines() if x.strip()})
    return [_hit(x, f"https://{x}", "subfinder(passive)") for x in names]


# ---- キー必須サービスの OSS / 無料公開データによる代替 -------------------------------------
def _netset(text):
    import ipaddress
    nets = []
    for ln in text.splitlines():
        ln = ln.split(";")[0].split("#")[0].strip()
        if ln:
            try:
                nets.append(ipaddress.ip_network(ln, strict=False))
            except ValueError:
                pass
    return nets


def _in_list(ip, url, label):
    import ipaddress
    addr = ipaddress.ip_address(ip)
    nets = _netset(_get(url, accept="text/plain", timeout=45, ttl=21600))
    hit = next((str(n) for n in nets if addr.version == n.version and addr in n), None)
    return _hit(f"{label}: 掲載あり（{hit}）" if hit else f"{label}: 掲載なし")


def _dnsbl(ip):
    import socket
    rev = ".".join(reversed(ip.split(".")))
    socket.setdefaulttimeout(6)
    out = []
    for zone in ("dnsbl.dronebl.org", "bl.spamcop.net"):
        try:
            out.append(_hit(f"dnsbl {zone}: 掲載あり（{socket.gethostbyname(f'{rev}.{zone}')}）"))
        except OSError:
            out.append(_hit(f"dnsbl {zone}: 掲載なし"))
    return out


def k_rep_ip(ip):
    """AbuseIPDB の代替: FireHOL / Spamhaus DROP / Tor 出口 / DNSBL / OTX（無キーで読める範囲）。"""
    out = []
    for label, url in (("firehol_level1", "https://raw.githubusercontent.com/firehol/blocklist-ipsets/master/firehol_level1.netset"),
                       ("firehol_level2", "https://raw.githubusercontent.com/firehol/blocklist-ipsets/master/firehol_level2.netset"),
                       ("spamhaus_drop", "https://www.spamhaus.org/drop/drop.txt")):
        out += _safe(label, lambda l=label, u=url: [_in_list(ip, u, l)])

    def tor():
        ex = _get("https://check.torproject.org/torbulkexitlist", accept="text/plain", ttl=3600).split()
        return [_hit(f"tor: 出口ノード{'である' if ip in ex else 'ではない'}（出口 {len(ex)} 件と照合）")]
    out += _safe("tor", tor)
    out += _safe("dnsbl", lambda: _dnsbl(ip))

    def otx():
        j = json.loads(_get(f"https://otx.alienvault.com/api/v1/indicators/IPv4/{ip}/general", timeout=20, ttl=3600))
        pulses = j.get("pulse_info", {}).get("count", 0)
        return [_hit(f"otx: reputation={j.get('reputation')} pulse={pulses} 件", f"https://otx.alienvault.com/indicator/ip/{ip}",
                     ", ".join(p.get("name", "") for p in j.get("pulse_info", {}).get("pulses", [])[:3]))]
    return out + _safe("otx", otx)


def k_pdns(t, n, a, core):
    """SecurityTrails の代替: ドメインに紐づく名前と IP（HackerTarget、無料枠 100 回/日）。"""
    d = _domain(t)
    body = _get(f"https://api.hackertarget.com/hostsearch/?q={d}", accept="text/plain", timeout=30, ttl=3600)
    if body.lower().startswith(("error", "api count exceeded")):
        raise RuntimeError(body.strip()[:100])
    rows = [ln.split(",", 1) for ln in body.splitlines() if ln.strip()]
    return [_hit(h, f"https://{h}", f"ip={ip}") for h, ip in (r + [""] * (2 - len(r)) for r in rows)]


def k_rdns(t, n, a, core):
    """同じ IP に同居しているドメイン（リバース IP）。"""
    t = t.strip()
    ip = t if _is_ip(t) else (_resolve(_domain(t)) or [""])[0]
    if not ip:
        raise RuntimeError("IP を解決できなかった")
    body = _get(f"https://api.hackertarget.com/reverseiplookup/?q={ip}", accept="text/plain", timeout=30, ttl=3600)
    if body.lower().startswith(("error", "api count exceeded", "no records")):
        return [_hit(f"rdns {ip}: {body.strip()[:80]}")]
    names = [x.strip() for x in body.splitlines() if x.strip()]
    return [_hit(f"rdns {ip}: 同居 {len(names)} 件")] + [_hit(x, f"https://{x}", ip) for x in names[:n]]


def k_hash(t, n, a, core):
    """VirusTotal の（一部の）代替: CIRCL hashlookup で「既知の正規ファイルか」を引く。悪性判定はしない。"""
    t = t.strip()
    path = os.path.expanduser(t)
    if os.path.isfile(path):
        data = open(path, "rb").read()
        digest = {"sha256": hashlib.sha256(data).hexdigest(), "sha1": hashlib.sha1(data).hexdigest(), "md5": hashlib.md5(data).hexdigest()}
    elif re.fullmatch(r"[0-9a-fA-F]{32}|[0-9a-fA-F]{40}|[0-9a-fA-F]{64}", t):
        digest = {{32: "md5", 40: "sha1", 64: "sha256"}[len(t)]: t.lower()}
    else:
        raise SystemExit("osint hash: ファイルパスか md5/sha1/sha256 を指定")
    kind, val = next(iter(digest.items()))
    out = [_hit(f"{k}: {v}") for k, v in digest.items()]
    code, _, body = _http(f"https://hashlookup.circl.lu/lookup/{kind}/{val.upper()}", headers={"Accept": "application/json"})
    if code == 200:
        j = json.loads(body)
        out.append(_hit(f"CIRCL hashlookup: 既知ファイル {j.get('FileName', '')} ({j.get('source', '')})", "", f"trust={j.get('hashlookup:trust', '-')}"))
    elif code == 404:
        out.append(_hit("CIRCL hashlookup: 未掲載（良性とも悪性とも言えない。マルウェア判定ではない）"))
    else:
        out.append(_hit(f"CIRCL hashlookup: HTTP {code}"))
    return out


def k_pwpass(t, n, a, core):
    """HIBP の Pwned Passwords（無キー、k-匿名: SHA-1 の先頭 5 文字だけ送る）。パスワードは引数でなく入力で渡す。"""
    import getpass
    pw = getpass.getpass("パスワード（表示されない）: ") if sys.stdin.isatty() else sys.stdin.readline().rstrip("\n")
    if not pw:
        raise SystemExit("osint pwpass: 空")
    h = hashlib.sha1(pw.encode()).hexdigest().upper()
    body = _get(f"https://api.pwnedpasswords.com/range/{h[:5]}", accept="text/plain", timeout=20, ttl=0)
    cnt = next((int(c) for suf, _, c in (ln.strip().partition(":") for ln in body.splitlines()) if suf == h[5:]), 0)
    return [_hit(f"pwpass: 漏えいパスワード集に {cnt} 回出現（使い回し禁止）" if cnt else "pwpass: 既知の漏えい集には無い（安全の保証ではない）")]


def k_emails(t, n, a, core):
    """Hunter.io / Phonebook の代替: ドメインのアドレスが公開されているか（GitHub 公開メール + Web 検索の本文から抽出）。"""
    d = _domain(t)
    _gate("emails", d)
    out, found = [], {}

    def gh():
        j = json.loads(_get(f"https://api.github.com/search/users?q={urllib.parse.quote(d)}+in:email&per_page=10", timeout=20, ttl=3600))
        return [_hit(f"github: {u['login']}（公開メールに {d}）", u["html_url"]) for u in j.get("items", [])] or [_hit(f"github: {d} の公開メールを持つユーザーなし")]
    out += _safe("github", gh)

    def web():
        for h in core.search_searxng(f'"@{d}"', 30):
            if not re.match(r"https?://[^/\s]+\.[^/\s]+", h.get("url", "")):  # 広告リダイレクト等を除外
                continue
            for m in re.findall(rf"[\w.+-]+@{re.escape(d)}", f"{h.get('title', '')} {h.get('content', '')}", re.I):
                found.setdefault(m.lower(), h.get("url", ""))
        return [_hit(f"web: {m}", u) for m, u in sorted(found.items())] or [_hit(f"web: 検索結果の本文に @{d} のアドレスは出ていない")]
    return out + _safe("web", web)


# ---- 自分の資産の能動スキャン（Shodan / Censys / ZoomEye の自前版）。同意リスト式 -------------
def k_scan(t, n, a, core):
    """nmap で開放ポートとサービスを調べる（上位 200 ポート）。同意リストの宛先のみ。"""
    import xml.etree.ElementTree as ET
    host = t.strip()
    if not (_is_ip(host) or re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}|localhost", host.lower())):
        raise SystemExit("osint scan: ホスト名か IP を指定")
    _gate("scan", host)
    r = _run([_need("nmap"), "-Pn", "--top-ports", "200", "--open", "-sV", "--version-light", "-T3", "-oX", "-", host], timeout=900)
    root = ET.fromstring(r.stdout)
    out = []
    for p in root.iter("port"):
        st, sv = p.find("state"), p.find("service")
        if st is not None and st.get("state") == "open":
            desc = " ".join(x for x in ((sv.get("name"), sv.get("product"), sv.get("version")) if sv is not None else ()) if x)
            out.append(_hit(f"{p.get('portid')}/{p.get('protocol')} {desc}".strip(), "", host))
    return [_hit(f"scan {host}: 開放 {len(out)} ポート（上位 200 を検査）")] + out


def k_vuln(t, n, a, core):
    """nuclei で既知の脆弱性・設定ミスを検査（-as=技術に応じたテンプレのみ、medium 以上）。同意リストの宛先のみ。"""
    target = t.strip()
    host = re.sub(r"^[a-z]+://", "", target).split("/")[0].split(":")[0]
    _gate("vuln", host)
    url = target if target.startswith("http") else f"https://{target}"
    r = _run([_need("nuclei"), "-u", url, "-as", "-severity", "medium,high,critical", "-jsonl", "-silent", "-duc",
              "-rl", "15", "-c", "10", "-timeout", "10"], timeout=900)
    out = []
    for ln in r.stdout.splitlines():
        try:
            j = json.loads(ln)
        except ValueError:
            continue
        info = j.get("info", {})
        out.append(_hit(f"[{info.get('severity')}] {info.get('name')} ({j.get('template-id')})", j.get("matched-at", ""), ", ".join(info.get("tags", []))[:150]))
    return [_hit(f"vuln {url}: {len(out)} 件" if out else f"vuln {url}: 検出なし（medium 以上、-as テンプレ）")] + out


# ---- 追加: なりすまし・WAF・TLS/ヘッダ評価・過去 URL・画面・CDN ---------------------------------
def _host_of(t):
    return re.sub(r"^[a-z]+://", "", t.strip().lower()).split("/")[0].split(":")[0]


def k_typo(t, n, a, core):
    """dnstwist: 自分のドメインに似せた登録済みドメイン（フィッシング/タイポスクワット）。DNS の問い合わせのみ。"""
    d = _domain(t)
    r = _run([_need("dnstwist"), "--registered", "--format", "json", "--threads", "20", d], timeout=600)
    try:
        rows = [x for x in json.loads(r.stdout) if x.get("fuzzer") != "*original"]
    except ValueError:
        raise RuntimeError((r.stderr or r.stdout).strip()[-200:] or "dnstwist の出力を読めない")
    rows.sort(key=lambda x: (not x.get("dns_mx"), x["domain"]))  # MX がある=メールを出せる=優先
    out = [_hit(f"typo {d}: 似た登録済みドメイン {len(rows)} 件（MX あり {sum(1 for x in rows if x.get('dns_mx'))} 件）")]
    return out + [_hit(x["domain"], f"https://{x['domain']}", f"{x.get('fuzzer')} A={','.join(x.get('dns_a', [])[:2])} "
                       f"MX={','.join(x.get('dns_mx', [])[:2])}") for x in rows]


def k_waf(t, n, a, core):
    """wafw00f: WAF の有無と製品。攻撃風のリクエストを数回送るため同意リストの宛先のみ。"""
    url = t.strip() if t.strip().startswith("http") else f"https://{t.strip()}"
    _gate("waf", _host_of(url))
    r = _run([_need("wafw00f"), "-a", "-f", "json", "-o", "-", url], timeout=300)
    try:
        j = json.loads(r.stdout[r.stdout.index("["):])
    except ValueError:
        raise RuntimeError((r.stderr or r.stdout).strip()[-200:] or "wafw00f の出力を読めない")
    found = [x for x in j if x.get("detected")]
    if not found:
        return [_hit(f"waf {url}: WAF は検出されない（無いとは限らない）")]
    return [_hit(f"waf {url}: {x.get('firewall')}（{x.get('manufacturer')}）", url) for x in found]


def k_cdn(t, n, a, core):
    """cdncheck: IP/ドメインが CDN・WAF・クラウドのどれに属するか（ProjectDiscovery のレンジ表。対象に接続しない）。"""
    host = t.strip() if _is_ip(t.strip()) else _domain(t)
    r = _run([_need("cdncheck"), "-i", host, "-j", "-silent", "-duc"], timeout=120)
    rows = []
    for ln in r.stdout.splitlines():
        try:
            rows.append(json.loads(ln))
        except ValueError:
            continue
    if not rows:
        return [_hit(f"cdn {host}: CDN/WAF/クラウドには該当しない（または解決できない）")]
    return [_hit(f"cdn {host}: {x.get('cdn_name') or x.get('waf_name') or x.get('cloud_name') or '-'}"
                 f"（{'cdn' if x.get('cdn') else 'waf' if x.get('waf') else 'cloud' if x.get('cloud') else '?'}）", "", x.get("ip", "")) for x in rows]


def k_observatory(t, n, a, core):
    """Mozilla Observatory: セキュリティヘッダ等の A〜F 評価（API v2、無キー）。"""
    d = _domain(t)
    code, _, body = _http(f"https://observatory-api.mdn.mozilla.net/api/v2/scan?host={d}", method="POST", data=b"", timeout=60)
    if code != 200:
        raise RuntimeError(f"HTTP {code}: {body[:100]}")
    j = json.loads(body)
    if j.get("error"):
        return [_hit(f"observatory {d}: {j['error']}")]
    return [_hit(f"observatory {d}: グレード {j.get('grade')}（{j.get('score')}/100、テスト {j.get('tests_passed')}/{j.get('tests_quantity')} 合格）",
                 j.get("details_url", ""), f"fail={j.get('tests_failed')} http={j.get('status_code')}", j.get("scanned_at", ""))]


def k_ssllabs(t, n, a, core):
    """Qualys SSL Labs: TLS のグレードと弱点（API v3、無キー）。結果は非公開、キャッシュがあれば即返る。数分かかる。"""
    d = _domain(t)
    base = f"https://api.ssllabs.com/api/v3/analyze?host={d}&publish=off&all=done"
    start, j = time.time(), {}
    for i in range(40):
        code, _, body = _http(base + ("&fromCache=on&maxAge=24" if i == 0 else ""), timeout=60)
        if code == 529 or code == 503:
            time.sleep(30)
            continue
        if code != 200:
            raise RuntimeError(f"HTTP {code}: {body[:100]}")
        j = json.loads(body)
        if j.get("status") in ("READY", "ERROR"):
            break
        time.sleep(10)
        if time.time() - start > 420:
            break
    if j.get("status") == "ERROR":
        return [_hit(f"ssllabs {d}: {j.get('statusMessage')}")]
    if j.get("status") != "READY":
        return [_hit(f"ssllabs {d}: 評価が終わらない（status={j.get('status')}）。時間をおいて再実行（結果は SSL Labs 側にキャッシュされる）")]
    out = []
    for ep in j.get("endpoints", []):
        det = ep.get("details", {})
        flags = [k for k, v in (("heartbleed", det.get("heartbleed")), ("poodle", det.get("poodle")),
                                ("freak", det.get("freak")), ("logjam", det.get("logjam")),
                                ("drown", det.get("drownVulnerable")), ("ticketbleed", det.get("ticketbleed") == 2)) if v]
        protos = ", ".join(f"{p['name']} {p['version']}" for p in det.get("protocols", []))
        out.append(_hit(f"ssllabs {d} [{ep.get('ipAddress')}]: グレード {ep.get('grade', '-')}（TLS 以外の減点後 {ep.get('gradeTrustIgnored', '-')}）",
                        f"https://www.ssllabs.com/ssltest/analyze.html?d={d}&hideResults=on",
                        f"protocols={protos} vuln={','.join(flags) or 'なし'} hsts={bool(det.get('hstsPolicy', {}).get('status') == 'present')}"))
    return out or [_hit(f"ssllabs {d}: エンドポイントなし")]


_INTERESTING = re.compile(r"(\.(env|git|svn|sql|bak|old|orig|zip|tar|gz|7z|log|conf|cfg|ini|pem|key|p12|pfx|swp|map|yml|yaml|htpasswd|DS_Store)(\?|$)"
                          r"|/(\.git|\.svn|\.env|admin|backup|phpinfo|debug|staging|internal|swagger|actuator|server-status|wp-config|phpmyadmin)(/|\?|$))", re.I)


def k_urls(t, n, a, core):
    """gau + waybackurls: Wayback / Common Crawl / OTX / urlscan に残る過去の URL。消し忘れ（.env、.git、バックアップ、管理画面）を拾う。対象には接続しない。"""
    import subprocess
    from concurrent.futures import ThreadPoolExecutor
    d = _domain(t)
    urls, errs = set(), []
    limit = int(os.environ.get("OSINT_URLS_TIMEOUT", "120"))  # Wayback が遅い/落ちている時でも止まらない

    def one(label, cmd):
        try:
            return label, subprocess.run(cmd, capture_output=True, text=True, timeout=limit).stdout, None
        except subprocess.TimeoutExpired as e:  # 打ち切り: それまでに出た分を使う
            raw = e.stdout or b""
            return label, raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw, f"{label}: {limit} 秒で打ち切り"
    jobs = [("gau", [_need("gau"), "--threads", "3", "--timeout", "30", "--providers", "wayback,commoncrawl,otx,urlscan", d]),
            ("waybackurls", [_need("waybackurls"), d])]
    with ThreadPoolExecutor(2) as ex:
        for label, out, err in ex.map(lambda j: one(*j), jobs):
            urls.update(x.strip() for x in out.splitlines() if x.startswith("http"))
            if err:
                errs.append(f"{err}、{sum(1 for x in out.splitlines() if x.startswith('http'))} 件取得")
    if not urls:
        return [_hit(f"urls {d}: 過去の URL が見つからない" + (f"（{'; '.join(errs)}）" if errs else ""))]
    hot = sorted(u for u in urls if _INTERESTING.search(u))
    exts = {}
    for u in urls:
        m = re.search(r"\.([a-z0-9]{1,5})$", urllib.parse.urlsplit(u).path, re.I)
        if m:
            exts[m.group(1).lower()] = exts.get(m.group(1).lower(), 0) + 1
    out = [_hit(f"urls {d}: 過去の URL {len(urls)} 件、うち要確認 {len(hot)} 件" + (f"（{'; '.join(errs)}）" if errs else ""), "",
                "拡張子: " + ", ".join(f"{k}={v}" for k, v in sorted(exts.items(), key=lambda kv: -kv[1])[:10]))]
    return out + [_hit(f"要確認: {u[:150]}", u) for u in hot[:max(n, 30)]]


def k_shot(t, n, a, core):
    """gowitness: ページのスクリーンショット（Chrome で 1 回開く）。保存先は ~/.cache/websearch-osint/shots。"""
    url = t.strip() if t.strip().startswith("http") else f"https://{_domain(t)}"
    shots = os.path.expanduser("~/.cache/websearch-osint/shots")
    os.makedirs(shots, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        jl = os.path.join(td, "r.jsonl")
        r = _run([_need("gowitness"), "scan", "single", "-u", url, "-s", shots, "--write-jsonl", "--write-jsonl-file", jl,
                  "--skip-html", "--skip-network-logs", "-T", "45", "--delay", "2", "-q"], timeout=180)
        rows = [json.loads(x) for x in open(jl, encoding="utf-8")] if os.path.exists(jl) else []
    if not rows:
        raise RuntimeError((r.stderr or r.stdout).strip()[-200:] or "gowitness が結果を出さない")
    x = rows[0]
    path = os.path.join(shots, x["file_name"]) if x.get("file_name") else ""
    return [_hit(f"shot {url}: HTTP {x.get('response_code')} {x.get('title', '')[:80]}", x.get("final_url", url),
                 f"saved={path} failed={x.get('failed')} {x.get('failed_reason', '')}")]


# ---- 追加: コード側の点検（ローカル）---------------------------------------------------
def k_sast(t, n, a, core):
    """semgrep: ローカルのコードの脆弱な書き方・秘密情報（レジストリの p/default。メトリクスは送らない）。"""
    path = os.path.abspath(os.path.expanduser(t.strip()))
    if not os.path.isdir(path):
        raise SystemExit(f"osint sast: ディレクトリではない: {path}")
    r = _run([_need("semgrep"), "scan", "--config", "p/default", "--metrics=off", "--json", "--quiet", "--disable-version-check", path], timeout=900)
    try:
        j = json.loads(r.stdout)
    except ValueError:
        raise RuntimeError((r.stderr or r.stdout).strip()[-200:] or "semgrep の出力を読めない")
    rows = j.get("results", [])
    errs = len(j.get("errors", []))
    rank = {"ERROR": 0, "WARNING": 1, "INFO": 2}
    rows.sort(key=lambda x: rank.get(x["extra"].get("severity"), 3))
    out = [_hit(f"sast: {len(rows)} 件（p/default）" + (f"、解析エラー {errs} 件" if errs else ""), "", path)]
    return out + [_hit(f"[{x['extra'].get('severity')}] {x['check_id'].rsplit('.', 1)[-1]} {os.path.relpath(x['path'], path)}:{x['start']['line']}",
                       "", x["extra"].get("message", "")) for x in rows]


def k_dsecrets(t, n, a, core):
    """detect-secrets: gitleaks（secrets）と別のルールで秘密情報を検査。作業ツリー全体（未追跡も）。値は出さない。"""
    path = os.path.abspath(os.path.expanduser(t.strip()))
    if not os.path.isdir(path):
        raise SystemExit(f"osint dsecrets: ディレクトリではない: {path}")
    r = _run([_need("detect-secrets"), "scan", "--all-files", "."], timeout=600, cwd=path)  # 相対パスで出させる
    try:
        res = json.loads(r.stdout).get("results", {})
    except ValueError:
        raise RuntimeError((r.stderr or r.stdout).strip()[-200:] or "detect-secrets の出力を読めない")
    rows = [(f, x) for f, xs in res.items() for x in xs]
    out = [_hit(f"dsecrets: {len(rows)} 件検出（値は表示しない）" if rows else "dsecrets: 検出なし", "", path)]
    return out + [_hit(f"{x['type']} {f}:{x.get('line_number')}", "", "hashed_secret=" + x.get("hashed_secret", "")[:8]) for f, x in rows]


# ---- 追加: 同意リスト式（能動・個人）-----------------------------------------------------
def k_zap(t, n, a, core):
    """OWASP ZAP baseline（パッシブスキャン + 1 分のスパイダー）を container で実行。同意リストの宛先のみ。"""
    url = t.strip() if t.strip().startswith("http") else f"https://{t.strip()}"
    _gate("zap", _host_of(url))
    img = os.environ.get("OSINT_ZAP_IMAGE", "ghcr.io/zaproxy/zaproxy:stable")
    with tempfile.TemporaryDirectory(dir=os.path.expanduser("~/.cache")) as td:
        os.chmod(td, 0o777)
        r = _run([_need("container"), "run", "--rm", "-v", f"{td}:/zap/wrk:rw", img, "zap-baseline.py", "-t", url, "-J", "r.json", "-m", "1", "-I"], timeout=1200)
        rep = os.path.join(td, "r.json")
        if not os.path.exists(rep):
            raise RuntimeError((r.stderr or r.stdout).strip()[-300:] or "ZAP がレポートを出さない")
        j = json.load(open(rep, encoding="utf-8"))
    alerts = [al for s in j.get("site", []) for al in s.get("alerts", [])]
    alerts.sort(key=lambda x: -int(x.get("riskcode", 0)))
    out = [_hit(f"zap {url}: アラート {len(alerts)} 件（baseline、パッシブ）", "", f"ZAP {j.get('@version', '')}")]
    return out + [_hit(f"[{x.get('riskdesc')}] {x.get('name')}", "", f"instances={x.get('count')} cwe={x.get('cweid')}") for x in alerts]


def k_maigret(t, n, a, core):
    """Maigret: ユーザー名が存在するサイトと、公開プロフィールから取れる項目（上位 500 サイト）。同意リストの宛先のみ。"""
    user = t.strip().lstrip("@")
    if not re.fullmatch(r"[\w.-]{2,40}", user):
        raise SystemExit("osint maigret: ユーザー名として不正")
    _gate("maigret", user)
    with tempfile.TemporaryDirectory() as td:
        r = _run([_need("maigret"), user, "--top-sites", "500", "--timeout", "12", "--retries", "1", "--no-progressbar", "--no-color",
                  "--no-autoupdate", "-J", "simple", "-fo", td], timeout=900)
        files = [os.path.join(dp, f) for dp, _, fs in os.walk(td) for f in fs if f.endswith(".json")]
        if not files:
            raise RuntimeError((r.stderr or r.stdout).strip()[-200:] or "maigret がレポートを出さない")
        j = json.load(open(files[0], encoding="utf-8"))
    rows = [(site, v) for site, v in j.items() if isinstance(v, dict) and v.get("status", {}).get("status") == "Claimed"]
    out = [_hit(f"maigret {user}: {len(rows)} サイトで存在（同名の別人は区別できない）")]
    for site, v in sorted(rows):
        ids = v.get("status", {}).get("ids") or {}
        extra = ", ".join(f"{k}={str(val)[:40]}" for k, val in list(ids.items())[:4])
        out.append(_hit(f"{site}", v.get("url_user", ""), extra))
    return out


def k_phoneinfoga(t, n, a, core):
    """PhoneInfoga: 番号の国・キャリア・回線種別（ローカルスキャナ）。同意リストの番号のみ。"""
    raw = t.strip()
    _gate("phoneinfoga", raw)
    num = ("+" + re.sub(r"\D", "", raw)) if raw.startswith("+") else raw
    r = _run([_need("phoneinfoga"), "scan", "-n", num], timeout=180)
    text = re.sub(r"\x1b\[[0-9;]*m", "", r.stdout + r.stderr)
    if "Error" in text and "Results for" not in text:
        raise RuntimeError(text.strip()[-200:])
    out, sect, links = [_hit(f"phoneinfoga {num}")], "", {}
    for ln in text.splitlines():
        x = ln.strip()
        if x.startswith("Results for"):
            sect = x[len("Results for"):].strip()
        elif x.startswith("URL:"):
            links.setdefault(sect, []).append(x[4:].strip())
        elif x and not x.endswith(":") and not x.startswith("Running scan"):
            out.append(_hit(f"[{sect}] {x}"[:200]))
    for sc, urls in links.items():  # googlesearch は検索リンクを作るだけ。ツールは取得しない（手動で開く用）
        out.append(_hit(f"{sc}: 検索リンク {len(urls)} 件（取得はしない。手動で開く用）", urls[0], ""))
    return out + [_hit("注: 追加情報は検索リンクのみ。国・種別は `osint phone` の方が詳しい")]


KINDS = {"subdomains": k_subdomains, "dns": k_dns, "rdap": k_rdap, "asn": k_asn,
         "wayback": k_wayback, "urlscan": k_urlscan, "cert": k_cert, "expiry": k_expiry, "ip": k_ip,
         "email": k_email, "phone": k_phone, "name": k_name, "ghunt": k_ghunt, "sherlock": k_sherlock,
         "bgp": k_bgp, "rep": k_rep, "bucket": k_bucket, "crypto": k_crypto, "ransom": k_ransom, "mac": k_mac,
         "pdns": k_pdns, "rdns": k_rdns, "hash": k_hash, "pwpass": k_pwpass, "emails": k_emails,
         "scan": k_scan, "vuln": k_vuln, "tech": k_tech, "secrets": k_secrets, "exif": k_exif, "subfinder": k_subfinder,
         "typo": k_typo, "waf": k_waf, "cdn": k_cdn, "observatory": k_observatory, "ssllabs": k_ssllabs, "urls": k_urls,
         "shot": k_shot, "sast": k_sast, "dsecrets": k_dsecrets, "zap": k_zap, "maigret": k_maigret, "phoneinfoga": k_phoneinfoga}
ALL = ("subdomains", "dns", "rdap", "urlscan")
DATED = ("subdomains", "wayback", "urlscan")
FULL = ("dns", "rdap", "asn", "cert", "expiry", "ip", "email", "phone", "name", "ghunt", "sherlock", "pdns", "rdns", "hash", "pwpass", "emails", "scan", "vuln", "bgp", "rep", "bucket", "crypto", "ransom", "mac", "tech", "secrets", "exif",
        "typo", "waf", "cdn", "observatory", "ssllabs", "shot", "sast", "dsecrets", "zap", "maigret", "phoneinfoga")  # 件数でなく全件返す（少数で意味が揃っているため）


def register(reg):
    def h_osint(a, core):
        n = a.max or core.CONFIG["max_results"]
        kinds = ALL if a.kind == "all" else (a.kind,)
        out = []
        for k in kinds:
            try:
                hits = KINDS[k](a.target, max(n, 20) if a.kind == "all" else n, a, core)
            except SystemExit:
                raise
            except Exception as e:  # 1 種別の失敗で全体を落とさない
                print(f"osint[{k}]: {type(e).__name__}: {e}", file=sys.stderr)
                continue
            if k in DATED:
                hits = core.date_filter(hits, _range(a, core))
            for h in (hits if k in FULL else hits[:n]):
                h["engine"] = k
                out.append(h)
        return out

    reg.command("osint", h_osint,
                help="passive OSINT on domains/IPs (crt.sh, DoH, RDAP, RIPEstat, Wayback, urlscan, GHunt[consent-listed only])",
                positionals=[("kind", {"choices": [*KINDS, "all"]}), ("target", {})])
