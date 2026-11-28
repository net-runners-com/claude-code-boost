# Claude Code 2.1.289 のリクエストパラメータとモデルカタログ

**計測日**: 2026-11-03 / **対象**: `~/.local/share/claude/versions/2.1.289`（2.1.309 も文字列一致を確認した箇所は明記）
**計測方法**: バイナリの文字列抽出 ＋ `bin/claude-trace`（mitmproxy で TLS 終端）で実リクエストのボディを確認
**生データ**: `data/model-catalog-2.1.289.json`（バイナリ内 `var Hsr` を JSON 化、20,485 バイト）

ラベル: `[実測]` 実リクエストで確認 / `[静的]` バイナリを読んだだけ。

---

## 1. リクエストボディのフィールド

### 1.1 コード内の 2 つの通過リスト [静的]

| 配列 | 要素 | 備考 |
|---|---|---|
| `Ur` | `model` `system` `tools` `tool_choice` `betas` `max_tokens` `thinking` `temperature` `context_management` `output_config` | 10 個 |
| `xN` | `betas` `tool_choice` `thinking` `context_management` `output_config` `speed` `temperature` `max_tokens` | 8 個。`Ur` に無い **`speed`** を持ち、`model` `system` `tools` が無い |

`Ur` は `function Epr(e)` が `for(let r of Ur) if(e[r]!==void 0) Object.assign(...)` で素通しするためのリスト。

### 1.2 実際に送られたトップレベルキー [実測]

`POST api.anthropic.com/v1/messages?beta=true` のボディ（opus-5 / headless 1 ターン）:

```
context_management, diagnostics, max_tokens, messages, metadata, model,
output_config, stream, system, temperature, thinking, thread, tools, top_p
```

- `diagnostics` `thread` `metadata` `stream` `messages` は上記 2 リストに**無い**（別経路で入る）
- `temperature` `top_p` はこの回に限り `CLAUDE_CODE_EXTRA_BODY` で注入したもの（§4）

観測した既定値:

| フィールド | 値 |
|---|---|
| `model` | `claude-opus-5` |
| `max_tokens` | 64000 |
| `thinking` | `{"type":"adaptive","display":"omitted"}` |
| `output_config` | `{"effort":"high"}` ← **effort はここに入る** |
| `context_management` | `{"edits":[{"type":"clear_thinking_20251015","keep":"all"}]}` |
| `temperature` | 送られない（未指定） |

`MAX_THINKING_TOKENS` を設定している環境では `thinking` が
`{"budget_tokens":31999,"type":"enabled","display":"updates"}` に変わる [実測]。

---

## 2. モデル機能の問い合わせキー

### 2.1 `Kwe(model, key)` で実際に問い合わせている 8 個 [静的]

| key | 意味 |
|---|---|
| `temperature` | temperature を受けるか |
| `thinking` | thinking 対応 |
| `adaptive_thinking` | 適応的 thinking |
| `interleaved_thinking` | ツール呼び出しを挟む thinking |
| `effort` | effort 指定可 |
| `max_effort` | `max` まで指定可 |
| `xhigh_effort` | `xhigh` 指定可 |
| `mid_conversation_system` | 会話途中の system 差し替え |

`temperature` の解決は

```js
function xnr(e){ let n=Kwe(e,"temperature"); if(n!==void 0) return n; return sr(Be(e),"claude-opus-4-7") }
```

表に無ければ `claude-opus-4-7` 以降かのバージョン比較にフォールバックする。

### 2.2 カタログの `capabilities` に実在する 20 個 [静的]

問い合わせキーとは名前が揃っていない（`mid_conversation_system` ↔ `mid_conv_system`、
`interleaved_thinking` はカタログに**存在しない**）。対応付けは未確認。

| capability | 宣言モデル数 |
|---|---|
| `context_management` | 20 |
| `effort` / `max_effort` / `adaptive_thinking` | 13 / 13 / 13 |
| `xhigh_effort` | 10 |
| `mid_conv_system` / `mid_conv_tool_change` | 8 / 7 |
| `lean_prompt` | 8 |
| `refusal_fallback` | 6 |
| `rejects_disabled_thinking` | 5 |
| `per_turn_timing` / `per_turn_effort` | 5 / 4 |
| `fast_mode` | 4 |
| `fable_5_mitigations` | 3 |
| `opus_5_prompt_bundle` / `opus_5_5_prompt_bundle` / `fable_5_1_prompt_bundle` | 1 / 1 / 2 |
| `silent_turn_reminder` / `org_locked_thinking` / `thinking_disabled_effort_cap` | 各 1 |

**`temperature` を宣言しているモデルは 21 件中 0 件。**

---

## 3. 組み込みモデルカタログ（21 件）

バイナリ内 `var Hsr` の自己申告:

> Hand-maintained baked-in model catalog — the source of truth for per-model provider IDs and metadata.
> On model launch add one entry to `models` below; `bun run generate:model-catalog` validates this file
> against the schema and formats it.

`schema_version: 1`。

| id | family | ctx | 1m 接尾辞 | out 既定 | out 上限 | pricing | capabilities |
|---|---|---|:--:|---|---|---|---|
| claude-3-5-haiku | haiku | — | | 8192 | 8192 | haiku_35 | （なし） |
| claude-haiku-4-5 | haiku | 200k | Y | 32000 | 64000 | haiku_45 | context_management |
| claude-3-5-sonnet | sonnet | — | | 8192 | 8192 | tier_3_15 | （なし） |
| claude-3-7-sonnet | sonnet | — | | 32000 | 64000 | tier_3_15 | （なし） |
| claude-sonnet-4-0 | sonnet | 200k | Y | 32000 | 64000 | tier_3_15 | context_management |
| claude-sonnet-4-5 | sonnet | 200k | Y | 32000 | 64000 | tier_3_15 | context_management |
| claude-sonnet-4-6 | sonnet | 200k | Y | 32000 | 128000 | tier_3_15 | effort, max_effort, adaptive_thinking, context_management |
| claude-sonnet-5 | sonnet | 1M | | 64000 | 128000 | tier_2_10 | ＋xhigh_effort, mid_conv_system |
| claude-sonnet-5-5 | sonnet | 1M | | 128000 | 128000 | tier_2_10 | ＋mid_conv_tool_change, rejects_disabled_thinking, per_turn_effort, per_turn_timing, lean_prompt, refusal_fallback, **org_locked_thinking**, silent_turn_reminder |
| claude-opus-4-0 | opus | 200k | Y | 32000 | 32000 | tier_15_75 | context_management |
| claude-opus-4-1 | opus | 200k | Y | 32000 | 32000 | tier_15_75 | context_management |
| claude-opus-4-5 | opus | 200k | Y | 32000 | 64000 | tier_5_25 | context_management |
| claude-opus-4-6 | opus | 200k | Y | 64000 | 128000 | tier_5_25 | effort, max_effort, adaptive_thinking, context_management |
| claude-opus-4-7 | opus | 1M | Y | 64000 | 128000 | tier_5_25 | ＋xhigh_effort |
| claude-opus-4-8 | opus | 1M | Y | 64000 | 128000 | tier_5_25 | ＋mid_conv_system, mid_conv_tool_change, fast_mode, lean_prompt |
| claude-opus-5 | opus | 1M | Y | 64000 | 128000 | tier_5_25 | ＋thinking_disabled_effort_cap, refusal_fallback, opus_5_prompt_bundle |
| claude-opus-5-5 | opus | 1M | Y | 128000 | 128000 | **tier_4_20_cache_read_0_20** | ＋rejects_disabled_thinking, per_turn_effort, per_turn_timing, opus_5_5_prompt_bundle |
| claude-fable-5 | fable | 1M | | 64000 | 128000 | tier_10_50 | ＋fable_5_mitigations |
| claude-fable-5-1 | fable | 1M | | 64000 | 128000 | tier_10_50_cache_read_0_25 | ＋per_turn_effort/timing, fable_5_1_prompt_bundle |
| claude-mythos-5 | mythos | 1M | | 64000 | 128000 | tier_10_50 | **（なし）** |
| claude-mythos-5-1 | mythos | 1M | | 64000 | 128000 | tier_10_50_cache_read_0_25 | effort 系ほぼ全部 ＋fable_5_mitigations, fable_5_1_prompt_bundle |

### 3.1 各エントリのフィールド

| フィールド | 内容 |
|---|---|
| `id` / `family` / `display_name` | 識別 |
| `knowledge_cutoff` | 一部のみ（haiku-4-5 = "February 2025"） |
| `provider_ids` | **8 経路**: `first_party` `bedrock` `vertex` `foundry` `anthropic_aws` `anthropic_google_cloud` `mantle` `gateway`（未対応は `null`） |
| `vertex_region_env_var` | 例 `VERTEX_REGION_CLAUDE_HAIKU_4_5` |
| `context` | `{window, supports_1m_suffix}` |
| `max_output_tokens` | `{default, upper}` |
| `pricing` | tier 名 |
| `capabilities` | §2.2 |
| `eager_input_streaming` | 一部のみ（3-5-haiku は `{vertex:true}`） |
| `advisor_rank` | 一部のみ（haiku-4-5 は 1） |

### 3.2 価格 tier（9 種、$/Mtok）

| tier | input | output | cache_write_5m | cache_write_1h | cache_read | web_search |
|---|---|---|---|---|---|---|
| haiku_35 | 0.8 | 4 | 1 | 1.6 | 0.08 | 0.01 |
| haiku_45 | 1 | 5 | 1.25 | 2 | 0.1 | 0.01 |
| tier_2_10 | 2 | 10 | 2.5 | 4 | 0.2 | 0.01 |
| tier_3_15 | 3 | 15 | 3.75 | 6 | 0.3 | 0.01 |
| tier_4_20_cache_read_0_20 | 4 | 20 | 5 | 8 | 0.2 | 0.01 |
| tier_5_25 | 5 | 25 | 6.25 | 10 | 0.5 | 0.01 |
| tier_10_50 | 10 | 50 | 12.5 | 20 | 1 | 0.01 |
| tier_10_50_cache_read_0_25 | 10 | 50 | 12.5 | 20 | 0.25 | 0.01 |
| tier_15_75 | 15 | 75 | 18.75 | 30 | 1.5 | 0.01 |

---

## 4. 送るフィールドは足せるが、パラメータは定義できない — `CLAUDE_CODE_EXTRA_BODY` [実測]

**結論: 「API が既に定義しているパラメータ」を Claude Code 経由で送れるようになるだけ。
新しいパラメータを自分で定義することはできない。**

- クライアント側の通過リスト（§1.1）は迂回できる。`top_p` はどちらのリストにも無いが送れた
- しかし**未定義のフィールド名は API が拒否する**。`{"zzz_my_param":123}` を入れると
  ボディには載るが HTTP 400:

  ```
  zzz_my_param: Extra inputs are not permitted
  ```

つまり EXTRA_BODY は **Messages API のパラメータ集合への素通し口**で、
意味を決めているのは常にサーバ側。クライアントが知らないフィールドを通せる点に価値があるが、
「パラメータを増やす」ことはできない。自分で定義した値を効かせたいなら、
フック側（例: 本プロジェクトの `SECRET_GUARD_CONFIG`）のように**自分が読む層を自分で持つ**必要がある。

```bash
CLAUDE_CODE_EXTRA_BODY='{"temperature":0.2,"top_p":0.9}' claude -p 'say OK'
```

バイナリ内のエラーメッセージ:

```
CLAUDE_CODE_EXTRA_BODY env var must be a JSON object, but was given …
Error parsing CLAUDE_CODE_EXTRA_BODY: …
CLAUDE_CODE_EXTRA_BODY ignored: experimental betas are disabled by your organization's policy
```

### 4.1 効く範囲 [実測]

同一セッションの全 `v1/messages` を見ると:

| リクエスト | model | 注入された？ |
|---|---|---|
| メインのクエリ | `claude-haiku-4-5`（`--model` 指定） | **temp=0.2 / top_p=0.9 入る** |
| 補助クエリ（タイトル生成等） | `claude-sonnet-4-5` | **入らない**（temp=None） |

**メインのクエリ経路だけ**に適用される。

### 4.2 effort の clamp を迂回する [静的]

`maxEffortLevel` 設定の説明文にそのまま書いてある:

> Maximum effort level. Anything above it (an `/effort` or `/model` pick, `--effort`,
> `CLAUDE_CODE_EFFORT_LEVEL`, a model default) is clamped to it, on every provider including
> Bedrock, Vertex and Foundry. … Enforced client-side: **an effort supplied through
> `CLAUDE_CODE_EXTRA_BODY` is not clamped.**

組織の effort 上限はクライアント側実装なので、EXTRA_BODY からは抜けられる。
（`modelSettings.<model>.maxEffortLevel` でモデル別に上書きでき、設定ファイル間では最小値が勝つ。）

### 4.3 temperature を通すには 3 段必要だった [実測]

素のまま入れると全部 HTTP 400。実際に出たエラーを順に:

| 試した構成 | 結果 |
|---|---|
| `{"temperature":0.0,"top_p":0.5}`（opus-5 / thinking adaptive） | 400 `temperature may only be set to 1 when thinking is enabled or in adaptive mode` |
| `CLAUDE_CODE_DISABLE_THINKING=1` ＋ `{"temperature":0.2}`（opus-5） | 400 `temperature is deprecated for this model`。しかも **DISABLE_THINKING は効かず** `thinking` は `{"budget_tokens":31999,"type":"enabled"}` のまま |
| `{"temperature":0.2,"top_p":0.9}`（haiku-4-5） | 400 `temperature may only be set to 1 when thinking is enabled` |
| `{"temperature":0.2,"thinking":{"type":"disabled"}}`（haiku-4-5） | 400 `clear_thinking_20251015 strategy requires thinking to be enabled or adaptive` |
| `{"temperature":0.2,"thinking":{"type":"disabled"},"context_management":{"edits":[]}}`（haiku-4-5） | **200 OK**（400 が 0 件） |

つまり temperature を実際に効かせるには **thinking を切り、context_management の
`clear_thinking` 編集も外す**必要がある。そして:

- `claude-opus-5` では `temperature is deprecated for this model` で**どう組んでも不可**
- `rejects_disabled_thinking` を持つモデル（sonnet-5-5 / opus-5-5 / fable-5 / fable-5-1 / mythos-5-1）は
  thinking を切れないので、同じ理由で temperature を使えない見込み [未検証]

**「温度を下げて捏造を減らす」は現行モデルでは成立しない。** カタログで temperature を宣言するモデルが
0 件なのと整合している。

---

## 5. 固定されていて変えられないもの [静的]

| 定数 | 値 | 用途 |
|---|---|---|
| `VOTES_PER_CLAIM` | 3 | deep-research の claim 検証パネル |
| `REFUTATIONS_REQUIRED` | 2 | 2 票の反証で claim を殺す |
| `MAX_VERIFY_CLAIMS` | 25 | 1 回の調査で検証する claim 上限 |
| メインループの temperature | `temperatureOverride ?? 1` | `temperatureOverride` は内部フィールド。`settings.json` にキーは無い |

`CLAUDE_CODE_MAX_VERIFY_CLAIMS` 等の env は**存在しない**（grep 0 件）。
2.1.309 でも `VOTES_PER_CLAIM` / `REFUTATIONS_REQUIRED` / `Adversarial Claim Verifier` /
`Default to refuted=true if uncertain` / `do not invent to hit the floor` の文字列数は 2.1.289 と一致。

`CLAUDE_CODE_AUTO_MODE_TEMPERATURE` だけは env で読む:

```js
function b3t(){ let e=Number(Ln.CLAUDE_CODE_AUTO_MODE_TEMPERATURE); return Number.isFinite(e)?e:1 }
```

ただし **auto mode のリクエストにしか使われない**。

---

## 6. 捏造対策として使える口のまとめ

| 口 | 形式 | 効果 | 検証 |
|---|---|---|---|
| `effortLevel` / `CLAUDE_CODE_EFFORT_LEVEL` | settings / env | `low`〜`max`。13 モデルが effort 対応、10 モデルが xhigh | [静的] |
| `alwaysThinkingEnabled` | settings | thinking 常時オン | [静的] |
| `MAX_THINKING_TOKENS` | env | budget を明示（デスクトップは 31999） | [実測] |
| `CLAUDE_CODE_EXTRA_BODY` | env (JSON) | 任意フィールド注入。effort の clamp も抜ける | [実測] |
| `CLAUDE_CODE_MAX_WEB_SEARCHES_PER_SESSION` | env | 一次ソース照合の可否を左右する | [静的] |
| `CLAUDE_CODE_REPORT_FINDINGS` | env | `verdict: CONFIRMED\|PLAUSIBLE` と `failure_scenario` を型で要求するツールのゲート | [静的] |
| temperature / top_p | EXTRA_BODY のみ | 現行モデルでは実質使えない（§4.3） | [実測] |

関連: 製品内の検証機構そのものについては `deliverable-integrity.md` §（敵対的 claim 検証）。

## 7. 訂正ログ

`deliverable-integrity.md` §4.2 の形式に従う。本書の作成中に出した誤りを残す。

- [x] temperature を変える口は **`CLAUDE_CODE_EXTRA_BODY` として存在する**。
  ※当初「ユーザー側から設定できない／触れる口は `CLAUDE_CODE_AUTO_MODE_TEMPERATURE` だけ」と書いたのは誤り。
  正しくは**口はあるが現行モデル側が受け付けない**（§4.3 の 400 実測）。
  `settings.json` にキーが無いことと env が無いことから「設定不能」と断定したのが誤りの経路
- [x] `CLAUDE_CODE_EXTRA_BODY` でできるのは **API が定義済みのフィールドを送ること**だけ。
  ※当初「パラメータは自分で増やせる」と書いたのは誤り。未定義名は
  `zzz_my_param: Extra inputs are not permitted` で HTTP 400（§4 実測）。
  `top_p` が通ったこと（＝クライアントの通過リストを迂回できる）から
  「任意のフィールドが通る」と一般化したのが誤りの経路。**通したフィールドが 1 つとも
  未定義でなかったのに「任意」と書いた**
- [x] `CLAUDE_CODE_MAX_WEB_SEARCHES_PER_SESSION` は実在するが、`..._SESSIONT` という
  末尾 T 付きの文字列も `strings` に出る。これは `strings` の切り出し由来のノイズで env 名ではない
  （`data/` の env 一覧でも同種のノイズが混ざる。§6 の表は T 無しを採用）
- [x] `--effort` の値域は列挙が 4 種類併存している
  （`["low","medium","high"]` / `+"max"` / `+"xhigh"` / `["high","xhigh","max"]`）。
  ※当初 `low/medium/high/xhigh/max` の 5 値と単純化して書いたが、どの経路でどれが通るかは未確認

## 8. 未検証

- `rejects_disabled_thinking` 持ちのモデルで thinking を切ろうとしたときの実挙動
- `speed` フィールド（`xN` にのみ存在）の値域と効果
- `diagnostics` / `thread` / `metadata` の中身
- `Kwe` の 8 キーとカタログ 20 capabilities の対応付け（名前が一致しないものがある）
- `CLAUDE_CODE_EXTRA_METADATA` の効果
- EXTRA_BODY が `experimental betas are disabled` で無効化される具体条件
