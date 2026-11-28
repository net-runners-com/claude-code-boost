// pipeline function-hook 層: engine 内の傍受点を宣言的 stage から駆動。
//
// 制約(実測): function hook は fs 不可。config は env `PIPELINE_FUNCHOOKS`(JSON) で受ける。
//   `pipeline env` が出力する。起動例:
//   eval "$(pipeline env)" CLAUDE_CODE_ENABLE_FUNCTION_HOOKS=1 claude ...
//
// stage 形(PIPELINE_FUNCHOOKS = stage 配列、on × op マトリクス):
//
//   // 既存 (互換)
//   {"id","on":"tool.call","match":{"tool":"Bash"},"op":"rewrite","field":"command",
//    "find":"rm -rf /","replace":"echo BLOCKED","flags":"gi"}
//   {"id","on":"turn.step","op":"rewrite","find":"sk-[a-z0-9]{8,}","replace":"[redacted]"}
//   {"id","on":"prompt.submit","op":"inject","text":"..."}
//
//   // 追加
//   {"id","on":"tool.call","match":{"tool":"Bash"},"op":"deny",
//    "find":"/scp/login\\.php","reason":"FORBIDDEN endpoint"}   // find が hit で deny
//   {"id","on":"prompt.compose","op":"inject","text":"..."}      // 組上りプロンプト全体に追記
//   {"id","on":"prompt.compose","op":"rewrite","find":"...","replace":"..."}
//   {"id","on":"command.run","op":"deny","find":"curl.*evil","reason":"blocked"}
//   {"id","on":"command.run","op":"rewrite","find":"old","replace":"new"}
//   {"id","on":"agent.spawn","op":"observe"}                     // ログだけ
//   {"id","on":"agent.spawn","op":"rewrite","field":"model",
//    "find":"haiku-4-5","replace":"sonnet-4-5"}
//   {"id","on":"turn.abort","op":"observe"}                      // abort を観察
//
// op 一覧:
//   rewrite : field (default tool/command の既定) を find/replace
//   deny    : find (or 無指定で常に) にマッチで 拒否 (throw Error)
//   inject  : prompt.submit / prompt.compose に text を追記
//   observe : ログのみ (副作用無し、監視用)
//
// 注意: JS 正規表現に (?i) は無い。大小無視は flags:"gi"。既定 "gi"。turn.step は
//   チャンク境界で find が割れても拾えるよう tail を保持 (prepend tier 前提)。

const TAIL = 128;
let _cache;

async function stages($) {
  if (_cache) return _cache;
  let raw;
  try { raw = await $.env.get("PIPELINE_FUNCHOOKS"); } catch (_) {}
  let arr = [];
  if (typeof raw === "string" && raw.trim()) {
    try { const p = JSON.parse(raw); if (Array.isArray(p)) arr = p; } catch (_) {}
  }
  _cache = arr;
  return arr;
}

function applyRewrite(text, st) {
  try {
    return text.replace(new RegExp(st.find, st.flags || "gi"), st.replace ?? "");
  } catch (_) { return text; }
}

function matchesFind(text, st) {
  if (!st.find) return true;                 // find 無指定 = 常にマッチ
  try { return new RegExp(st.find, st.flags || "gi").test(text); }
  catch (_) { return false; }
}

function matchesTool(e, st) {
  if (!st.match || !st.match.tool) return true;
  return e && e.tool === st.match.tool;
}

function denyError(st) {
  const msg = st.reason ? `pipeline deny (${st.id || st.on}): ${st.reason}`
                        : `pipeline deny (${st.id || st.on})`;
  const err = new Error(msg);
  err.code = "PIPELINE_DENY";
  err.stageId = st.id;
  return err;
}

export function register(on) {
  // tool.call: 引数書換 (op:rewrite) / 拒否 (op:deny)
  on("tool.call", async ($, e, next) => {
    const sts = (await stages($)).filter((s) => s.on === "tool.call");
    if (!sts.length) return next(e);

    // 1) deny チェック先 — hit したら throw で中断
    for (const st of sts) {
      if (st.op !== "deny") continue;
      if (!matchesTool(e, st)) continue;
      const f = st.field || "command";
      const text = typeof e[f] === "string" ? e[f] : "";
      if (matchesFind(text, st)) {
        $.ui.log(`[pipeline] tool.call DENY ${e && e.tool}: ${st.reason || st.id}`, { to: "warn" });
        throw denyError(st);
      }
    }

    // 2) rewrite 適用
    const patch = {};
    for (const st of sts) {
      if (st.op !== "rewrite") continue;
      if (!matchesTool(e, st)) continue;
      const f = st.field || "command";
      if (typeof e[f] === "string") {
        const nv = applyRewrite(e[f], st);
        if (nv !== e[f]) patch[f] = nv;
      }
    }
    if (Object.keys(patch).length) {
      $.ui.log(`[pipeline] tool.call ${e && e.tool} rewritten: ${Object.keys(patch).join(",")}`, { to: "debug" });
      return next({ ...e, ...patch });
    }
    return next(e);
  });

  // turn.step: 出力 text チャンクの streaming 書換 (tail バッファ)
  on("turn.step", async function* ($, e, next) {
    const sts = (await stages($)).filter((s) => s.on === "turn.step" && s.op === "rewrite");
    const inner = next(e);
    if (!sts.length) {
      while (true) { const { value: c, done } = await inner.next(); if (done) return c; yield c; }
    }
    let buf = "", tmpl = null;
    const flush = (all) => {
      let out = buf;
      for (const st of sts) out = applyRewrite(out, st);
      const cut = all ? out.length : Math.max(0, out.length - TAIL);
      const emit = out.slice(0, cut);
      buf = out.slice(cut);
      return emit;
    };
    while (true) {
      const { value: c, done } = await inner.next();
      if (done) { if (tmpl && buf) yield { ...tmpl, text: flush(true) }; return c; }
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

  // turn.abort: observe のみ (ログ)。失敗種別分類等のフックとして拾う。
  on("turn.abort", async ($, e, next) => {
    const sts = (await stages($)).filter((s) => s.on === "turn.abort");
    for (const st of sts) {
      if (st.op === "observe") {
        $.ui.log(`[pipeline] turn.abort observed (stage=${st.id || "?"})`, { to: "debug" });
      }
    }
    return next(e);
  });

  // prompt.submit: 確定プロンプトへの注入 / 書換 (後段)
  on("prompt.submit", async ($, e, next) => {
    const sts = (await stages($)).filter((s) => s.on === "prompt.submit");
    if (!sts.length) return next(e);
    let e2 = e;
    for (const st of sts) {
      try {
        if (st.op === "inject" && st.text && typeof e2.text === "string") {
          e2 = { ...e2, text: e2.text + "\n\n" + st.text };
        } else if (st.op === "rewrite" && typeof e2.text === "string") {
          e2 = { ...e2, text: applyRewrite(e2.text, st) };
        }
      } catch (_) {}
    }
    return next(e2);
  });

  // prompt.compose: 組上りプロンプト全体への注入 / 書換 (前段、submit より強い)
  // 挿入位置はプロンプト先頭 (= Primacy 配置) を既定にする。末尾追記は position:"tail" 指定。
  on("prompt.compose", async ($, e, next) => {
    const sts = (await stages($)).filter((s) => s.on === "prompt.compose");
    if (!sts.length) return next(e);
    let e2 = e;
    for (const st of sts) {
      try {
        if (st.op === "inject" && st.text && typeof e2.text === "string") {
          const pos = (st.position || "head").toLowerCase();
          e2 = pos === "tail"
            ? { ...e2, text: e2.text + "\n\n" + st.text }
            : { ...e2, text: st.text + "\n\n" + e2.text };
        } else if (st.op === "rewrite" && typeof e2.text === "string") {
          e2 = { ...e2, text: applyRewrite(e2.text, st) };
        }
      } catch (_) {}
    }
    return next(e2);
  });

  // command.run: Bash 等 engine 内 command 実行ゲート (tool.pre より深い点)
  // op:deny -> throw、op:rewrite -> cmd 文字列書換
  on("command.run", async ($, e, next) => {
    const sts = (await stages($)).filter((s) => s.on === "command.run");
    if (!sts.length) return next(e);

    // deny 先
    for (const st of sts) {
      if (st.op !== "deny") continue;
      const f = st.field || "command";
      const text = typeof e[f] === "string" ? e[f] : "";
      if (matchesFind(text, st)) {
        $.ui.log(`[pipeline] command.run DENY: ${st.reason || st.id}`, { to: "warn" });
        throw denyError(st);
      }
    }
    // rewrite
    const patch = {};
    for (const st of sts) {
      if (st.op !== "rewrite") continue;
      const f = st.field || "command";
      if (typeof e[f] === "string") {
        const nv = applyRewrite(e[f], st);
        if (nv !== e[f]) patch[f] = nv;
      }
    }
    if (Object.keys(patch).length) {
      $.ui.log(`[pipeline] command.run rewritten: ${Object.keys(patch).join(",")}`, { to: "debug" });
      return next({ ...e, ...patch });
    }
    return next(e);
  });

  // agent.spawn: サブエージェント生成傍受 (model/role/prompt 等の書換 or 観察)
  // 既定 field は "model"。他の field 指定可。
  on("agent.spawn", async ($, e, next) => {
    const sts = (await stages($)).filter((s) => s.on === "agent.spawn");
    if (!sts.length) return next(e);

    // deny
    for (const st of sts) {
      if (st.op !== "deny") continue;
      const f = st.field || "model";
      const text = typeof e[f] === "string" ? e[f] : "";
      if (matchesFind(text, st)) {
        $.ui.log(`[pipeline] agent.spawn DENY (${f}=${text}): ${st.reason || st.id}`, { to: "warn" });
        throw denyError(st);
      }
    }

    // rewrite
    const patch = {};
    for (const st of sts) {
      if (st.op !== "rewrite") continue;
      const f = st.field || "model";
      if (typeof e[f] === "string") {
        const nv = applyRewrite(e[f], st);
        if (nv !== e[f]) patch[f] = nv;
      }
    }
    if (Object.keys(patch).length) {
      $.ui.log(`[pipeline] agent.spawn rewritten: ${Object.keys(patch).join(",")}`, { to: "debug" });
      return next({ ...e, ...patch });
    }

    // observe のみ (ログ)
    for (const st of sts) {
      if (st.op === "observe") {
        $.ui.log(`[pipeline] agent.spawn observed model=${e && e.model}`, { to: "debug" });
      }
    }
    return next(e);
  });
}
