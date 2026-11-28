// リーダービュー抽出器(browser 不要)。
// stdin: HTML, argv[2]: base URL。stdout: {ok,title,byline,length,markdown} JSON。
// Mozilla Readability(Safari/Firefox Reader と同じ)+ linkedom(軽量DOM)+ Turndown(HTML→MD)。
import { parseHTML } from "linkedom";
import { Readability } from "@mozilla/readability";
import TurndownService from "turndown";

const base = process.argv[2] || "";

let html = "";
process.stdin.setEncoding("utf8");
for await (const chunk of process.stdin) html += chunk;

function fail(msg) {
  process.stdout.write(JSON.stringify({ ok: false, error: msg, markdown: "" }));
  process.exit(0);
}

let document;
try {
  ({ document } = parseHTML(html));
} catch (e) {
  fail("parse: " + e.message);
}

let article = null;
try {
  article = new Readability(document).parse();
} catch (e) {
  fail("readability: " + e.message);
}
if (!article || !article.content) fail("no article extracted");

const td = new TurndownService({
  headingStyle: "atx",
  codeBlockStyle: "fenced",
  bulletListMarker: "-",
  hr: "---",
});
// リンクは絶対URL化
td.addRule("abslink", {
  filter: (n) => n.nodeName === "A" && n.getAttribute("href"),
  replacement: (content, node) => {
    let href = node.getAttribute("href");
    try { href = new URL(href, base).href; } catch (_) {}
    return content ? `[${content}](${href})` : "";
  },
});
// 画像はノイズとして落とす
td.addRule("noimg", { filter: "img", replacement: () => "" });

let md = "";
try {
  md = td.turndown(article.content).trim();
} catch (e) {
  fail("turndown: " + e.message);
}

process.stdout.write(JSON.stringify({
  ok: md.length > 0,
  title: article.title || "",
  byline: article.byline || "",
  length: article.length || 0,
  markdown: md,
}));
