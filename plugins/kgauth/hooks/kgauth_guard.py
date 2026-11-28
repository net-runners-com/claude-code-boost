#!/usr/bin/env python3
"""PreToolUse(Bash): .kgauth のあるプロジェクトで、kgauth を通さない kaggle の書き込みを止める。

書き換えではなく deny にしているのは cfauth と同じ理由（rtk 等の書き換えフックと後勝ちで競合する）。
判定に失敗したら黙って通す。フックが原因で作業が止まる方が困る。
"""
import json
import os
import re
import sys

DIRNAME = ".kgauth"
KAGGLE = re.compile(r"(?:^|[;&|(\s])kaggle\s")
# アカウントを取り違えると実害が出るもの（GPU 枠を食う・他人のアカウントに公開物が増える・消える）
MUTATING = re.compile(r"\b(push|create|version|delete|init|submit|upload)\b")


def find_root(start):
    store = os.path.abspath(os.environ.get("KGAUTH_HOME") or os.path.join(os.path.expanduser("~"), DIRNAME))
    d = os.path.abspath(start)
    while d and d != os.path.dirname(d):
        c = os.path.join(d, DIRNAME)
        if os.path.isdir(c) and os.path.abspath(c) != store:
            return d
        d = os.path.dirname(d)
    return None


def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        return
    if data.get("tool_name") != "Bash":
        return
    cmd = (data.get("tool_input") or {}).get("command") or ""
    if not KAGGLE.search(cmd) or not MUTATING.search(cmd):
        return
    if "KAGGLE_API_TOKEN" in cmd or re.search(r"\bkgauth\b", cmd):
        return
    # スクリプト越しに kaggle を呼ぶ場合（push_queue.sh 等）は拾えない。直接の呼び出しだけを見る
    root = find_root(data.get("cwd") or os.getcwd())
    if not root:
        return
    reason = (
        f"このプロジェクトは Kaggle のアカウントを分離している ({root}/{DIRNAME})。\n"
        "素の kaggle は ~/.kaggle/access_token のアカウントで実行され、別アカウントの\n"
        "GPU 枠を使ったり、別アカウントに公開物を作ったりする。\n\n"
        f"次の形で実行する:\n  kgauth run -- {cmd.strip()}\n\n"
        "有効なアカウントは 'kgauth status'、登録済みは 'kgauth accounts' で確認できる。"
    )
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                             "permissionDecisionReason": reason}}, ensure_ascii=False))


if __name__ == "__main__":
    main()
