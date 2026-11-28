#!/usr/bin/env python3
"""Stop フック検証器の例。exit0=done許可 / 非0=差し戻し。
payload は stdin(JSON)。transcript_path から最終回答を読んで検査する。"""
import sys, json, re, os
p = json.load(sys.stdin) if not sys.stdin.isatty() else {}
tp = p.get("transcript_path", "")
text = ""
if tp and os.path.isfile(tp):
    # transcript は jsonl。最後の assistant テキストをざっくり取る
    for line in open(tp):
        try:
            o = json.loads(line)
        except Exception:
            continue
        if o.get("type") == "assistant":
            c = o.get("message", {}).get("content", [])
            if isinstance(c, list):
                text = " ".join(x.get("text", "") for x in c if isinstance(x, dict))
# 例の規則: 根拠URLと免責が無ければ差し戻す
if not re.search(r"https?://", text):
    print("根拠URLが無い", file=sys.stderr); sys.exit(1)
if "免責" not in text and "本回答は法的助言では" not in text:
    print("免責文が無い", file=sys.stderr); sys.exit(1)
sys.exit(0)
