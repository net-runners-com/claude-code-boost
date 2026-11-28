#!/usr/bin/env python3
"""tests/docs/ の文書を secret-guard mask に通し、gold.json の実値が残っていないか検証する"""
import json,subprocess,os,sys
D=os.path.join(os.path.dirname(os.path.abspath(__file__)),"docs"); SG=os.path.expanduser("~/.claude/hooks/secret-guard.mjs")
os.environ.setdefault("SECRET_GUARD_CONFIG",os.path.expanduser("~/.claude/policies/secure/secret-guard.json"))
gold=json.load(open(os.path.join(D,"gold.json"))); tot=leak=0
for f in sorted(gold):
    txt=open(os.path.join(D,f)).read(); m=subprocess.run(["node",SG,"mask"],input=txt,capture_output=True,text=True,cwd=D).stdout
    miss=[v for v in gold[f] if v in m or v.replace(" ","") in m.replace(" ","")]; tot+=len(gold[f]); leak+=len(miss)
    print(f"{f:24s} {len(gold[f])-len(miss)}/{len(gold[f])}  漏れ:{miss}")
print(f"合計 {tot-leak}/{tot} マスク（漏れ {leak}）"); sys.exit(1 if leak else 0)
