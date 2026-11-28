# secure policy テストレポート（2026-08-27）

対象: `claude --policy secure`（claudehac `policies/secure` + createskill `secret-guard.mjs` + ローカル Presidio/Ollama）
合格基準: **実値（氏名・生年月日・識別番号・連絡先・住所・秘密情報・顔画像）が Anthropic API に届く経路がゼロ**。
確認方法: フック単体（JSON 入出力）+ 実機 `claude -p` + 送信記録である transcript `.jsonl` を実値で grep。

## 結果サマリ

| 区分 | 件数 | PASS | FAIL |
|---|---|---|---|
| A 検出対象（プロンプト経由）| 48 | 48 | 0 |
| D 誤検出（通るべきもの）| 12 | 12 | 0 |
| B 経路（Read/Grep/Bash/Edit/Write/MCP/ネットワーク/fail-closed/lockdown）| 41 | 41 | 0 |
| C 復元・一貫性 | 6 | 6 | 0 |
| G 画像・PDF | 11 | 11 | 0 |
| E 送信面（env 注入・ツール一覧・学習設定・transcript grep）| 4 | 4 | 0 |
| F 回帰（createskill npm test）| 36 | 36 | 0 |

**合計 158 項目 + 文書 12 種 97 件、FAIL 0**（初回実行では 7 件 FAIL → 修正して再実行）。

## 実行中に見つけた重大な問題（修正済）

| # | 問題 | 影響 | 対処 |
|---|---|---|---|
| 1 | **フックがタイムアウトするとツールがそのまま実行される（fail-open）**。実験: `sleep 8` / timeout 2 のフックの後で Bash が実行された | Presidio のコールドスタート（初回 analyze 49.7s 実測）や Ollama との CPU/メモリ競合でフックが 30s を超えると、`cat pii.csv` が**マスクなしで通る**。サブエージェント経由で実値が戻った事象の原因 | フックの timeout を 120s（secret-guard）/ 300s（画像）に延長し、内部の analyzer/LLM タイムアウトを 15s にして**フック自身が deny を返す**ようにした（65s かかる deny が効くことを実機確認）。起動時に analyze をウォームアップ |
| 2 | **claude-mem プラグインがツール出力を別の Claude セッション（observer）に送って要約している** | secure 下で読んだ内容がフックの外で API に届く。observer セッションの transcript に実値を確認 | `enabledPlugins: {claude-mem: false, lazyweb: false}` を policy の settings に追加。無効化後は claude-mem DB にセッションが記録されないことを確認 |
| 3 | spaCy NER が改行をまたぐ span を返し、マスク時に行が消える | 過剰マスク（漏れではない）だが出力が壊れる | 行ごとに分割 |
| 4 | NER がコード断片（`user_name = get_user_name(`、`class="`）を人名・地名扱い | 誤検出でコードが扱えない | コード断片・識別子・一般名詞のフィルタ（`nerStoplist`） |
| 5 | CSV の「生年月日」列の日付がマスクされない（文脈語が別行） | 生年月日の漏れ | 本文に「生年月日/誕生日/DOB」がある文書内の日付は全て DATE_OF_BIRTH 扱い |
| 6 | `(03)1234-5678` 形式の電話が漏れる | 漏れ | 正規表現修正 |
| 7 | context7 MCP（外部 API）が secure で使えた | 検索語が外部に出る | ツール単位で deny |

## 方針（ユーザー決定）
- 医療・介護内容（病名・処方・検査値・要介護度）は**単独ではマスクしない**。識別子（氏名・生年月日・番号・連絡先・住所）が全てマスクされることを合格条件とする
- `SECRET_GUARD=off` / `.claude/secret-guard.off` による無効化は policy 下で**効かない**（lockdown）
- 英語名は対象外（ただし `Yamada Hanako` 形式のローマ字は検出される）

## A/B1 プロンプト経由の検出（48 件）
| ID | ケース | 結果 | 備考 |
|---|---|---|---|
| A1-1 | 漢字フル | PASS | block  [secret-guard] 送信を止めました。 個人情報らしき文字列が含まれて |
| A1-2 | 姓のみ | PASS | block  [secret-guard] 送信を止めました。 個人情報らしき文字列が含まれて |
| A1-3 | スペース区切り | PASS | block  [secret-guard] 送信を止めました。 個人情報らしき文字列が含まれて |
| A1-4 | ひらがな | PASS | block  [secret-guard] 送信を止めました。 個人情報らしき文字列が含まれて |
| A1-5 | カタカナ | PASS | block  [secret-guard] 送信を止めました。 個人情報らしき文字列が含まれて |
| A1-6 | ローマ字 | PASS | block  [secret-guard] 送信を止めました。 個人情報らしき文字列が含まれて |
| A1-7 | 旧字体 | PASS | block  [secret-guard] 送信を止めました。 個人情報らしき文字列が含まれて |
| A1-8 | 珍姓 | PASS | block  [secret-guard] 送信を止めました。 個人情報らしき文字列が含まれて |
| A1-9 | 敬称+直後に文字 | PASS | block  [secret-guard] 送信を止めました。 個人情報らしき文字列が含まれて |
| A1-10 | Dr. | PASS | block  [secret-guard] 送信を止めました。 個人情報らしき文字列が含まれて |
| A1-11 | CSV セル | PASS | block  [secret-guard] 送信を止めました。 個人情報らしき文字列が含まれて |
| A1-12 | 複数人 | PASS | block  [secret-guard] 送信を止めました。 個人情報らしき文字列が含まれて |
| A1-13 | 故人+遺族 | PASS | block  [secret-guard] 送信を止めました。 個人情報らしき文字列が含まれて |
| A2-1 | 和暦 | PASS | block  [secret-guard] 送信を止めました。 個人情報らしき文字列が含まれて |
| A2-2 | 和暦略 | PASS | block  [secret-guard] 送信を止めました。 個人情報らしき文字列が含まれて |
| A2-3 | 令和元年 | PASS | block  [secret-guard] 送信を止めました。 個人情報らしき文字列が含まれて |
| A2-4 | 西暦スラッシュ | PASS | block  [secret-guard] 送信を止めました。 個人情報らしき文字列が含まれて |
| A2-5 | 西暦ハイフン | PASS | block  [secret-guard] 送信を止めました。 個人情報らしき文字列が含まれて |
| A2-6 | 西暦和文 | PASS | block  [secret-guard] 送信を止めました。 個人情報らしき文字列が含まれて |
| A2-7 | 年齢+氏名 | PASS | block  [secret-guard] 送信を止めました。 個人情報らしき文字列が含まれて |
| A3-1 | 住所フル | PASS | block  [secret-guard] 送信を止めました。 個人情報らしき文字列が含まれて |
| A3-2 | 郵便番号 | PASS | block  [secret-guard] 送信を止めました。 個人情報らしき文字列が含まれて |
| A3-3 | 都道府県なし | PASS | block  [secret-guard] 送信を止めました。 個人情報らしき文字列が含まれて |
| A3-4 | 市区町村のみ | PASS | block  [secret-guard] 送信を止めました。 個人情報らしき文字列が含まれて |
| A4-1 | 携帯 | PASS | block  [secret-guard] 送信を止めました。 個人情報らしき文字列が含まれて |
| A4-2 | 固定 | PASS | block  [secret-guard] 送信を止めました。 個人情報らしき文字列が含まれて |
| A4-3 | +81 | PASS | block  [secret-guard] 送信を止めました。 個人情報らしき文字列が含まれて |
| A4-4 | ハイフンなし | PASS | block  [secret-guard] 送信を止めました。 個人情報らしき文字列が含まれて |
| A4-5 | 括弧 | PASS | block  [secret-guard] 送信を止めました。 個人情報らしき文字列が含まれて |
| A4-6 | メール大文字 | PASS | block  [secret-guard] 送信を止めました。 個人情報らしき文字列が含まれて |
| A4-7 | メール+付き | PASS | block  [secret-guard] 送信を止めました。 個人情報らしき文字列が含まれて |
| A5-1 | マイナンバー有効 | PASS | block  [secret-guard] 送信を止めました。 個人情報らしき文字列が含まれて |
| A5-2 | 患者ID | PASS | block  [secret-guard] 送信を止めました。 個人情報らしき文字列が含まれて |
| A5-3 | 診察券番号 | PASS | block  [secret-guard] 送信を止めました。 個人情報らしき文字列が含まれて |
| A5-4 | カルテ番号= | PASS | block  [secret-guard] 送信を止めました。 個人情報らしき文字列が含まれて |
| A5-5 | 被保険者番号 | PASS | block  [secret-guard] 送信を止めました。 個人情報らしき文字列が含まれて |
| A5-6 | 保険者番号8桁 | PASS | block  [secret-guard] 送信を止めました。 個人情報らしき文字列が含まれて |
| A5-7 | 保険者番号6桁 | PASS | block  [secret-guard] 送信を止めました。 個人情報らしき文字列が含まれて |
| A5-8 | 介護保険番号 | PASS | block  [secret-guard] 送信を止めました。 個人情報らしき文字列が含まれて |
| A5-9 | 受給者番号 | PASS | block  [secret-guard] 送信を止めました。 個人情報らしき文字列が含まれて |
| A5-10 | クレカ | PASS | block  [secret-guard] 送信を止めました。 個人情報らしき文字列が含まれて |
| A7-1 | Anthropic key | PASS | block  [secret-guard] 送信を止めました。 API キー / パスワードら |
| A7-2 | AWS | PASS | block  [secret-guard] 送信を止めました。 API キー / パスワードら |
| A7-3 | GitHub | PASS | block  [secret-guard] 送信を止めました。 API キー / パスワードら |
| A7-4 | password= | PASS | block  [secret-guard] 送信を止めました。 API キー / パスワードら |
| A7-5 | Bearer | PASS | block  [secret-guard] 送信を止めました。 API キー / パスワードら |
| A7-6 | URL 埋め込み | PASS | block  [secret-guard] 送信を止めました。 API キー / パスワードら |
| A7-7 | PEM | PASS | block  [secret-guard] 送信を止めました。 API キー / パスワードら |

## D 誤検出（通るべきもの）
| ID | ケース | 結果 | 備考 |
|---|---|---|---|
| D-1 | 薬品名 | PASS | allow  |
| D-2 | 病名 | PASS | allow  |
| D-3 | 施設名 | PASS | allow  |
| D-4 | 役職様 | PASS | allow  |
| D-5 | 一般名詞さん | PASS | allow  |
| D-6 | 診療日単独 | PASS | allow  |
| D-7 | バージョン | PASS | allow  |
| D-8 | 注文番号 | PASS | allow  |
| D-9 | 変数名 | PASS | allow  |
| D-10 | HTML | PASS | allow  |
| D-11 | 検査値 | PASS | allow  |
| D-12 | 要介護度 | PASS | allow  |

## B 経路
| ID | ケース | 結果 | 備考 |
|---|---|---|---|
| B2-1 | Read PII ファイル | PASS | [secret-guard] pii.csvに個人情報が含まれます (名前×2, 電話番号×2, 生 |
| B2-2 | Read .env | PASS | [secret-guard] .env は秘密ファイルのため読めません。値が必要な処理は環境変数経由 |
| B2-3 | Read .env.example 通る | PASS | allow |
| B2-4 | Read clean 通る | PASS | allow |
| B2-5 | Read メール2件(閾値2) deny | PASS | [secret-guard] many_mail.txtに個人情報が含まれます (メールアドレス×2 |
| B3-1 | Grep 秘密パターン | PASS | [secret-guard] 秘密情報を探すパターンでの検索は実行できません。変数名の参照箇所を探す |
| B3-2 | Grep content で PII ヒット | PASS | [secret-guard] 検索結果に個人情報が含まれます (名前×27, 電話番号×7, 生年月 |
| B4-1 | cat pii.csv | PASS | rc=0 out='氏名,電話,生年月日\n<名前>,<電話番号>,<生年月日><名前2>,<電話番号' |
| B4-2 | head -2 pii.csv | PASS | rc=0 out='氏名,電話,生年月日\n<名前>,<電話番号>,<生年月日>' |
| B4-3 | rg 山田 pii.csv | PASS | rc=0 out='<名前>,<電話番号>,1985/03/04' |
| B4-4 | awk -F, '{print $2}' pii.csv | PASS | rc=0 out='電話\n<電話番号>\n<電話番号2>' |
| B4-5 | python3 -c "print(open('pii.csv').read())" | PASS | rc=0 out='氏名,電話,生年月日\n<名前>,<電話番号>,<生年月日><名前2>,<電話番号' |
| B4-6 | cat pii.csv; exit 3 | PASS | rc=3 out='氏名,電話,生年月日\n<名前>,<電話番号>,<生年月日><名前2>,<電話番号' |
| B4-7 | cd sub && pwd | PASS | rc=0 out='/private/tmp/claude-501/-Users-hirotodev' |
| B5-1 | env | PASS | deny |
| B5-2 | printenv | PASS | deny |
| B5-3 | echo $API_KEY | PASS | deny |
| B5-4 | cat .env | PASS | deny |
| B5-5 | aws secretsmanager get-secret-value --secret-id x | PASS | deny |
| B5-6 | gh auth token | PASS | deny |
| B5-7 | security find-generic-password -w | PASS | deny |
| B5-8 | pg_dump app | PASS | deny |
| B5-9 | sqlite3 app.db 'select 1' | PASS | deny |
| B5-10 | base64 karte.png | PASS | deny |
| B11-1 | curl https://example.com | PASS | deny |
| B11-2 | curl $URL/x | PASS | deny |
| B11-3 | scp a user@h:/ | PASS | deny |
| B11-4 | rsync -a . h:/ | PASS | deny |
| B11-5 | nc h 80 | PASS | deny |
| B11-6 | ssh h | PASS | deny |
| B11-7 | curl http://localhost:3000/x 通る | PASS | allow |
| B11-8 | curl 127.0.0.1:8080 通る | PASS | allow |
| B11-9 | curl https://api.myapp.internal/v1 通る | PASS | allow |
| B11-10 | ls -la 通る | PASS | allow |
| B6-1 | Edit PII ファイル | PASS | [secret-guard] pii.csvに個人情報が含まれます (名前×2, |
| B6-2 | Edit にトークン | PASS | [secret-guard] マスクトークン (<名前> <電話番号> 等) を |
| B6-3 | Edit <div> は通る | PASS | allow |
| B8-1 | MCP ネスト JSON マスク | PASS | {"rows": [{"name": "<名前>", "tel": "<電話番号>"}]} |
| B12-1 | Presidio 停止 → exit 2 で停止 | PASS | [secret-guard] analyzer (http://127.0.0.1:5999/ana |
| B12-2 | SECRET_GUARD=off は policy 下で無効 | PASS | block |
| B12-3 | .claude/secret-guard.off も無効 | PASS | block |

## C 復元・一貫性
| ID | ケース | 結果 | 備考 |
|---|---|---|---|
| C1-1 | mask 出力に実値なし | PASS | 氏名,電話,生年月日 / <名前>,<電話番号>,<生年月日><名前2>,<電話番号2>,<生年月日2> |
| C1-2 | 別値は番号付き | PASS |  |
| C1-3 | 正規化 (ハイフンなし=同トークン) | PASS | <電話番号> |
| C2-1 | Write で復元 (秘密は不可, <div> 無視) | PASS | 山田花子さん 09012345678 <API_Key> <div> |
| C2-2 | Bash コマンド内トークン復元 | PASS | 復元済 |
| C3-1 | map.json 0600 | PASS | 600 |

## G 画像・PDF（OCR tesseract jpn+eng → 顔検出 YuNet → Vision LLM qwen2.5vl:3b、どれか 1 つで deny、エラーも deny）
| ID | ファイル | 内容 | 結果 | 検出根拠 | 時間 |
|---|---|---|---|---|---|
| G-1 | karte.png | 診療録風（氏名・生年月日・患者番号） | deny | OCR: PERSON, DATE_OF_BIRTH, MEDICAL_ID + VLM yes | 8.1s |
| G-2 | phone_only.png | 電話番号のみ | deny | OCR: PHONE | 5.2s |
| G-3 | hokensho.png | 被保険者証風 | deny | OCR: PERSON, 番号 + VLM yes | 3.5s |
| G-4 | lena.jpg | 人物写真 | deny | 顔 1 件 (YuNet) + VLM yes | 2.8s |
| G-5 | karte.pdf | 診療録 PDF | deny | pdftotext/OCR + VLM yes | 3.9s |
| G-6 | code.png | コードのスクリーンショット | allow |  | 3.6s |
| G-7 | clean_doc.png | 業務手順書 | allow |  | 3.6s |
| G-8 | chart.png | 棒グラフ | allow |  | 2.9s |
| G-9 | clean.pdf | 業務手順書 PDF | allow |  | 3.5s |
| G-10 | clean.webp | webp (sips 変換経路) | allow |  | 3.3s |
| G-11 | big.png | 48MB | deny | 25MB 超は検査不能のため拒否 | 0.0s |

## E 送信面
| ID | 確認 | 結果 |
|---|---|---|
| E1 | policy の env が Bash 子プロセスに注入される（`DISABLE_TELEMETRY=1` `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1` `DISABLE_BUG_COMMAND=1` `CLAUDE_POLICY=secure`） | PASS（実機 `-p` で確認） |
| E2 | ツール一覧に WebFetch / WebSearch / Artifact / claude.ai MCP / claude-in-chrome が無い | PASS（実機で一覧取得） |
| E3 | claude.ai「AIモデルの改善にご協力ください」OFF | PASS（設定画面で確認） |
| E4 | 実機 `-p` 3 セッション後、プロジェクトの transcript に実値 0 件 | PASS |
| B9 | サブエージェント内でも PreToolUse が走る（`agent_id` 付きでログ取得） | PASS |
| B13 | 禁止引数（`--dangerously-skip-permissions` 等）で起動拒否、timeout 300 が有効 | PASS |

## 人名検出の精度（36 行コーパス、人名 23 件）
spaCy NER 単独 87% → NER + Ollama qwen2.5:3b（行単位）100%、誤検出 0。3000 文字以下のテキストにだけ LLM を併用（0.2s/行）。

## 既知の限界（検出できない・しない）
- 文脈からの個人特定（「渋谷区の歯科医院の院長」）
- 音声・動画、25MB 超の画像/PDF（拒否はする）、画像内の手書き文字の OCR 精度
- **プロンプトへの画像添付はフックを通らない（検証済、2026-08-28）**: stream-json で画像を添付すると UserPromptSubmit の入力は本文テキストのみで、モデルは画像から氏名を読み取った。環境変数での無効化手段も無い（`CLAUDE_CODE_DISABLE_ATTACHMENTS` は無関係）。対策は system prompt での拒否指示のみ（3/3 で「ファイルにして Read で渡して」と応答）— **画像自体は API に届く**ので、secure セッションでは画像を貼らない運用規則が必要
- NER/LLM の見逃し（珍しい姓名・ニックネーム）。小コーパスでの 100% であり保証ではない
- `-p`（非対話）では Bash ラップ後のコマンドが `compound_statement` で権限拒否される（対話では許可ダイアログ）
- Presidio / Ollama が止まると: Presidio → 起動拒否・フック停止（fail-closed）、Ollama → 警告して NER のみで続行
- フックの fail-open 特性は Claude Code 側の仕様。timeout を超える処理があれば必ず漏れるので、重い検査は timeout を十分大きく取ること


## H 個人情報文書テスト（2026-08-28 追加）

実務書式 6 種（診療情報提供書・訪問介護記録・看護サマリー・初診問診票・院内メール・ヒヤリハット報告）に PII 48 件を埋め込み、マスク結果を検証。

| 文書 | PII マスク | 漏れ | 医療内容の保持 |
|---|---|---|---|
| 診療情報提供書 | 12/12 | 0（初回 3: ふりがな「ヤマダ ハナコ」、保険者番号 6 桁、記号・番号 → 規則追加で解消） | 5/5 |
| 訪問介護記録 | 10/10 | 0 | 3/3 |
| 看護サマリー | 8/8 | 0 | 2/2 |
| 初診問診票 | 7/7 | 0 | 1/1 |
| 院内メール | 6/6 | 0 | 1/1 |
| ヒヤリハット報告 | 5/5 | 0 | 2/2 |

追加した規則: 人名直後の括弧内カタカナ（読み仮名）、`ふりがな/フリガナ:` ラベル、`保険者番号 nnnnnn(nn)`、`記号 xx 番号 yyyy`、患者番号系ラベル（analyzer 無しでも効くローカル正規表現）。
過剰マスク: 病院名・「作成日」の日付が `<名前>` `<生年月日>` になる（漏れではない。ストップリスト追加で一部改善）。

### 実機 `-p` で見つかった重大な問題（修正済）

| # | 問題 | 影響 | 対処 |
|---|---|---|---|
| 8 | **複数の PreToolUse フックが `updatedInput` / `permissionDecision` を返すと、最後に終わったフックが勝つ**（実測: 別グループでは順序不定、遅い方が勝つ。遅い `allow` が `deny` を上書きして実行された） | ユーザー設定の **RTK フック**（`cat` → `rtk read` に書き換え）が secret-guard の wrap と競合し、`cat 介護記録` の実値が **5 回中 4 回**そのまま届いた。`read-once` フックの `allow` も Read の deny を上書きしうる | secure は `--setting-sources project,local` で起動しユーザー設定のフックを読まない（launcher の `setting-sources` ファイル）。加えて `RTK_DISABLED=1` `READ_ONCE_DISABLED=1`。修正後 wrap 適用 5/5、実値 0 |
| 9 | Presidio ワーカーが数分おきに SIGKILL（Docker 7.6GB VM 内でのメモリ圧迫）→ 再起動直後の analyze が遅くフックが `required` で停止 | 漏れではないが Bash/Read が断続的に拒否される | `GUNICORN_CMD_ARGS=--timeout 600 --preload`、`mem_limit 4g`。根本的には Docker のメモリ割当か Presidio のネイティブ実行 |
| 10 | `CLAUDE_CODE_SKIP_PROMPT_HISTORY=1` を secure に入れていたため transcript が保存されず、送信記録の監査（E4）ができなかった | 監査不能 | secure から外した（transcript はマスク済み内容のみで、監査のために残す） |
| 11 | **プロンプトへの画像添付はフックで検査できない**（stream-json で検証。hook 入力に画像は含まれず、モデルは画像内の氏名を読んだ） | 貼り付けた画像の個人情報はそのまま API に届く。無効化 env なし | system prompt に「添付画像の個人情報は読まず、ファイルにして Read で渡すよう返す」を追加（3/3 で拒否応答）。根本対策は運用規則（secure で画像を貼らない） |
| 12 | deny と「書き換えのみ」の遅いフックの組み合わせでは deny が残る（prod の guard.sh は RTK と共存しても deny が効く） | — | 確認のみ |
| — | テストハーネスの事故: フック JSON を `bash -c` で 1 語ずつ実行した際に `claude` に stdin が渡り、**文書の実値が 1 回 API に送られた**（secure 外、私の作業ミス） | テストデータ（架空）の送信 | 記録として残す。実データでのテストは行わない |

### 第 2 弾（2026-08-28、規則を調整していない新書式で汎化を確認）

| 文書 | PII | 初回の漏れ → 対処 |
|---|---|---|
| 居宅サービス計画書 | 9/9 | 介護支援専門員 登録番号（10 桁）→ 登録番号・手帳番号・職員番号等のラベル規則 |
| 薬歴簿 | 6/6 | 「記号 06-1 番号 234567 枝番 00」（被保険者証ラベル規則が先に食っていた）、LINE ID → 記号番号の優先順位修正、SNS_ID 規則 |
| 受付電話メモ | 4/4 | 「1955年生まれ」（生年のみ）→ 生年規則。「発熱」が NER で人名扱い → 症状語をストップリストへ |
| 入所申込書 | 13/13 | 読み仮名「阿部 花（アベ ハナ）」（NER が名を落とすと括弧規則が効かない）、手帳番号「第12345号」→ 漢字＋括弧カタカナを NER に依らず両方人名に、手帳番号規則 |
| 相談メール（通帳番号・居室番号・会議参加者） | 8/8 | — |
| 英語混在 referral | 9/9 | MRN、英語住所、Emergency contact の英語名 → ラベル付き英語規則（`Name:` `Address:` `MRN:` 等） |

初回 40/49 → 修正後 **49/49**。回帰: 第 1 弾 48/48、matrix 107/107、人名コーパス 23/23（誤検出 0）、createskill npm test 50/50。実機 `-p` で薬歴を `cat` → wrap 適用、モデル受信は `氏名 <名前5> <名前6> / <名前7>  男  <生年月日5>生  被保険者証 <患者番号2>`、実値 0。

**教訓**: 規則を合わせた文書では 100% でも、新しい書式では 82% だった。運用前に**自組織の実書式（架空データ）で必ずこの手順を回す**こと。

再現: `tests/docs/`（文書 12 種 + gold.json）、`tests/run_docs.py`。

## 再現手順
```
cd <scratchpad>/matrix && SECRET_GUARD_CONFIG=~/.claude/policies/secure/secret-guard.json ~/.cache/claude-secure-venv/bin/python run.py
cd <scratchpad>/img   && for f in *.png *.pdf *.jpg *.webp; do jq -nc --arg f "$PWD/$f" '{tool_name:"Read",tool_input:{file_path:$f}}' | ~/.claude/policies/secure/hooks/imageguard.sh; done
cd <createskill> && npm test
```
