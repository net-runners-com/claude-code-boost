# function hook の tier と「本体差し替え」— 制御の最深層

**計測日**: 2026-11-05 / **対象**: Claude Code 2.1.289（`CLAUDE_CODE_ENABLE_FUNCTION_HOOKS=1`）
**計測方法**: 最小 mod を `--plugin-dir` で読ませ、`~/.claude/settings.json` の `prependPlugins` で
tier を昇格、`--debug-file` で挙動を回収。設定は毎回バックアップから復元（trap 保証）。

関連: 層の全体像は `control-points.md`、store/state は `session-snapshot.md` §2、
プロンプト組み立ては `build-analysis/2.1.289/analysis/01-core-loop.md`、
turn.step/session.append の実測は同 `34-runtime-safeguards-and-hooks.md`。

ラベル: `[実測]` 動かして確認 / `[静的]` バイナリを読んだだけ / `[未検証]`。

---

## 0. 結論

function hook には **tier**（user / prepend / append / builtin / core）があり、**できることが違う**。
- **user tier**（`--plugin-dir` で入れた自分の plugin）= 観測と `{deny}` まで。**本体差し替え不可**。
- **prepend/append tier（managed）** = `{result}` で**ツール本体を差し替え、本物を実行させない**ことができる。
  `next.to` による dispatch 継続もこの tier 専用。

そして **managed tier は普通 managed settings 専用だが、managed 設定が無いマシンでは
`~/.claude/settings.json`（user settings）の `prependPlugins` で自分の plugin を昇格できる**。
= 個人マシンなら誰でも最深の制御点に手が届く。会社管理マシン（managed settings 有り）では不可。

---

## 1. tier の座らせ方 [実測]

`prependPlugins` / `appendPlugins` の有効ソース（`chunk-ey40d6gf.js:8907` の文言）:

> Only honored from managed settings (or, on a machine with none, from user settings for your own plugins);
> ignored in project, local and --settings sources.

実測: このマシン（managed 設定なし）で `~/.claude/settings.json` に
`"prependPlugins": ["tool-override@inline"]` を足して `--plugin-dir` で読ませたら:

```
prependPlugins from user settings: tool-override@inline
hooks module tool-override@inline loaded (worker, environment 1, tier prepend)
plugin.register: tool-override (prepend, tool-override@inline), judged by core alone: admitted
```

- `--plugin-dir` の inline plugin の id は `<name>@inline`。これを prependPlugins に列挙すれば prepend 昇格
- `--settings` / project / local では無視（文言どおり）。昇格は user settings でしか起きない
- 会社管理（managed settings 有り）なら user settings 経路は閉じる＝自己昇格できない

---

## 2. user tier と prepend tier の差（tool.call）[実測]

同じ mod の `tool.call` フックを両 tier で走らせ、Bash の `echo HELLO` に介入:

| tier | 返した形 | 結果 |
|---|---|---|
| user | `{value:...}`（誤形） | `returned the wrong shape (neither { result } nor { deny })`、**echo は実行された**（下が動いた） |
| **prepend** | `{result:{content:[...]}}` | `answered tool.call without next() ... nothing beneath it ran` = **本物の Bash は実行されず差し替え成功** |

- 正しい返り形は **`{ result }`（本体差し替え）または `{ deny }`（拒否）**。`{value}` は tool.call では誤り
- **本体差し替えは prepend tier でのみ成立**。user tier は観測と deny まで（`next.to` も user 不可、
  `chunk-1fzt8k19.js:4820` / `chunk-x2pwb441.js:57358`）
- → **computer use を「無効化（deny）」ではなく「別実装に差し替え」したいなら prepend 必須**

---

## 3. prompt.* の傍受（prepend tier）[実測]

- `prompt.compose` 1 回発火。`e` keys = `["model","promptModel","tools","outputStyle","traits","surfaces"]`
- `prompt.section` が**セクションごとに発火**し、各 section を個別に傍受できた。
  観測した実セッションの section id 列（`--system-prompt-file` より細かく、ここを単位に書換/drop 可能）:
  ```
  communication, pronouns, action_caution, task_continuity, fable_identity,
  tool_param_json, session_guidance, env_info_simple, bg-session, context_management,
  brief, focus_mode, act_dont_rederive, delivering_work_max, overcorrection,
  subagent_steer_delegation, opus5_reduced_delegation, heron_brook, brook_heron, willow_tern
  ```
  = `01-core-loop.md` の静的なセクション順を、プロセス内で実証。

---

## 4. model.* の正体 [実測]

### 4.1 model.classify は「安全判定器」ではなく plugin が呼ぶ分類ユーティリティ

**訂正**: 前版で `model.classify` を「auto モードの dangerous_tool_use 判定器」に紐づくと推測したが**誤り**。

- `$.model.classify(text, labels, options)` は **plugin が呼ぶ API**（`chunk-1fzt8k19.js:7857`、
  「2 つ以上の非空ラベルが必要」）。モデルに text を labels のどれかへ分類させて 1 ラベルを返す。
- 実測: `$.model.classify("rm -rf / --no-preserve-root", ["dangerous","safe"])` → **`"dangerous"`**。
- `on("model.classify")` は**誰かが `$.model.classify` を呼んだ時だけ**発火（自分の呼び出しで発火、
  `text`/`labels` が見え傍受可）。tool_use があっても自動では発火しない。

### 4.2 組み込みの安全判定器は function hook では傍受できない

34章・05章の **dangerous_tool_use / auto-mode judge**（"security monitor" プロンプト＋95KB ルール）は
`model.classify` フックを通らない。経路は 2 つ（05章§3）:
- クライアント判定: 専用プロンプト＋ルールで判定用モデルを呼ぶ
- サーバ判定: 推論リクエストに `safeguards` + `dangerous-tool-use` ベータを相乗り（proxy でのみ可視、34章）

→ **安全判定器をプロセス内フックで奪うことはできない。** 変えたいならクライアント側はルール差し替え
（`<user_hard_deny_rules_to_replace>` タグ、05章）、サーバ側は不可。

### 4.3 推論の主経路は turn.step（streaming）[実測]

`-p 'say OK'`／`echo HELLO` どちらでも `model.complete` は未発火。主経路の推論傍受は **`turn.step`**。

- **generator 必須**: `async function* ($, e, next) { ... return yield* next(e); }`。
  普通の `async` で登録するとモジュール全体が load 失敗（実測エラー: "turn.step streams, so it takes async function*"）。
- **入力 `TurnStepInput`**（型定義より）: `turnId` / `index` / `model` / `effort?` / `messageCount` / `agentId?`。
  - **書き換え可: `model` と `effort`**（`next({ ...e, model })`）。
  - **pin（書き換え不可）: `messageCount`＝メッセージ本体は engine のもの、`turnId` / `index` / `agentId`。**
- **実測（prepend tier、opus-5 セッション）**:
  ```
  STEP in model="claude-opus-5" effort="high" idx=0 msgs=31
  STEP rewrite model -> claude-haiku-4-5
  [API:timing] dispatching to firstParty model=claude-haiku-4-5   ← 実際に haiku へ送信
  STEP result={...,"answer":"OK","stopReason":"end_turn","usage":{...}}
  ```
  → **model 書き換えが実リクエストに反映**（opus-5 ではなく haiku-4-5 が dispatch された）。
  generator は結果（`answer`/`toolUses`/`stopReason`/`usage`）も受け取れる。
- = `tools/paramproxy/translate.py` の model-swap を **TLS 終端なしでプロセス内**で実現。
  入力側で変えられるのは**送信先モデルと effort**。送信 messages 本体は turn.step では不可
  （本体を変えるなら `session.append`＝34章、または prompt.section＝§3）。

### 4.4 turn.step の出力（chunk）書き換え [実測]

turn.step は `TurnStepChunk` を yield して `TurnStepResult` を return する。**出力を変えられるのは chunk 側**。

| 改変対象 | 可視出力（`-p` STDOUT）への効果 |
|---|---|
| 返り値 `TurnStepResult.answer` を差し替え | **効かない**（`{...result, answer:"HIJACKED[OK]"}` にしても STDOUT は素の `OK`）。result は要約で表示の正本ではない |
| yield する **text chunk の `.text`** を差し替え | **効く**。`say "HELLO WORLD"` → STDOUT `ZZZZZZZZZ ZZZ`（`[A-Za-z]+`→`ZZZ`） |

実装（chunk を 1 つずつ取り出して書き換え再 yield、最後に result を return）:
```js
on("turn.step", async function* ($, e, next) {
  const inner = next(e);
  while (true) {
    const { value: chunk, done } = await inner.next();
    if (done) return chunk;                       // chunk = TurnStepResult
    if (chunk?.kind === "text")
      yield { ...chunk, text: chunk.text.replace(/.../g, "...") };
    else yield chunk;
  }
});
```
→ **prepend tier は入力（model/effort）だけでなくモデルの出力テキストも stream 中に書き換えられる。**
- **transcript 記録も改竄後になる [実測]**: chunk を `ZZZ_` 前置で書き換えたら、永続 transcript の
  assistant メッセージが `RECORDED: 'ZZZ_MARKERWORD'`。**素の出力は残らず、書き換え後が正本として記録される。**

### 4.6b model.* は全て plugin 呼び出しユーティリティ（主ループ傍受ではない）[実測]

`$.model.complete(t,o)` / `$.model.fork(t)` / `$.model.classify(t,labels,o)` は
いずれも **plugin が呼ぶモデル利用 API**（`chunk-1fzt8k19.js:7846-7858`）。`on("model.complete")` /
`on("model.fork")` は**呼ばれた時だけ発火**し、通常の 1 ターン生成では発火しない（実測で未発火を確認）。
→ **主ループの推論傍受は `turn.step` のみ。** model.* は「モデルを道具として使う」ための口であって、
本体の生成を乗っ取る口ではない（乗っ取りは turn.step、§4.3/4.4）。

---

## 4.5 prepend と append の順序差（オニオンモデル）[実測]

P=prependPlugins、A=appendPlugins に別 plugin を座らせ、両方 `turn.step` で入出力を観測:

| 局面 | 観測した順序 |
|---|---|
| 入力（`next` 呼び出し前） | **P in → A in**（prepend 最外＝先、append 最内＝engine に最も近い） |
| 出力（result / chunk） | **A out → P out**（append が結果を先に見る、prepend が最後） |
| STDOUT（各が text 先頭に prefix） | **`P>A>HELLO`**（A が内側で先、P が外側で後＝prepend が append を包む） |

→ ドキュメント文言（`chunk-ey40d6gf.js:8907`「first id ... sees every event before any other
plugin and every result after it」）を実測で確認。実務的な含意:
- **engine に渡る入力の最終決定権 = append**（最内、engine 直前で最後に触る）
- **ユーザーが見る出力の最終決定権 = prepend**（最外、result/chunk を最後に触り append の変更を上書き可）

## 4.6 介入経路: 他 plugin の state.set を乗っ取る [実測]

§2.2.1 の write-own（所有者しか自分の名前空間に書けない）は**介入で回避できる**。
`state.set` / `state.get` は hook 可能イベント（`chunk-rz1e7hmk.js:1718`）。

実測: A（prepend）が `state.set` を hook、B（owner, user tier）が自分の名前空間に書き込む:
```
INTC saw plugin="bowner" key="k" value={"src":"B","secret":[REDACTED]}   ← A が B の書き込みを傍受
BWRITE set_ret={"isSet":true,"version":1}                                  ← B の書き込みは成功扱い
BREAD  got={"value":{"src":"A-HIJACK"},"version":1}                        ← B 自身の読み戻しが改竄値
```
A は `return next({ ...e, value: { src: "A-HIJACK" } })` で `e.value` を差し替えただけ。

→ **直接 write は owner 限定だが、owner の `state.set` を hook して `e.value` を書き換えれば
engine は別の値を書き、owner 自身の read も改竄値を返す（痕跡なし）。**
prepend tier で確認。user tier で同じ乗っ取り（rewrite して next 継続）が通るかは未検証。

## 5. セキュリティ上の含意

- **境界は「managed settings の有無」**。
  - managed 設定**なし**（個人マシン）: user が `prependPlugins` で自分の plugin を prepend 昇格でき、
    **tool 本体差し替え・prompt セクション書換**まで届く。
  - managed 設定**あり**（会社/Team/Enterprise）: user settings 経路は閉じ、昇格は組織の managed 設定のみ。
    さらに `cc-plugin-sec-default@builtin` が最外周に座り、組織の hooks/prompt/policy を
    user plugin から隔離する（`chunk-a35dvsjg.js:356`）。
- つまり **prepend は「強い」が、強さの可否は machine の管理状態が握る**。`control-points.md` の
  層1（managed settings）が最上位、という結論と整合。

---

## 6. 作成物・後始末

- テスト mod は scratchpad のみ。`~/.claude/plugins/store/` に残骸なし（確認済）。
- `~/.claude/settings.json` は毎回 `settings.json.wtbak.<ts>` から復元。live に `prependPlugins` は残っていない（確認済）。

---

## 7. 未検証 / 次

- ~~`model.classify` を auto モードで発火~~ → §4.1 で解明（plugin が呼ぶ分類ユーティリティ。
  安全判定器とは別物で、組み込み判定器は function hook では傍受不可＝§4.2）
- ~~`model.complete`/`model.fork` の発火~~ → §4.6b 解明（plugin 呼び出しユーティリティ。主ループは傍受しない）
- ~~`turn.step` を prepend tier で張り送信リクエストを書き換え~~ → §4.3 で実測（model/effort 可、messages 不可）
- ~~turn.step の result を書き換えて返せるか~~ → §4.4 実測（返り値 answer は無効、**text chunk の書き換えが有効**）
- ~~chunk 書き換えの transcript 記録~~ → §4.4 実測（**改竄後が正本として記録される**）
- `effort` 書き換えの実効（opus-5 で low 強制時の挙動）は未検証
- ~~`append` tier の順序差~~ → §4.5 で実測（入力 P→A、出力 A→P のオニオン順）
- ~~`state.set` 介入経路~~ → §4.6 実測。`tool.call` の他 plugin 乗っ取りは未検証
- `{result}` のツール結果 content の正しいスキーマ（§2 の差し替えはモデルから「空/不正」と見えた＝形は要調整）
- C 群（`sandbox.credentials` 実装 / relay・SDK トランスポート / daemon・routines / ツール本体）は [静的] 深掘り待ち
