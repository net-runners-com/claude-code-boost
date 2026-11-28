# policy（データ取扱ポリシー）

`mode` が「どう働くか」なのに対し、`policy` は「何を読んでいいか・何を外に出していいか」。
直交するので重ねて使う: `claude --mode prod --policy secure`。`--secure` は `--policy secure` の短縮。
複数指定可（`--policy a --policy b`、後勝ちで合成）。

ディレクトリ構造は mode と同じ（`settings.json` 必須、`system-prompt.md` / `forbidden-args` / `env` / `hooks/` 任意）。

## secure

### 外部送信を止める（`env`）
`claude-code-env-vars.md` §1 / `claude-code-lifecycle.md` §8 の推奨セット:
`CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC` `DISABLE_TELEMETRY` `DO_NOT_TRACK` `DISABLE_ERROR_REPORTING`
`DISABLE_GROWTHBOOK` `DISABLE_AUTOUPDATER` `DISABLE_INSTALLATION_CHECKS` `DISABLE_BUG_COMMAND`
`CLAUDE_CODE_DISABLE_FEEDBACK_SURVEY` `CLAUDE_CODE_SKIP_REPO_UPLOAD` `CLAUDE_CODE_SKIP_PROMPT_HISTORY`
`CLAUDE_CODE_SUPPRESS_SESSION_ATTRIBUTION` `CLAUDE_CODE_SUBPROCESS_ENV_SCRUB` `CLAUDE_CODE_DISABLE_ARTIFACT`
`CLAUDE_CODE_MAX_WEB_SEARCHES_PER_SESSION=0`。加えて `cleanupPeriodDays: 1`、`includeCoAuthoredBy: false`。

止まらないもの: 推論トラフィック本体（フック出力・ファイル内容は API に届く）。これは仕様上止められない。

### ツール deny（`permissions.deny`）
- `WebFetch` `WebSearch` `Artifact`
- claude.ai 連携 MCP（Gmail / Drive / Calendar / Photoroom）、canva、shaders、lazyweb、blender-community
  ※ MCP はサーバ名単位の列挙。`mcp__*` のようなワイルドカードは未検証なので使っていない。新しい外部 MCP を足したらここにも足す
- 秘密情報の Read: `.env*`、`*.pem/*.key/*.p12/*.pfx`、`id_rsa`、`credentials.json`、`~/.aws` `~/.ssh` `~/.config/gh` `~/.kube` `~/.gnupg`
- 実データの Read: `*.sqlite` `*.db` `*.dump` `*.bak`

### 秘密情報 / PII（`secret-guard.mjs` — createskill 製 + ローカル Presidio）
`~/.claude/hooks/secret-guard.mjs`（install.sh がリンク）。UserPromptSubmit / PreToolUse(Read|Grep|Bash|Edit|Write) / PostToolUse(mcp__.*) に入る。
- 秘密情報（API キー・`.env`・鍵・`~/.aws` 等）は **読ませない**（deny）
- PII は **可逆マスク**: Bash 出力を `<名前>` `<電話番号>` `<生年月日>` `<患者番号>` 形式に置換（同種で別の値は `<名前2>` `<名前3>`）、秘密情報は `<API_Key>` `<Token>` `<Password>`（復元不可）。Write / Bash コマンド中のトークンは実値に復元される。対応表は `.git/claude-secret-guard/map.json`
- PII を含むファイルの Read / Edit は拒否して Bash（自動マスク）へ誘導。プロンプトに PII があれば送信自体をブロック

**検出器（policy 固有設定 `secret-guard.json` を `SECRET_GUARD_CONFIG` で注入）**

| 種別 | 検出方法 | 例 |
|---|---|---|
| 氏名 PERSON | Presidio + spaCy `ja_core_news_lg`（NER）+ 短文は Ollama `qwen2.5:3b` の行単位抽出（和集合） | 山田花子、ヤマダ タロウ、五十嵐さゆり |
| 住所 LOCATION / ADDRESS | NER + 正規表現 | 東京都渋谷区神南1-2-3 |
| 生年月日 DATE_OF_BIRTH | 和暦は無条件、西暦は「生年月日」ラベル or 「〜生まれ」付き、文脈語（歳・誕生日等）で加点 | 昭和60年3月4日、生年月日 1985/03/04 |
| 患者番号等 MEDICAL_ID | 患者ID/診察券番号/カルテ番号/被保険者番号/受給者番号/介護保険番号 + 英数字 | 患者番号 A-12345 |
| 保険者番号 JP_INSURANCE_ID | 6/8 桁 + 文脈語（保険者番号・国保・後期高齢…） | 保険者番号 06123456 |
| 電話 / メール / 郵便番号 / カード / マイナンバー | 正規表現（検査数字あり） | |

**精度（自作コーパス 36 行 / 人名 23 件 / 人名なし 14 行、2026-08-27 実測）**

| 構成 | 人名 recall | 誤検出 | 36 行の処理時間 |
|---|---|---|---|
| spaCy NER のみ | 20/23 (87%) — 見逃し: 高橋美咲様、ヤマダ タロウ、星野源太 | 0 | 0.08s |
| NER + 「〜さん/様」ヒューリスティック | 20/23 | 1（担当者様） | 0.15s |
| **NER + Ollama qwen2.5:3b（採用）** | **23/23 (100%)** | **0** | 6.5s（0.18s/行） |
| Ollama のみ | 23/23 | 0 | 6.5s |

- 採用構成: 全テキストに spaCy NER、**3000 文字以下**のテキスト（プロンプト・小さいファイル）にだけ Ollama を行単位で追加。長い Bash 出力は NER のみ（LLM は 12 行まとめて投げると recall 78%・薬品名を誤検出したので、行単位でしか使わない）
- ヒューリスティックは recall に寄与せず誤検出だけ増えたので off
- コーパスが小さいので数字は目安。珍しい姓名・ひらがな表記・ニックネームは NER 単独だと漏れる
- analyzer は **`required: true`**: Presidio に到達できなければ正規表現で妥協せず **exit 2 で停止**（fail-closed）
- Ollama は補助。落ちていれば警告だけ出して NER のみで続行
- `policies/secure/env` が起動時に `http://127.0.0.1:5002/health` を確認し、落ちていれば `createskill/gateway` の `presidio-analyzer` を `docker compose up -d` する。それでも上がらなければ **起動を中止**。`SECURE_ALLOW_NO_ANALYZER=1` で正規表現のみに妥協可
- 個人情報の法的範囲（個人情報 / 個人データ / 保有個人データ、属性・評価・映像音声・死者の遺族情報を含む）は `system-prompt.md` に明記し、検出漏れ時の報告義務を課している
- 誤検出側: 「〜生まれ」の近くにある診療日等の日付も DATE_OF_BIRTH として拾うことがある（マスクされるだけで実害なし）

### マスク対象の切替（プロファイル）
`claude --mask contacts`（= `SECRET_GUARD_PROFILE`）または セッション中に `/mask contacts`（`.claude/secret-guard.profile` に書く）。
`full` / `standard` / `contacts` / `names` / `secrets-only`。**secure は `profileLock` で `full` に固定**（切替は無視される）。
policy を作らず普段の `claude` で使う場合は `~/.claude/secret-guard.json` に `"profile": "contacts"` 等。

### 画像・PDF（PreToolUse(Read) `hooks/imageguard.sh`）
Read で画像 (png/jpg/gif/webp/bmp/tiff/heic/avif) と PDF を開く前に 3 段で検査。**どれか 1 つでも該当、または検査エラーなら deny**（fail-closed）。
1. OCR: `tesseract -l jpn+eng`（PDF は `pdftotext` も）→ secret-guard `scan` で氏名・生年月日・患者番号・連絡先・秘密情報
2. 顔検出: YuNet（`models/face_detection_yunet_2023mar.onnx`, 230KB, opencv-python-headless を `~/.cache/claude-secure-venv` に自動作成）。顔 1 件で deny
3. Vision LLM: Ollama `qwen2.5vl:3b` に「人物・身分証・医療文書・個人情報の文字があるか」を yes/no。無ければ警告のみ
25MB 超は無条件 deny。Bash の `base64` / `xxd` / `od` 等による画像バイナリ読み出しも deny。結果は `TEST-REPORT.md` G 節。

### フックの競合（最重要・実測）
Claude Code は同じイベントで複数フックが `updatedInput` や `permissionDecision` を返すと**最後に終わったフックが勝つ**（別グループ間は順序不定、遅い `allow` が `deny` を上書きする）。
ユーザー設定の RTK フック（`cat`→`rtk read` 書き換え）と secret-guard の wrap が競合し、実値が 5 回中 4 回素通しになった。
→ secure は `setting-sources` = `project,local` で起動し**ユーザー設定（フック・プラグイン）を読まない**。`RTK_DISABLED=1` `READ_ONCE_DISABLED=1` も併用。
policy 配下に自分のフック以外の PreToolUse を置かないこと。

### プラグイン・タイムアウト（漏れの経路として実測で見つかったもの）
- **claude-mem** はツール出力を別の Claude セッションに送って要約する → `enabledPlugins` で claude-mem / lazyweb を無効化
- **フックがタイムアウトするとツールは実行される（fail-open、実測）**。secret-guard の hook timeout は 120s、画像は 300s にし、内部の analyzer/LLM タイムアウト（15s）で先に deny を返す。起動時に analyzer をウォームアップ（コールドスタート 49.7s 実測）

### ネットワーク（PreToolUse `hooks/netguard.sh`）
- 無条件 deny: ssh / scp / sftp / rsync / nc / socat / rclone / ngrok / cloudflared / mail 系、`aws s3 cp` `gsutil cp` `gh gist`、`open https://`、インラインスクリプト（`python -c` / `node -e`）からの HTTP
- curl / wget / http / xh: 接続先が **localhost / 127.x / 10.x / 192.168.x / 172.16–31.x / *.local / *.internal のみ**なら通す。それ以外・接続先不明（変数経由）は deny
- secret-guard が対象外のもの: keychain / gpg / 1Password / doppler / Secrets Manager、`pg_dump` / `sqlite3` / `mongodump`、`git log -p -S password`

### 限界
- 詳細な検証結果と既知の限界は `secure/TEST-REPORT.md`（158 項目、FAIL 0）
- secret-guard の Bash ラップ後のコマンドは `permissions.deny/ask` の `Bash(prefix:*)` ルールに一致しない（createskill README 記載の実測）。Bash の制御はフック側（guard.sh / netguard.sh / secret-guard）が本体で、deny ルールは Read/Edit/ツール名向け
- 正規表現判定。未知の送信手段（独自バイナリ、`git push` 先の選択、`npm install` の postinstall 等）は通る
- `git push` は止めていない（コードを共有リポジトリに出すのは正常業務とみなす）。止めたければ prod mode 側の `ask` を `deny` に
- `Artifact` / MCP サーバ名での deny は本セッションで実挙動未確認（WebFetch / Bash deny は確認済）
- NER の検出率は 100% ではない（珍しい姓名、ひらがな表記、ニックネームは漏れうる）。人名精度を上げるなら Dockerfile のコメントにある GLiNER を追加
- **プロンプトに直接貼った画像はフックを通らず API に届く**（検証済）。Read 経由の画像は imageguard で検査されるが、貼り付けは system prompt の拒否指示しか効かない。secure では画像を貼らない
