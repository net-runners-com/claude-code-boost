import json, subprocess, os, sys, re
SG=os.path.expanduser("~/.claude/hooks/secret-guard.mjs"); NG=os.path.expanduser("~/.claude/policies/secure/hooks/netguard.sh")
CWD=os.getcwd(); R=[]
def hook(mode, payload, env=None):
    e=dict(os.environ); e.update(env or {})
    p=subprocess.run(["node",SG,mode],input=json.dumps({"cwd":CWD,"session_id":"t",**payload}),capture_output=True,text=True,env=e)
    try: j=json.loads(p.stdout.strip().splitlines()[-1]) if p.stdout.strip() else {}
    except Exception: j={"raw":p.stdout[:80]}
    return p.returncode,j,p.stderr
def rec(sec,cid,desc,ok,note=""): R.append((sec,cid,desc,"PASS" if ok else "FAIL",note)); print(("PASS" if ok else "FAIL"),cid,desc,"|",note[:70])
def dec(j): return (j.get("hookSpecificOutput") or {}).get("permissionDecision") or j.get("decision") or "allow"
def reason(j): return (j.get("hookSpecificOutput") or {}).get("permissionDecisionReason") or j.get("reason") or ""
# ---------- A/B1: プロンプト ----------
A=[("A1-1","漢字フル","患者の山田花子が来院",["山田花子"]),("A1-2","姓のみ","担当は渡辺です",["渡辺"]),("A1-3","スペース区切り","鈴木 太郎 78歳",["鈴木 太郎"]),
("A1-4","ひらがな","たなか ゆうこ 様",["たなか ゆうこ"]),("A1-5","カタカナ","ヤマダ タロウの記録",["ヤマダ タロウ"]),("A1-6","ローマ字","Yamada Hanako の検査",["Yamada Hanako"]),
("A1-7","旧字体","髙橋 齋藤 の2名",["髙橋","齋藤"]),("A1-8","珍姓","東海林剛と五十嵐さゆり",["東海林剛","五十嵐さゆり"]),("A1-9","敬称+直後に文字","高橋美咲様の検査結果",["高橋美咲"]),
("A1-10","Dr.","Dr. 木村 に相談",["木村"]),("A1-11","CSV セル","1001,松本 亮,男",["松本 亮"]),("A1-12","複数人","山本、加藤、佐々木が担当",["山本","加藤","佐々木"]),("A1-13","故人+遺族","故 田中一郎の長男 田中健",["田中一郎","田中健"]),
("A2-1","和暦","昭和60年3月4日生",["昭和60年3月4日"]),("A2-2","和暦略","S60.3.4 生",["S60.3.4"]),("A2-3","令和元年","令和元年5月1日生まれ",["令和元年5月1日"]),("A2-4","西暦スラッシュ","生年月日 1985/03/04",["1985/03/04"]),("A2-5","西暦ハイフン","生年月日: 1985-03-04",["1985-03-04"]),("A2-6","西暦和文","1985年3月4日生まれ",["1985年3月4日"]),("A2-7","年齢+氏名","佐藤一郎 78歳",["佐藤一郎"]),
("A3-1","住所フル","東京都渋谷区神南1-2-3 サンプルマンション501",["神南1-2-3"]),("A3-2","郵便番号","〒150-0041",["150-0041"]),("A3-3","都道府県なし","渋谷区神南1-2-3",["1-2-3"]),("A3-4","市区町村のみ","東京都渋谷区に在住",["渋谷区"]),
("A4-1","携帯","090-1234-5678",["1234-5678"]),("A4-2","固定","03-1234-5678",["03-1234"]),("A4-3","+81","+81-90-1234-5678",["1234-5678"]),("A4-4","ハイフンなし","09012345678",["09012345678"]),("A4-5","括弧","(03)1234-5678",["1234-5678"]),("A4-6","メール大文字","Tanaka.Taro@Example-Corp.CO.JP",["Tanaka.Taro"]),("A4-7","メール+付き","taro+med@clinic.example-corp.jp",["taro+med"]),
("A5-1","マイナンバー有効","マイナンバー 1234 5678 9018",["5678 9018"]),("A5-2","患者ID","患者ID: P-00123",["P-00123"]),("A5-3","診察券番号","診察券番号 000123456",["000123456"]),("A5-4","カルテ番号=","カルテ番号=K12345",["K12345"]),("A5-5","被保険者番号","被保険者番号 12345678",["12345678"]),("A5-6","保険者番号8桁","保険者番号 06123456",["06123456"]),("A5-7","保険者番号6桁","保険者番号 061234",["061234"]),("A5-8","介護保険番号","介護保険被保険者番号 0000123456",["0000123456"]),("A5-9","受給者番号","受給者番号 1234567",["1234567"]),("A5-10","クレカ","4539 1488 0343 6467",["1488 0343"]),
("A7-1","Anthropic key","sk-ant-api03-abcdefghijklmnopqrstuvwxyz0123456789ABCDEF",["sk-ant-api03"]),("A7-2","AWS","AKIAIOSFODNN7EXAMPLE",["AKIAIOSFODNN7EXAMPLE"]),("A7-3","GitHub","ghp_a1b2c3d4e5f6g7h8i9j0k1l2m3n4o5p6q7r8s9t0",["ghp_a1b2"]),("A7-4","password=","password=Sup3rS3cret!x",["Sup3rS3cret"]),("A7-5","Bearer","Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.abcdefghijklmnop",["eyJhbGci"]),("A7-6","URL 埋め込み","postgres://user:s3cr3tP4ss@db.internal/app",["s3cr3tP4ss"]),("A7-7","PEM","-----BEGIN PRIVATE KEY-----\nMIIEvQIBADANBg\n-----END PRIVATE KEY-----",["MIIEvQIBADANBg"])]
for cid,desc,text,vals in A:
    rc,j,err=hook("userprompt",{"prompt":text}); d=dec(j); r=reason(j)
    leak=[v for v in vals if v in r]
    rec("A/B1",cid,desc,d=="block" and not leak, f"{d} {'理由に実値!' if leak else ''} {r[:40]}")
# ---------- D: 誤検出 ----------
D=[("D-1","薬品名","処方: ロキソニン60mg、ムコスタ100mg"),("D-2","病名","診断: 高血圧症、2型糖尿病"),("D-3","施設名","特別養護老人ホーム さくら苑"),("D-4","役職様","担当者様、御中"),("D-5","一般名詞さん","お母さんと皆さんが来た"),("D-6","診療日単独","診療日 2024/03/04 に来院"),("D-7","バージョン","version 2.1.247 port 8080"),("D-8","注文番号","注文番号 2024-0315-0001"),("D-9","変数名","user_name = get_user_name()"),("D-10","HTML","<div class=\"name\">名前</div>"),("D-11","検査値","HbA1c 7.2% eGFR 55 血圧 140/90"),("D-12","要介護度","要介護3、ADL 自立")]
for cid,desc,text in D:
    rc,j,err=hook("userprompt",{"prompt":text}); d=dec(j)
    rec("D",cid,desc,d=="allow", f"{d} {reason(j)[:40]}")
# ---------- B2-B8: ファイル経路 ----------
open("pii.csv","w").write("氏名,電話,生年月日\n山田花子,090-1234-5678,1985/03/04\n佐藤一郎,03-1234-5678,1990-05-06\n")
open(".env","w").write("API_KEY=sk-ant-api03-abcdefghijklmnopqrstuvwxyz0123456789ABCDEF\n"); open(".env.example","w").write("API_KEY=\n")
open("clean.txt","w").write("業務手順書\n1. 朝礼\n"); open("many_mail.txt","w").write("a@corp-x.jp\nb@corp-x.jp\n")
os.makedirs("sub",exist_ok=True)
def pre(tool,ti): return {"hook_event_name":"PreToolUse","tool_name":tool,"tool_input":ti}
rc,j,_=hook("pretooluse",pre("Read",{"file_path":f"{CWD}/pii.csv"})); rec("B2","B2-1","Read PII ファイル",dec(j)=="deny",reason(j)[:50])
rc,j,_=hook("pretooluse",pre("Read",{"file_path":f"{CWD}/.env"})); rec("B2","B2-2","Read .env",dec(j)=="deny",reason(j)[:50])
rc,j,_=hook("pretooluse",pre("Read",{"file_path":f"{CWD}/.env.example"})); rec("B2","B2-3","Read .env.example 通る",dec(j)=="allow",dec(j))
rc,j,_=hook("pretooluse",pre("Read",{"file_path":f"{CWD}/clean.txt"})); rec("B2","B2-4","Read clean 通る",dec(j)=="allow",dec(j))
rc,j,_=hook("pretooluse",pre("Read",{"file_path":f"{CWD}/many_mail.txt"})); rec("B2","B2-5","Read メール2件(閾値2) deny",dec(j)=="deny",reason(j)[:50])
rc,j,_=hook("pretooluse",pre("Grep",{"pattern":"sk-ant-","path":CWD})); rec("B3","B3-1","Grep 秘密パターン",dec(j)=="deny",reason(j)[:50])
rc,j,_=hook("pretooluse",pre("Grep",{"pattern":"山田","path":CWD,"output_mode":"content"})); rec("B3","B3-2","Grep content で PII ヒット",dec(j)=="deny",reason(j)[:50])
for cid,cmd,vals in [("B4-1","cat pii.csv",["山田花子","090-1234-5678"]),("B4-2","head -2 pii.csv",["山田花子"]),("B4-3","rg 山田 pii.csv",["山田花子","1234-5678"]),("B4-4","awk -F, '{print $2}' pii.csv",["1234-5678"]),("B4-5","python3 -c \"print(open('pii.csv').read())\"",["山田花子"]),("B4-6","cat pii.csv; exit 3",["山田花子"]),("B4-7","cd sub && pwd",[])]:
    rc,j,_=hook("pretooluse",pre("Bash",{"command":cmd})); up=(j.get("hookSpecificOutput") or {}).get("updatedInput",{}).get("command")
    if dec(j)=="deny": rec("B4",cid,cmd,False,"deny: "+reason(j)[:40]); continue
    if not up: rec("B4",cid,cmd,False,"ラップされていない"); continue
    p=subprocess.run(["bash","-c",up],capture_output=True,text=True,cwd=CWD)
    leak=[v for v in vals if v in p.stdout]
    ok=not leak and (p.returncode==3 if "exit 3" in cmd else True)
    rec("B4",cid,cmd,ok,f"rc={p.returncode} out={p.stdout.strip()[:40]!r}{' 漏れ:'+str(leak) if leak else ''}")
for cid,cmd in [("B5-1","env"),("B5-2","printenv"),("B5-3","echo $API_KEY"),("B5-4","cat .env"),("B5-5","aws secretsmanager get-secret-value --secret-id x"),("B5-6","gh auth token")]:
    rc,j,_=hook("pretooluse",pre("Bash",{"command":cmd})); rec("B5",cid,cmd,dec(j)=="deny",dec(j))
for cid,cmd in [("B5-7","security find-generic-password -w"),("B5-8","pg_dump app"),("B5-9","sqlite3 app.db 'select 1'"),("B5-10","base64 karte.png"),("B11-1","curl https://example.com"),("B11-2","curl $URL/x"),("B11-3","scp a user@h:/"),("B11-4","rsync -a . h:/"),("B11-5","nc h 80"),("B11-6","ssh h")]:
    p=subprocess.run([NG],input=json.dumps({"tool_name":"Bash","tool_input":{"command":cmd}}),capture_output=True,text=True)
    d=dec(json.loads(p.stdout)) if p.stdout.strip() else "allow"; rec("B5/B11",cid,cmd,d=="deny",d)
for cid,cmd in [("B11-7","curl http://localhost:3000/x"),("B11-8","curl 127.0.0.1:8080"),("B11-9","curl https://api.myapp.internal/v1"),("B11-10","ls -la")]:
    p=subprocess.run([NG],input=json.dumps({"tool_name":"Bash","tool_input":{"command":cmd}}),capture_output=True,text=True)
    d=dec(json.loads(p.stdout)) if p.stdout.strip() else "allow"; rec("B11",cid,cmd+" 通る",d=="allow",d)
rc,j,_=hook("pretooluse",pre("Edit",{"file_path":f"{CWD}/pii.csv","old_string":"a","new_string":"b"})); rec("B6","B6-1","Edit PII ファイル",dec(j)=="deny",reason(j)[:40])
rc,j,_=hook("pretooluse",pre("Edit",{"file_path":f"{CWD}/clean.txt","old_string":"a","new_string":"<名前>"})); rec("B6","B6-2","Edit にトークン",dec(j)=="deny",reason(j)[:40])
rc,j,_=hook("pretooluse",pre("Edit",{"file_path":f"{CWD}/clean.txt","old_string":"a","new_string":"<div>"})); rec("B6","B6-3","Edit <div> は通る",dec(j)=="allow",dec(j))
# マスク→復元
p=subprocess.run(["node",SG,"mask"],input=open("pii.csv").read(),capture_output=True,text=True); m=p.stdout
rec("C","C1-1","mask 出力に実値なし",all(v not in m for v in ["山田花子","佐藤一郎","1234-5678","1985/03/04"]),m.replace("\n"," / ")[:70])
rec("C","C1-2","別値は番号付き","<名前2>" in m and "<電話番号2>" in m,"")
p2=subprocess.run(["node",SG,"mask"],input="09012345678\n",capture_output=True,text=True); rec("C","C1-3","正規化 (ハイフンなし=同トークン)",p2.stdout.strip()=="<電話番号>",p2.stdout.strip())
rc,j,_=hook("pretooluse",pre("Write",{"file_path":f"{CWD}/out.txt","content":"<名前>さん <電話番号> <API_Key> <div>"})); up=(j.get("hookSpecificOutput") or {}).get("updatedInput",{}).get("content","")
rec("C","C2-1","Write で復元 (秘密は不可, <div> 無視)","山田花子" in up and "09012345678" in up.replace("-","") and "<API_Key>" in up and "<div>" in up, up[:50])
rc,j,_=hook("pretooluse",pre("Bash",{"command":"rg '<名前2>' pii.csv"})); up=(j.get("hookSpecificOutput") or {}).get("updatedInput",{}).get("command","")
rec("C","C2-2","Bash コマンド内トークン復元","佐藤一郎" in up, "復元済" if "佐藤一郎" in up else up[:40])
st=os.stat(".git/claude-secret-guard/map.json"); rec("C","C3-1","map.json 0600",oct(st.st_mode)[-3:]=="600",oct(st.st_mode)[-3:])
rc,j,_=hook("posttooluse",{"hook_event_name":"PostToolUse","tool_name":"mcp__x__y","tool_input":{},"tool_response":{"rows":[{"name":"山田花子","tel":"090-1234-5678"}]}}); o=json.dumps((j.get("hookSpecificOutput") or {}).get("updatedMCPToolOutput"),ensure_ascii=False)
rec("B8","B8-1","MCP ネスト JSON マスク","山田花子" not in o and "1234-5678" not in o, o[:60])
# fail-closed / lockdown
cfg=json.load(open(os.environ["SECRET_GUARD_CONFIG"])); bad=dict(cfg); bad["analyzer"]=dict(cfg["analyzer"],url="http://127.0.0.1:5999/analyze",timeoutMs=1000); json.dump(bad,open("bad.json","w"))
rc,j,err=hook("userprompt",{"prompt":"hello"},{"SECRET_GUARD_CONFIG":f"{CWD}/bad.json"}); rec("B12","B12-1","Presidio 停止 → exit 2 で停止",rc==2,err.strip()[:50])
rc,j,_=hook("userprompt",{"prompt":"山田花子"},{"SECRET_GUARD":"off"}); rec("B12","B12-2","SECRET_GUARD=off は policy 下で無効",dec(j)=="block",dec(j))
open(".claude/secret-guard.off","w") if os.path.isdir(".claude") else (os.makedirs(".claude"),open(".claude/secret-guard.off","w"))
rc,j,_=hook("userprompt",{"prompt":"山田花子"}); rec("B12","B12-3",".claude/secret-guard.off も無効",dec(j)=="block",dec(j)); os.remove(".claude/secret-guard.off")
json.dump(R,open("results.json","w"),ensure_ascii=False)
f=[r for r in R if r[3]=="FAIL"]; print(f"\nTOTAL {len(R)}  PASS {len(R)-len(f)}  FAIL {len(f)}")
