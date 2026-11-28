// rewrite: 入力値(tool.call)と出力値(turn.step の text chunk)をルールで書き換える。
//
// 設定はすべて外部から渡す(ハードコードしない)。function hook は fs 不可なので env の JSON で受ける。
// 設定ソースの優先順: REWRITE_CONFIG(JSON) > REWRITE_RULES(旧: input/output のみ・後方互換)。
// 設定ファイル config/rewrite.json を使うなら起動時に流す:
//   REWRITE_CONFIG="$(cat ~/.claude/config/rewrite.json)" CLAUDE_CODE_ENABLE_FUNCTION_HOOKS=1 claude ...
//
// 形: { "tail":128, "field":"command", "flags":"g",
//       "input":[{"tool":"Bash","field":"command","find":"rm -rf","replace":"echo BLOCKED"}],
//       "output":[{"find":"(?i)sk-[a-z0-9]{8,}","replace":"[redacted]"}] }
// tail/field/flags は既定値で、各ルールの field/flags が優先される。
// 出力書き換えは prepend tier 必須(function-hook-tiers.md §4.4)。

const DEFAULTS = { tail: 128, field: "command", flags: "g", input: [], output: [] };
let _cache;

async function getConfig($) {
  if (_cache) return _cache;
  let raw;
  try { raw = await $.env.get("REWRITE_CONFIG"); } catch (_) {}
  if (!raw) { try { raw = await $.env.get("REWRITE_RULES"); } catch (_) {} }  // 旧名フォールバック
  let c = { ...DEFAULTS };
  if (typeof raw === "string" && raw.trim()) {
    try {
      const r = JSON.parse(raw);
      c = { ...c, ...r,
        input: Array.isArray(r.input) ? r.input : [],
        output: Array.isArray(r.output) ? r.output : [] };
    } catch (_) {}
  }
  _cache = c;
  return _cache;
}

function applyText(text, rules, defFlags) {
  let out = text;
  for (const r of rules) {
    try { out = out.replace(new RegExp(r.find, r.flags || defFlags), r.replace ?? ""); } catch (_) {}
  }
  return out;
}

export function register(on) {
  // tool.call は引数が e の top-level(§2 実測: Bash は e.command / e.description)。
  on("tool.call", async ($, e, next) => {
    const cfg = await getConfig($);
    const rules = cfg.input;
    const name = e && e.tool;
    const hit = rules.filter((r) => !r.tool || r.tool === name);
    if (!hit.length) return next(e);
    const patch = {};
    for (const r of hit) {
      const f = r.field || cfg.field;
      if (typeof e[f] === "string") {
        const nv = applyText(e[f], [r], cfg.flags);
        if (nv !== e[f]) patch[f] = nv;
      }
    }
    if (Object.keys(patch).length) {
      $.ui.log(`[rewrite] input ${name} rewritten: ${Object.keys(patch).join(",")}`, { to: "debug" });
      return next({ ...e, ...patch });
    }
    return next(e);
  });

  // 出力 text chunk の書き換え。チャンク境界で find が分断されても拾えるよう tail を保持する。
  on("turn.step", async function* ($, e, next) {
    const cfg = await getConfig($);
    const rules = cfg.output;
    const TAIL = cfg.tail;
    const inner = next(e);
    if (!rules.length) {                         // ルール無しは素通し(streaming 維持)
      while (true) { const { value: c, done } = await inner.next(); if (done) return c; yield c; }
    }
    let buf = "", tmpl = null;
    const flush = (all) => {
      const rewritten = applyText(buf, rules, cfg.flags);
      const cut = all ? rewritten.length : Math.max(0, rewritten.length - TAIL);
      const emit = rewritten.slice(0, cut);
      buf = rewritten.slice(cut);
      return emit;
    };
    while (true) {
      const { value: c, done } = await inner.next();
      if (done) {
        if (tmpl && buf) yield { ...tmpl, text: flush(true) };
        return c;
      }
      if (c && c.kind === "text" && typeof c.text === "string") {
        tmpl = c; buf += c.text;
        const emit = flush(false);
        if (emit) yield { ...tmpl, text: emit };
      } else {
        if (tmpl && buf) { yield { ...tmpl, text: flush(true) }; buf = ""; }
        yield c;
      }
    }
  });
}
// 注: session.append での safeguard 無害化は実測で不可(engine 追記行は plugin から rewrite/deny 不可)。
// safeguard の履歴除去は desafeguard プラグイン(SessionEnd で strip)に一本化した。
