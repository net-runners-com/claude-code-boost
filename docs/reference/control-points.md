# 独自パラメータを効かせる場所 — 制御点の 5 層と強さ

**計測日**: 2026-11-03 / **対象**: Claude Code 2.1.289 / Claude for Desktop 4.4212.0
**計測方法**: `bin/claude-trace`（mitmproxy で TLS 終端）／`tools/paramproxy/translate.py`（書き換えアドオン）／
MDM plist を実際に設置（`desktop/bin/probe-setup`、撤去済み）／バイナリの文字列抽出

関連: リクエストのフィールドとモデルカタログは `claude-code-request-params.md`、
デスクトップ側の managed settings は `desktop/README.md` §4、
フックの実装例と落とし穴は `policies/README.md`。

ラベル: `[実測]` 動かして確認 / `[静的]` バイナリを読んだだけ / `[未検証]`。

---

## 0. 前提: API ボディにパラメータは足せない [実測]

`CLAUDE_CODE_EXTRA_BODY` で未定義のフィールド名を入れると、ボディには載るが API が弾く。

```
CLAUDE_CODE_EXTRA_BODY='{"zzz_my_param":123}'
→ HTTP 400  "zzz_my_param: Extra inputs are not permitted"
```

したがって「独自パラメータ」は、**それを読んで解釈する層を自分で持つ**ことでしか成立しない。
以下はその層の一覧。

---

## 1. 結論: 強さの順位

| 順位 | 層 | 無効化できるか | fail の向き | 変えられるもの |
|:--:|---|---|---|---|
| **1** | **managed settings（MDM plist / managed-settings.json）の `egressProxyUrl` ＋ 自前プロキシ** | **セッション側から不可**（root 必須） | **fail-closed** | リクエスト・レスポンスの全部 |
| 2 | 自前プロキシ単体（`ANTHROPIC_BASE_URL`） | env を触れる人は外せる | fail-closed | 同上 |
| 3 | フック / function hooks・プラグイン | 設定ソースで外せる | **fail-open**（実測） | ローカルのツール実行 |
| 4 | `CLAUDE_CODE_EXTRA_METADATA` / `ANTHROPIC_CUSTOM_HEADERS` | env | — | 何も（乗るだけ） |
| 5 | skill / output style / CLAUDE.md / スラッシュコマンド | いつでも | — | モデルの作法（確率のみ） |

**ただし「一番強い」は一つではない。** 止めたいものによって層が変わる（§7）。

---

## 2. 層1: 自前プロキシ — 推論に効かせる唯一の手 [実測]

`ANTHROPIC_BASE_URL` を自分のプロキシに向け、**独自名を受け取って消し、API 合法なフィールドへ
翻訳してから上流に送る**。実装は `tools/paramproxy/translate.py`（mitmdump アドオン、約 50 行）。

```bash
mitmdump -q --listen-host 127.0.0.1 --listen-port 8093 \
  --mode reverse:https://api.anthropic.com -s tools/paramproxy/translate.py

ANTHROPIC_BASE_URL=http://127.0.0.1:8093 \
CLAUDE_CODE_EXTRA_BODY='{"zzz_my_param":0.98}' \
claude -p 'say OK' --model claude-haiku-4-5
```

結果:

```
zzz_my_param=0.98 -> top_p=0.98
<- 200
OK
```

**翻訳なしでは同じ `zzz_my_param` が 400 だった。** 到達までに踏んだ失敗も情報になる:

| 試行 | 結果 |
|---|---|
| 翻訳なし | 400 `zzz_my_param: Extra inputs are not permitted` |
| `--mode reverse` を付けず素の proxy モード | レスポンスが返らず 10 回リトライ。**`ANTHROPIC_BASE_URL` に向けるなら reverse モード必須** |
| `zzz_my_param=0.9` → `top_p=0.9` | 400 `top_p must be greater than or equal to 0.95 or unset when thinking is enabled` |
| ＋ `X-My-Effort: low` → `output_config.effort` | 400 `This model does not support the effort parameter`（haiku-4-5 の capabilities に `effort` が無い。**カタログの予測どおり**） |
| `zzz_my_param=0.98` のみ | **200 / "OK"** |

### 2.1 なぜ強いか [実測]

| 性質 | 根拠 |
|---|---|
| 全リクエストを通る | `CLAUDE_CODE_EXTRA_BODY` は**メインのクエリ経路だけ**（同一セッションの補助クエリ = sonnet-4-5 のタイトル生成等には入らなかった）。プロキシは全 `/v1/messages` を見た |
| fail-closed | reverse モードを付け忘れた回は通信が成立せずリトライで停止。プロキシが落ちれば通信も落ちる |
| 書き換えの自由度 | ボディ・ヘッダ・system を任意に変更できる。読む方向にも使える（`claude-code-egress.md` は全部これで作った） |

### 2.2 できないこと

**ローカルのツール実行は見えない。** `Read(.env)` や `Bash` は API 往復の外で起きるので、
プロキシでは止められない。そこは層3 の仕事。

---

## 3. 層1+: managed settings で固定する [実測]

プロキシを env で指定している限り、env を触れる人は外せる。**managed settings の
`egressProxyUrl`** で固定すると、セッション側に拒否権が無くなる。

MDM 管理されていないマシンに root で plist を置いただけで 1p アカウントでも採用された:

```
設置前: [managedConfig] configuration at launch { type: 'none',    remote: false, managedKeys: [] }
設置後: [managedConfig] configuration at launch { type: 'managed', remote: false,
          managedKeys: [ 'disableAutoUpdates','isLocalDevMcpEnabled',
                         'blockReadsOutsideWorkingDirectories','egressProxyUrl' ] }
        [egress-proxy] pinned to fixed proxy at 127.0.0.1:8092; OS proxy settings ignored
```

- 読み先: `/Library/Managed Preferences/com.anthropic.claudefordesktop.plist`（machine / user）、
  CLI は `/Library/Application Support/ClaudeCode/managed-settings.json`
- 優先順位はバイナリの文言どおり **server-managed > MDM > managed-settings.json**、最上位の 1 つだけ
- `--setting-sources` の対象外なので、`project,local` に絞っても効く
- **`OS proxy settings ignored`** と明記される＝ユーザーのプロキシ設定で迂回できない
- 裏返すと、**root を取れる側は同じ手で設定を差せる**（MDM 不要）

CLI 側の managed-settings.json も実測で効いた: `--setting-sources user` のままでも
PreToolUse フックが実行され、`Bash(echo probebravo*)` の deny も効いた
（記法の注意は `deliverable-integrity.md` §3.4）。

---

## 4. 層2: 線に乗せるだけの口（2 つ）[実測]

プロキシを書かなくても、独自の値をリクエストに同乗させられる。どちらも HTTP 200。

| 口 | 挙動 |
|---|---|
| `CLAUDE_CODE_EXTRA_METADATA='{"my_key":"abc"}'` | `metadata.user_id` の JSON 文字列に**マージされる**（`{"my_key":"abc","device_id":"…","account_uuid":"…"}`）。`user_id` は自由文字列なので API が通す |
| `ANTHROPIC_CUSTOM_HEADERS='X-My-Param: 42'` | ヘッダがそのまま付く |

**これ自体では何も変わらない。** 読む側（プロキシ・ゲートウェイ・自社テレメトリ）が居て初めて意味を持つ。
層1 と組み合わせる前提の口。

---

## 5. 層3: フック / プラグイン — ローカルを止められる唯一の層

推論パラメータではなく**ツール実行**を変える。独自パラメータの置き場は自由（env でもファイルでも）で、
読むのは自分のフック。本プロジェクトの実例がそのまま参考になる:

| 独自パラメータ | 置き場 | 読む人 |
|---|---|---|
| `SECRET_GUARD_CONFIG` | env（`policies/secure/env` が export） | `secret-guard.mjs` |
| `SECRET_GUARD_PROFILE` | env / `--mask` | 同上 |
| プロファイル切替 | `.claude/secret-guard.profile`（`/mask` が書く） | 同上 |

できること: `updatedInput` でツール入力の書き換え、`permissionDecision` で deny/allow、
コンテキスト注入。`CLAUDE_CODE_ENABLE_FUNCTION_HOOKS:"1"`（デスクトップは無条件で立てる [静的]）で
プラグイン形式の function hooks も使える（ホットリロード・状態保持・UI まで可能）。

### 5.1 既に踏んである落とし穴 [実測]

- **タイムアウトすると fail-open でツールが実行される。** deny 用フックの timeout は長く取る
- **同じイベントの複数フックは最後に終わった方が勝つ。** RTK フックと secret-guard が競合して
  実値が 5 回中 4 回素通しした
- 設定ソースで外せる（＝強制力は層1 より弱い）

---

## 6. 層5: テキスト層

skill / output style / CLAUDE.md / スラッシュコマンドの `$ARGUMENTS`。
「`--mask contacts` のような語をモデルが読んで従う」形。

**確率を動かすだけでゲートではない。** 守られた保証は外から測るしかない。
`settings.json` に独自キーを足す道も無い（スキーマ strict。デスクトップ側には
`": not a recognized configuration key"` の文字列が実在 [静的]。CLI 側の厳密さは未検証）。

---

## 7. 止めたいもの別の選び方

| 変えたい / 止めたいもの | 使う層 |
|---|---|
| 推論パラメータ（effort / top_p / system） | **層1**。他に手段なし |
| 外に出る内容を全部見る・書き換える | 層1（＋層1+ で固定） |
| ローカルの読み書き・コマンド実行を止める | **層3 でしかできない**。プロキシからは見えない |
| 下流で識別・課金・監査する | 層2 ＋ 読む側 |
| モデルの作法 | 層5（弱い） |

`policies/secure` が層3 だけで組まれていて層1 を使っていないのが現状の穴。
逆に層1 だけだと PII の Read が素通りする。**両方必要。**

---

## 8. 代償

プロキシは**全平文を見る**。`bin/claude-trace` のダンプに Authorization と会話全文が
そのまま入るのは実測済みで、同じものが常時プロキシを通る。
強さと引き換えに、**そのプロキシ自身が最大の漏えい点**になる。
managed settings で固定するなら、プロキシのログ保持期間とアクセス権を先に決める。

もう 1 点、`desktop/README.md` §2.1 の実測どおり、外部ランチャ経由では
`HTTPS_PROXY` `NO_PROXY` `NODE_EXTRA_CA_CERTS` `SSL_CERT_FILE` などが**剥がされる**。
プロキシを env で渡す設計はこの経路で切れる。固定するなら `egressProxyUrl` 側。

---

## 9. サーバ挙動への到達可否 [実測]

**サーバ側ロジックは書き換えられない。** できるのは「サーバに何を送るか」を変えて、サーバの反応を変えることだけ。
「サーバが送られたものにどう反応するか」は不可侵。

### 効く（入力を変えてサーバ挙動を動かす）

| 手段 | 何が変わるか | 根拠 |
|---|---|---|
| 権限モード auto↔dangerous | `--dangerously-skip-permissions` で `safeguards` フィールドと `dangerous-tool-use` ベータが送られず、**サーバのツール判定器①が動かない**（dangerous で 0/12 送信、auto で 36/36） | 34章 |
| リクエストフィールド整形（`CLAUDE_CODE_EXTRA_BODY` / `ANTHROPIC_CUSTOM_HEADERS` / metadata） | `model`/`thinking`/`output_config.effort`/`context_management` 等。未定義フィールドは 400（strict） | `claude-code-request-params.md` |
| 層1 プロキシ（`egressProxyUrl` / `ANTHROPIC_BASE_URL`） | 送信ボディ・ヘッダ・system・ベータヘッダを上流到達前に書き換え＝サーバが見る入力ごと変える | §2 |
| function hook `turn.step`（prepend tier） | 送信 model / effort をプロセス内で差し替え | `function-hook-tiers.md` §4.3 |

### 効かない（サーバが握る・ユーザー不可）

| 対象 | 理由 |
|---|---|
| **safety guard ②（refusal）** | `stop_reason:"refusal"`（cyber/bio/frontier_llm/reasoning_extraction/general_harms）。**権限モード不問で常時サーバ側**。dangerous でも外れない。生成ストリームをサーバが監視して打ち切るため、入力書き換えでもトリガは消せない（34章で発動実測） |
| GrowthBook/tengu フラグの値 | サーバ配信。`CLAUDE_CODE_EVAL_ALLOW_FLAG_OVERRIDES`（operator allowlist 付き eval）以外で触れない（`tengu-model-flags.md`） |
| 判定器のモデル・閾値（`tengu_auto_mode_config` の force 値） | サーバ force。クライアントは受け取るだけ。メインが opus でも判定は sonnet-5[1m] |
| モデルの重み・推論能力 | 完全にサーバ側 |

### 要点（非対称）

- ①＝ツール使用を flag して実行を止める判定器（auto のみ）。②＝生成を refusal で打ち切る安全機構（常時）。
- **ユーザーが外せるのは①の送信経路だけ。②は止められない。**
- サーバの安全機構は **「外す方向」に一部効く（①を送らない）が「足す/強める方向」は不可**。
- 層1 プロキシが入力書き換えの自由度は最大だが、**サーバ内ロジック（②・フラグ評価・推論）は不可侵**。

---

## 10. 未検証

- `egressProxyUrl` が Code タブ / Cowork の CLI 側にも伝播するか（コード上は `HTTPS_PROXY` 注入あり）
- `rejects_disabled_thinking` 持ちモデルでの `top_p` / `temperature` の可否
- CLI の `settings.json` が未知キーをどう扱うか（警告か無視か）
- managed-settings.json の MCP サーバ名単位 deny
- 層3 のフックと層1 のプロキシを同時に使ったときの相互作用
