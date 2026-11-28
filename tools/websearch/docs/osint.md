# websearch osint — 自己点検・許可済み対象向けの OSINT addon

`examples/plugin_osint.py`（43 種別）。`websearch osint <kind> <target>` が生える。
キー（API トークン）は不要。使うのは公開 API・無料の公開フィード・ローカルの OSS ツールだけ（GitHub は任意で `GITHUB_TOKEN`）。

## 導入

```bash
ln -s <repo>/tools/websearch/examples/plugin_osint.py ~/.config/websearch/plugins/osint.py
websearch osint --help
```

| 依存 | 使う種別 | 入れ方 |
|---|---|---|
| `phonenumbers`（websearch の venv） | `phone` | `uv pip install --python ~/.local/share/uv/tools/websearch/bin/python phonenumbers`（websearch を入れ直すと消える） |
| `ghunt`（要 `ghunt login`） | `ghunt` | `uv tool install ghunt` |
| `sherlock` | `sherlock` | `uv tool install sherlock-project` |
| `gitleaks` / `exiftool` / `subfinder` / `nmap` / `nuclei` | `secrets` / `exif` / `subfinder` / `scan` / `vuln` | nix / brew |
| `dnstwist` / `wafw00f` / `detect-secrets` / `maigret` | `typo` / `waf` / `dsecrets` / `maigret` | `uv tool install dnstwist --with dnspython --with tldextract` など（上の `XDG_DATA_HOME` の注記を参照） |
| `gau` / `waybackurls` / `gowitness` / `cdncheck` | `urls` / `shot` / `cdn` | nix、または `GOBIN=~/.local/bin go install github.com/tomnomnom/waybackurls@latest` など。`shot` は Chrome が必要 |
| `semgrep` / `phoneinfoga` | `sast` / `phoneinfoga` | nix / brew |
| `container`（Apple）+ `ghcr.io/zaproxy/zaproxy:stable`（約 1.7GB） | `zap` | `container image pull ghcr.io/zaproxy/zaproxy:stable` |
| SearXNG（`127.0.0.1:8484`） | `email` `phone` `name` `emails` の Web 露出 | `container` の `searxng-lite` |

> `uv tool install` を素のまま実行すると、環境変数 `XDG_DATA_HOME` の影響で `~/.pkg` に入ることがある。
> その場合は `XDG_DATA_HOME=$HOME/.local/share UV_TOOL_BIN_DIR=$HOME/.local/bin uv tool install …` で入れ直す。

## 種別一覧

### ドメイン・インフラ（パッシブ）
| コマンド | 内容 | データ源 |
|---|---|---|
| `subdomains <d>` | 証明書透明性ログからサブドメイン | crt.sh |
| `dns <d>` | A / AAAA / MX / NS / TXT / CAA | Cloudflare DoH |
| `rdap <d\|IP>` | 登録情報・期限・レジストラ | rdap.org |
| `asn <IP\|AS番号>` | 所属 AS | RIPEstat |
| `bgp <AS\|IP>` | 広告プレフィックス、上流/下流 AS | RIPEstat |
| `wayback <d>` | URL 履歴（`--since/--until` が効く） | web.archive.org CDX |
| `urlscan <d>` | 公開スキャン履歴 | urlscan.io（`page.domain:` で検索） |
| `pdns <d>` | 名前と IP の対応 | HackerTarget（無料枠 100 回/日） |
| `rdns <IP\|d>` | 同じ IP に同居するドメイン | HackerTarget |
| `ip <me\|IP\|d>` | 開放ポート・既知脆弱性・所属。`me` は自分の公開 IP | Shodan InternetDB + RIPEstat |
| `rep <IP\|d>` | 評判（AbuseIPDB の代替） | GreyNoise community / FireHOL L1・L2 / Spamhaus DROP / Tor 出口 / DNSBL / OTX / OpenPhish |
| `subfinder <d>` | パッシブ列挙（キー不要のソースのみ） | ローカル subfinder |
| `typo <d>` | 自ドメインに似せた登録済みドメイン（MX ありを先頭に。フィッシング/タイポスクワット） | ローカル dnstwist（DNS 問い合わせのみ） |
| `cdn <IP\|d>` | CDN / WAF / クラウドの判定 | ローカル cdncheck（レンジ表照合。対象に接続しない） |
| `urls <d>` | 過去の公開 URL。`.env` `.git` バックアップ `admin` などを「要確認」に分けて出す | gau + waybackurls（`OSINT_URLS_TIMEOUT` 秒で打ち切り、既定 120） |

### 期限・証明書・Web の見え方（対象に直接接続）
| コマンド | 内容 | 接続 |
|---|---|---|
| `cert <d[:port]>` | 証明書の期限（残り日数）・発行元・SAN。期限切れでも読む | TLS ハンドシェイクのみ |
| `expiry <d>` | ドメイン期限（RDAP）+ 証明書期限を残り日数で | 上に同じ |
| `tech <d>` | 技術スタック、セキュリティヘッダ欠落、cookie の Secure/HttpOnly | トップページに GET 1 回 |
| `observatory <d>` | セキュリティヘッダ等の A〜F 評価 | Mozilla Observatory API v2（無キー） |
| `ssllabs <d>` | TLS のグレードと既知脆弱性（非公開で依頼。キャッシュがあれば即、無ければ数分） | Qualys SSL Labs API v3（無キー） |
| `shot <URL\|d>` | スクリーンショット（`~/.cache/websearch-osint/shots` に保存） | ローカル gowitness + Chrome（1 回開く） |
| `bucket <名前>` | S3 / GCS の存在と一覧公開の有無（名前の総当たりはしない） | 各バケットに GET 1 回 |

### 同意リスト式（個人・能動スキャン）
`~/.config/websearch/osint-consent.txt` に載っている宛先にしか動かない。1 行 1 件、`#` でコメント。
載せるのは**自分の宛先か、本人・管理者の許可を得た宛先だけ**。電話番号は下 10 桁で比較する（`090-…` と `+81 90-…` は同一扱い）。
自己申告式で、技術的な本人確認はしない。

| コマンド | 内容 |
|---|---|
| `email <addr>` | MX/SPF/DMARC、Gravatar、漏えい（XposedOrNot）、GitHub 公開メール、Web 露出 |
| `phone <番号>` | 国・種別・タイムゾーン（キャリアは番号ポータビリティで空になりがち）+ Web 露出。`OSINT_PHONE_REGION` で既定の国（既定 JP） |
| `name "<氏名>"` | Web 露出 + GitHub の氏名一致 |
| `emails <d>` | ドメインのアドレスが公開されているか（GitHub 公開メール + 検索結果の本文から抽出） |
| `ghunt <addr>` | GHunt。Google アカウントの公開情報（プロフィール、カレンダー、Maps） |
| `sherlock <ユーザー名>` | ユーザー名が存在するサイト一覧（同名の他人は区別できない。Discord などは誤検知あり） |
| `waf <URL>` | WAF の有無と製品（攻撃風のリクエストを数回送る） | ローカル wafw00f |
| `zap <URL>` | ZAP baseline（パッシブスキャン + 1 分のスパイダー）。アラートを危険度順に | ZAP を `container` で実行 |
| `maigret <ユーザー名>` | 上位 500 サイトの存在と、公開プロフィールから取れる項目。`sherlock` の補強（同名の別人・誤検知あり） | ローカル maigret |
| `phoneinfoga <番号>` | 番号の国内表記・E164 と、検索用リンク。国・種別は `phone` の方が詳しい | ローカル phoneinfoga |
| `scan <host>` | nmap（上位 200 ポート、`-sV`）。Shodan / Censys / ZoomEye の自前版 |
| `vuln <URL>` | nuclei（`-as`、medium 以上）。**実際の検出は未検証** |

### その他（キー不要・ローカル含む）
| コマンド | 内容 |
|---|---|
| `crypto <BTC\|ETH>` | 残高・取引数・直近の取引（blockchain.info / publicnode の ETH RPC） |
| `ransom "<社名>"` | ランサムウェアのリーク掲載に載っていないか（ransomware.live） |
| `mac <MAC\|OUI>` | ベンダー（macvendors） |
| `hash <ファイル\|ハッシュ>` | CIRCL hashlookup。**既知の正規ファイルかを引くだけで、悪性判定ではない** |
| `pwpass -` | Pwned Passwords（SHA-1 先頭 5 文字のみ送信）。パスワードは引数でなく入力で渡す |
| `secrets <dir>` | gitleaks で作業ツリー + git 履歴を検査。値は伏せる |
| `sast <dir>` | semgrep（`p/default`）でコードの危険な書き方を検出。メトリクスは送らない | ローカル semgrep（ルールはレジストリから取得） |
| `dsecrets <dir>` | detect-secrets で秘密情報を検査（gitleaks と別ルール、未追跡ファイルも）。値は出さない | ローカル detect-secrets |
| `exif <file>` | 埋め込み GPS・機材・作者（投稿前の確認） |
| `all <d>` | `subdomains` `dns` `rdap` `urlscan` を一括（直接接続や個人向けは含まない） |

共通オプション: `--format {text,json,jsonl,csv}` `-n` `--since/--until/--time`（日付つきの種別: subdomains / wayback / urlscan）。

## 設計方針
- 既定はパッシブ（公開データの読み取り）。対象に触れる種別は上の表のとおり限定し、`scan` / `vuln` は同意リスト必須。
- 個人に結びつく種別（email / phone / name / emails / ghunt / sherlock / maigret / phoneinfoga）と、対象にリクエストを送る能動種別（scan / vuln / waf / zap）は同意リスト必須。
- 検索エンジン経由の「Web 露出」は、曖昧一致の結果から本文/タイトルに文字列が実在し、URL が正常なものだけを残す（広告リダイレクト `http:///go/v1/...` を除外）。
- 取得失敗は 1 行のヒット（`[source] 取得失敗: …`）にして他を続ける。`429/502/503/504` は `Retry-After` に従って再試行、結果は 10 分キャッシュ（`~/.cache/websearch-osint`）。

## 入れなかったもの（理由）
- **キーが必要**（「GitHub 以外はトークン不要」の方針に反する）: Shodan 本体、Censys、ZoomEye、FOFA、BinaryEdge、Onyphe、Netlas、VirusTotal、AbuseIPDB、HIBP のメール検索、Hunter.io、SecurityTrails、IntelX、DeHashed、WiGLE、Etherscan、PublicWWW、BuiltWith。代わりに上表の無キー版を用意（`rep` `pdns` `pwpass` `hash` `emails` `scan` `vuln`）。
- **キーが要るので見送り**: asnmap（ProjectDiscovery の PDCP API キーを要求する）。AS や CIDR の把握は `asn` / `bgp`（RIPEstat）で代替。
- **OSS で代われないもの**: WiGLE（クラウドソースの位置データそのものが価値）、漏えいデータの全文検索（IntelX / DeHashed）、VirusTotal のマルウェア判定（ClamAV / YARA が未導入。入れれば `hash` に足せる）。
- **方針として入れない**: PimEyes（顔認識で人物を特定する）、Holehe（第三者サービスのログイン/リセット処理を叩いて登録有無を探る）。
- **別の枠が合う**: grep.app / GitHub Search → `websearch code`、Ahmia / Tor → `websearch onion`、Wayback / urlscan → 実装済み。
- **画面前提**: Maltego、Hunchly、Obsidian、Google Earth、Sentinel Hub、逆画像検索、フライト/船舶トラッカーなど。

## 既知の制限と不具合の履歴
| 事象 | 原因 | 対応 |
|---|---|---|
| `urlscan` に無関係なサイトが混ざる | `q=domain:` は他ドメインの参照先にも一致 | `q=page.domain:` に変更 |
| `subdomains` が 502 | crt.sh の一時障害 | 再試行（最大 3 回）。復旧後に確認 |
| `subdomains` にメールアドレスが混ざる | 証明書の SAN に email が入る | `@` を含むものを除外、`d` か `*.d` のみ残す |
| `wayback` が遅い（3 件で約 55 秒） | CDX の `/*` + `collapse=urlkey` が重い | 未対応（`matchType=domain` が候補） |
| `wayback` が空 | Internet Archive の「Temporarily Offline」 | 外部障害。復旧後に確認 |
| `ghunt` が Maps で落ちる | GHunt 2.3.4 が `google.com/locationhistory/preview/mas` の HTTP 400 を JSON として読む | `ghunt/helpers/gmaps.py` で「200 以外は failed」にパッチ（**GHunt 更新で消える**）。さらに `--json` が出ない場合に備え、標準出力のパースにフォールバック |
| `ghunt` のレビュー統計が空 | 上と同じエンドポイントが使えない（GHunt は IP ブロックと表示） | 未解決。プロフィールとカレンダーは取得できる |
| `sherlock` を `uv tool install` すると `~/.pkg` に入る | 環境変数 `XDG_DATA_HOME` | 導入の注記のとおり入れ直し |
| ETH 残高が取れない | `cloudflare-eth.com` が結果を返さない / `eth.blockscout.com` に接続できない | `ethereum-rpc.publicnode.com` に変更 |
| `rep` が IPv6 で HTTP 400 | GreyNoise community は IPv4 のみ | IPv6 はスキップ |
| `secrets` が履歴だけでは未コミットの秘密を見逃す | gitleaks の `git` モードは履歴のみ | `dir` + `git` の両方を実行 |
| `urls` が何も返さない | gau の既定プロバイダ 4 つのうち、Wayback は遅い/不安定、Common Crawl と urlscan は 0 件。実際に返るのは OTX（約 970 件/40 秒） | Wayback と OTX は並列で走らせ、打ち切り時は途中結果を使う。`OSINT_URLS_TIMEOUT` で調整 |
| `dnstwist` が DNS 機能の警告を出す | `dnspython` が無い | `--with dnspython --with tldextract` で入れ直し |
| `dsecrets` が相対パスでなく `../../private/tmp/...` を出す | `/tmp` が `/private/tmp` へのシンボリックリンク | 対象ディレクトリを cwd にして `.` を渡す |
| `shot` の保存先が空 | gowitness の JSON のキーは `screenshot` でなく `file_name` | `file_name` を使う |
| `zap` のイメージ取得が `HTTP2 ProtocolError` で失敗（2 回） | 1.7GB の取得中、展開直前に接続断 | 再実行で取得済みブロブが使われ、展開まで完走 |
| `zap` が localhost を見られない | `container` は別 VM（localhost は VM 自身） | ホスト側は `192.168.64.1` で指定 |
| `secrets` が AWS のサンプルキーを検出しない | gitleaks が公式ドキュメントのキーを許可リスト化 | 仕様。実キー形式（例: `ghp_…`）で検出を確認済み |

## 検証した範囲
- **実測で確認**: `dns` `rdap` `asn` `urlscan` `subdomains` `wayback`（`--since 2y`）`cert`（期限切れの `expired.badssl.com` を含む）`expiry` `ip me` `email`（自分のアドレス）`ghunt`（自分のアドレス）`sherlock`（自分の GitHub ユーザー名）`bgp` `rep` `bucket`（存在しない名前）`crypto`（BTC / ETH）`ransom` `mac` `tech` `secrets`（ダミーの GitHub トークンで検出）`exif`（`package.json` のみ）`subfinder` `pdns` `rdns` `hash` `pwpass` `scan`（localhost）`emails`。
- **ダミー値でのみ確認**: `phone`（形式の例の番号）、`name`（架空の名前）。
- **動作は確認、検出は未検証**: `vuln`（localhost で「検出なし」を確認しただけ）、`exif`（GPS つき写真は未試験）。
- **新 12 種別の実測**: `typo`（mozilla.org: 26 件）`cdn` `observatory`（mozilla.org: B+）`ssllabs`（mozilla.org: A）`urls`（mozilla.org: 40,092 件、gau 打ち切り）`shot`（example.com）`sast`（examples/: 9 件）`dsecrets`（ダミートークンで検出）`zap`（ローカルのテストサイト: 9 件、約 70 秒）`maigret`（自分のユーザー名: 8 サイト、33 秒）`phoneinfoga`（例示番号）。
- **同意リストの拒否のみ確認**: `waf`（localhost で「検出なし」、WAF の検出例は未検証。事前の単発確認で cloudflare.com を検出）。
- **未検証**: `osint all` の再実行、`maigret` の誤検知率（Discord / FilmWeb / Fredmiranda は存在しない可能性が高い）。

## 使い方の例（自己点検）
```bash
echo "me@example.com" >> ~/.config/websearch/osint-consent.txt   # 自分のものだけ
websearch osint expiry mydomain.com        # 期限切れを防ぐ
websearch osint tech mydomain.com          # ヘッダ欠落・cookie 属性
websearch osint ip me                      # 自分の公開 IP は何が見えているか
websearch osint email me@example.com      # 漏えい・Web 露出
websearch osint ghunt me@example.com      # Google 側で公開されているもの（カレンダーが公開になっていないか）
websearch osint secrets ~/proj             # 秘密情報の混入
websearch osint exif photo.jpg             # 投稿前の GPS
```
