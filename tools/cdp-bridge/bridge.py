#!/usr/bin/env python3
"""CDP Bridge — browser-use(CDP クライアント) ↔ Chrome 拡張(chrome.debugger) の中継。

構成:
    browser-use --(CDP over ws: BU_CDP_WS)--> このブリッジ --(ws /ext)--> 拡張 --chrome.debugger--> Chrome タブ

やること:
    - HTTP /json/version, /json/list を返して CDP クライアントに webSocketDebuggerUrl を知らせる
    - /ext: 拡張が繋ぐ WS（1本）
    - それ以外のパス: browser-use が繋ぐ CDP WS。ブラウザ/Target ハンドシェイクを最小エミュレートし、
      ページレベルのコマンドは拡張(= chrome.debugger の対象タブ)へ転送する
    - 全メッセージを stderr にログ（--quiet で抑制）

依存: websockets（uv run か pip install websockets）
起動: uv run --with websockets tools/cdp-bridge/bridge.py  (既定 127.0.0.1:9333)
"""
import asyncio, json, sys, argparse, itertools, http

try:
    import websockets
    from websockets.server import serve
except Exception:
    print("need: pip install websockets (or: uv run --with websockets bridge.py)", file=sys.stderr); raise

HOST, PORT = "127.0.0.1", 9333
QUIET = False
ext_ws = None              # 拡張の接続
clients = set()            # browser-use 側の接続
pending = {}               # ext へ投げた id -> (client_ws, orig_id)
_idgen = itertools.count(1)
PAGE_ID = "cdpbridge-page-1"
SESSION_ID = "cdpbridge-session-1"
attached_url = "about:blank"

def log(*a):
    if not QUIET: print("[bridge]", *a, file=sys.stderr, flush=True)

def ws_url():
    return f"ws://{HOST}:{PORT}/devtools/page/{PAGE_ID}"

def page_target():
    return {"id": PAGE_ID, "type": "page", "title": "cdp-bridge",
            "url": attached_url, "attached": True,
            "webSocketDebuggerUrl": ws_url(),
            "devtoolsFrontendUrl": ""}

async def to_ext(method, params, client_ws=None, orig_id=None, session=None):
    """拡張へ CDP コマンドを投げる。結果は onmessage 側で client へ返す。"""
    global ext_ws
    if ext_ws is None:
        if client_ws is not None and orig_id is not None:
            await client_ws.send(json.dumps({"id": orig_id, "error": {"message": "extension not connected"}, **({"sessionId": session} if session else {})}))
        return
    eid = next(_idgen)
    pending[eid] = (client_ws, orig_id, session)
    await ext_ws.send(json.dumps({"id": eid, "method": method, "params": params or {}}))

# ---- 拡張側 ----
async def handle_ext(wsconn):
    global ext_ws, attached_url
    ext_ws = wsconn
    log("extension connected")
    try:
        async for raw in wsconn:
            try: msg = json.loads(raw)
            except Exception: continue
            if msg.get("type") == "attach_result":
                attached_url = msg.get("url", attached_url)
                log("attach_result:", msg.get("ok"), msg.get("url") or msg.get("error"))
                continue
            if msg.get("type") in ("meta", "detached"):
                log("ext:", msg); continue
            if "id" in msg and msg["id"] in pending:
                client_ws, orig_id, session = pending.pop(msg["id"])
                if client_ws is None: continue
                out = {"id": orig_id}
                if "result" in msg: out["result"] = msg["result"]
                if "error" in msg: out["error"] = msg["error"]
                if session: out["sessionId"] = session
                try: await client_ws.send(json.dumps(out))
                except Exception: pass
            elif "method" in msg:
                # CDP イベント: 全 browser-use クライアントへ（sessionId を付ける）
                ev = {"method": msg["method"], "params": msg.get("params", {}), "sessionId": SESSION_ID}
                data = json.dumps(ev)
                for c in list(clients):
                    try: await c.send(data)
                    except Exception: pass
    finally:
        if ext_ws is wsconn: ext_ws = None
        log("extension disconnected")

# ---- browser-use(CDP) 側 ----
async def handle_client(wsconn, path):
    clients.add(wsconn)
    log("cdp client connected:", path)
    try:
        async for raw in wsconn:
            try: msg = json.loads(raw)
            except Exception: continue
            mid = msg.get("id"); method = msg.get("method", ""); params = msg.get("params", {}) or {}; session = msg.get("sessionId")
            log("C->", mid, method, (json.dumps(params)[:80] if params else ""), ("sess="+session if session else ""))
            # --- ブラウザ/Target をローカルで処理 ---
            if method == "Target.setDiscoverTargets":
                await reply(wsconn, mid, {})
                await event(wsconn, "Target.targetCreated", {"targetInfo": page_target()})
            elif method == "Target.getTargets":
                await reply(wsconn, mid, {"targetInfos": [page_target()]})
            elif method == "Target.getTargetInfo":
                await reply(wsconn, mid, {"targetInfo": page_target()})
            elif method == "Target.setAutoAttach":
                await reply(wsconn, mid, {})
                await event(wsconn, "Target.attachedToTarget",
                            {"sessionId": SESSION_ID, "targetInfo": page_target(), "waitingForDebugger": False})
            elif method == "Target.attachToTarget":
                await reply(wsconn, mid, {"sessionId": SESSION_ID})
                await event(wsconn, "Target.attachedToTarget",
                            {"sessionId": SESSION_ID, "targetInfo": page_target(), "waitingForDebugger": False})
            elif method == "Target.activateTarget" or method == "Target.closeTarget":
                await reply(wsconn, mid, {"success": True})
            elif method in ("Browser.getVersion",):
                await reply(wsconn, mid, {"protocolVersion": "1.3", "product": "cdp-bridge",
                                          "revision": "0", "userAgent": "cdp-bridge", "jsBuild": "0"})
            elif method == "Target.getBrowserContexts":
                await reply(wsconn, mid, {"browserContextIds": []})
            else:
                # ページレベル: 拡張へ転送（sessionId は剥がす。chrome.debugger は単一タブ=ページレベル）
                await to_ext(method, params, client_ws=wsconn, orig_id=mid, session=session)
    finally:
        clients.discard(wsconn)
        log("cdp client disconnected")

async def reply(wsconn, mid, result, session=None):
    o = {"id": mid, "result": result}
    if session: o["sessionId"] = session
    await wsconn.send(json.dumps(o))

async def event(wsconn, method, params):
    await wsconn.send(json.dumps({"method": method, "params": params}))

# ---- ルーティング ----
async def router(wsconn, path):
    if path == "/ext":
        await handle_ext(wsconn)
    else:
        await handle_client(wsconn, path)

async def process_request(path, headers):
    # CDP ディスカバリ(HTTP)
    if path.startswith("/json/version"):
        body = json.dumps({"Browser": "cdp-bridge/0.0.1", "Protocol-Version": "1.3",
                           "webSocketDebuggerUrl": f"ws://{HOST}:{PORT}/devtools/browser/cdpbridge"}).encode()
        return (http.HTTPStatus.OK, [("Content-Type", "application/json")], body)
    if path.startswith("/json/list") or path == "/json":
        body = json.dumps([page_target()]).encode()
        return (http.HTTPStatus.OK, [("Content-Type", "application/json")], body)
    return None  # ws アップグレードへ

async def main():
    global QUIET
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default=HOST); ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    QUIET = a.quiet
    log(f"listening ws://{a.host}:{a.port}  (browser-use: BU_CDP_WS={ws_url()} / or http://{a.host}:{a.port})")
    log(f"extension connects to ws://{a.host}:{a.port}/ext")
    async with serve(router, a.host, a.port, process_request=process_request, max_size=50_000_000):
        await asyncio.Future()

if __name__ == "__main__":
    try: asyncio.run(main())
    except KeyboardInterrupt: pass
