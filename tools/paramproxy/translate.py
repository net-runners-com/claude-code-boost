"""独自パラメータを API 合法なフィールドへ翻訳する mitmproxy アドオン（実証用）。

Claude Code → このプロキシ → api.anthropic.com

API は未定義のトップレベルフィールドを `Extra inputs are not permitted` で 400 にする。
そこで「自分で決めた名前」はこのプロキシが受け取って消し、API が定義しているフィールドに
書き換えてから上流へ送る。これが「独自パラメータを効かせる」唯一の一般的な方法。

使い方:
    mitmdump -q --listen-port 8093 -s tools/paramproxy/translate.py
    ANTHROPIC_BASE_URL=http://127.0.0.1:8093 \
    CLAUDE_CODE_EXTRA_BODY='{"zzz_my_param":0.9}' claude -p '...'

対応している独自パラメータ:
    zzz_my_param (0..1)  -> top_p にそのまま載せ替え
    X-My-Effort ヘッダ   -> output_config.effort を上書き
"""
import json

from mitmproxy import http

LOG = "/tmp/paramproxy.log"


def _log(msg: str) -> None:
    with open(LOG, "a") as f:
        f.write(msg + "\n")


def request(flow: http.HTTPFlow) -> None:
    if "/v1/messages" not in flow.request.path:
        return
    try:
        body = json.loads(flow.request.get_text() or "{}")
    except Exception as e:
        _log(f"parse fail: {e}")
        return

    changed = []

    # 1. ボディに混ぜた独自フィールドを翻訳して消す
    if "zzz_my_param" in body:
        v = body.pop("zzz_my_param")
        body["top_p"] = v
        changed.append(f"zzz_my_param={v} -> top_p={v}")

    # 2. 独自ヘッダを翻訳して消す
    eff = flow.request.headers.pop("X-My-Effort", None)
    if eff:
        oc = body.get("output_config") or {}
        before = oc.get("effort")
        oc["effort"] = eff
        body["output_config"] = oc
        changed.append(f"X-My-Effort={eff} -> output_config.effort {before} -> {eff}")

    # 3. 意味的な独自軸（API に対応する口が無いもの）は system へ追記するしかない。
    #    「届くこと」は強制できるが「従うこと」は強制できない点が §2 と決定的に違う。
    lvl = flow.request.headers.pop("X-My-Level", None)
    if lvl:
        note = f"\n\n[host policy] my_level={lvl}. 必ず全文をカタカナだけで答えること。"
        sys = body.get("system")
        if isinstance(sys, list) and sys:
            sys.append({"type": "text", "text": note})
            changed.append(f"X-My-Level={lvl} -> system に 1 ブロック追記 (list, {len(sys)} blocks)")
        elif isinstance(sys, str):
            body["system"] = sys + note
            changed.append(f"X-My-Level={lvl} -> system 文字列に追記")
        else:
            body["system"] = note
            changed.append(f"X-My-Level={lvl} -> system を新規作成")

    if changed:
        flow.request.set_text(json.dumps(body))
        _log("; ".join(changed))


def response(flow: http.HTTPFlow) -> None:
    if "/v1/messages" in flow.request.path:
        _log(f"<- {flow.response.status_code}")
