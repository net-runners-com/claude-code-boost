// CDP Bridge 拡張 — chrome.debugger で対象タブに CDP を流し、ローカルブリッジ(WS)経由で
// browser-use(CDP クライアント) に中継する。
//
// 役割:
//   - ブリッジ ws://127.0.0.1:9333/ext に接続（切れたら再接続）
//   - ツールバーアイコンのクリックで「現在アクティブなタブ」に chrome.debugger を attach
//   - ブリッジから来る {id, method, params, sessionId?} を chrome.debugger.sendCommand で実行し {id,result|error} を返す
//   - chrome.debugger.onEvent を {method, params, sessionId} としてブリッジへ流す
//
// 注意: chrome.debugger の attach は「拡張がデバッグしています」バナーを出す（仕様）。

const BRIDGE_URL = "ws://127.0.0.1:9333/ext";
let ws = null;
let attached = null; // { tabId }
const PROTOCOL = "1.3";

function log(...a) { console.log("[cdp-bridge]", ...a); }

function connect() {
  try { ws = new WebSocket(BRIDGE_URL); } catch (e) { scheduleReconnect(); return; }
  ws.onopen = () => { log("bridge connected"); sendMeta(); };
  ws.onclose = () => { log("bridge closed"); ws = null; scheduleReconnect(); };
  ws.onerror = () => { try { ws.close(); } catch (_) {} };
  ws.onmessage = async (ev) => {
    let msg;
    try { msg = JSON.parse(ev.data); } catch (_) { return; }
    if (msg.type === "attach_active") { await attachActive(); return; }
    if (msg.id !== undefined && msg.method) { await handleCommand(msg); return; }
  };
}
function scheduleReconnect() { setTimeout(connect, 1000); }
function sendMeta() {
  if (ws && ws.readyState === 1) ws.send(JSON.stringify({ type: "meta", attached: !!attached, tabId: attached?.tabId }));
}

async function attachActive() {
  const [tab] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
  if (!tab) { bridgeSend({ type: "attach_result", ok: false, error: "no active tab" }); return; }
  if (attached && attached.tabId !== tab.id) { try { await chrome.debugger.detach({ tabId: attached.tabId }); } catch (_) {} attached = null; }
  try {
    await chrome.debugger.attach({ tabId: tab.id }, PROTOCOL);
    attached = { tabId: tab.id };
    log("attached to tab", tab.id, tab.url);
    bridgeSend({ type: "attach_result", ok: true, tabId: tab.id, url: tab.url });
  } catch (e) {
    bridgeSend({ type: "attach_result", ok: false, error: String(e.message || e) });
  }
}

async function handleCommand(msg) {
  if (!attached) { bridgeSend({ id: msg.id, error: { message: "not attached — click the extension icon on the target tab" } }); return; }
  try {
    const result = await chrome.debugger.sendCommand({ tabId: attached.tabId }, msg.method, msg.params || {});
    bridgeSend({ id: msg.id, result: result ?? {}, sessionId: msg.sessionId });
  } catch (e) {
    bridgeSend({ id: msg.id, error: { message: String(e.message || e) }, sessionId: msg.sessionId });
  }
}

function bridgeSend(o) { if (ws && ws.readyState === 1) ws.send(JSON.stringify(o)); }

// CDP イベントをブリッジへ中継
chrome.debugger.onEvent.addListener((source, method, params) => {
  if (!attached || source.tabId !== attached.tabId) return;
  bridgeSend({ method, params, sessionId: null });
});
chrome.debugger.onDetach.addListener((source, reason) => {
  if (attached && source.tabId === attached.tabId) { log("detached:", reason); attached = null; bridgeSend({ type: "detached", reason }); }
});

// アイコンクリックで現在のタブに attach
chrome.action.onClicked.addListener(() => attachActive());

connect();
