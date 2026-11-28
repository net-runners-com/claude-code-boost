// inject — 前セッションの蒸留を会話の最初(既定)だけ context に差し込む。
//
// 設定はすべて外部から渡す(ハードコードしない)。function hook は fs 不可なので env で受ける。
//   INJECT         差し込む内容そのもの(動的・巨大。パスではなく中身)
//   INJECT_CONFIG  挙動の JSON: { "once": true, "position": "tail" }
//     once      : true=最初の1ターンのみ / false=毎ターン
//     position  : "tail"=context 末尾(既定) / "head"=先頭
// 設定ファイル config/inject.json を使うなら起動時に流す:
//   INJECT="$(graft snapshot <id>)" INJECT_CONFIG="$(cat ~/.claude/config/inject.json)" \
//   CLAUDE_CODE_ENABLE_FUNCTION_HOOKS=1 claude
// prompt.submit で e.context に1ブロック足す(= additionalContext 相当)。

const DEFAULTS = { once: true, position: "tail" };
let injected = false;

async function getConfig($) {
  let raw;
  try { raw = await $.env.get("INJECT_CONFIG"); } catch (_) {}
  let c = { ...DEFAULTS };
  if (typeof raw === "string" && raw.trim()) {
    try { c = { ...c, ...JSON.parse(raw) }; } catch (_) {}
  }
  return c;
}

export function register(on) {
  on("prompt.submit", async ($, e, next) => {
    const cfg = await getConfig($);
    if (cfg.once && injected) return next(e);
    let body;
    try { body = await $.env.get("INJECT"); } catch (_) { body = undefined; }
    if (typeof body !== "string" || !body.trim()) return next(e);
    injected = true;
    const ctx = e.context ?? [];
    const nctx = cfg.position === "head" ? [body, ...ctx] : [...ctx, body];
    return next({ ...e, context: nctx });
  });
}
