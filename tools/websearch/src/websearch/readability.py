"""リーダービュー相当の本文抽出(stdlib のみ)。

Safari/Firefox の Reader のように、nav/広告/サイドバー/フッタ等のボイラープレートを落として
主要コンテンツだけを取り出し、Markdown に変換する。

手順:
  1. html.parser で軽量ツリーを構築(script/style/nav/aside/footer 等は読み飛ばす)
  2. ブロック候補を本文らしさでスコア(テキスト量 × (1 - リンク密度))し最良ノードを選ぶ
  3. そのサブツリーだけを Markdown にレンダリング
本文が薄すぎる時は body 全体の素朴変換にフォールバックする。
"""
import re
import urllib.parse
from html.parser import HTMLParser

# 丸ごと捨てるタグ(本文ではない)
_SKIP = {"script", "style", "noscript", "template", "svg", "iframe", "form", "head",
         "nav", "aside", "footer", "header", "figure", "figcaption", "button",
         "select", "option", "label", "input"}
# 自己完結タグ(閉じない)
_VOID = {"br", "img", "hr", "meta", "link", "input", "source", "wbr"}
# 本文コンテナ候補
_BLOCKS = {"article", "main", "div", "section", "td", "body"}
_MIN_TEXT = 180  # これ未満ならフォールバック

# class/id でボイラープレートを判別(Readability 流)
_NEG = re.compile(r'(nav|menu|sidebar|side-bar|footer|foot|header|head|banner|masthead|'
                  r'vector-|mw-panel|mw-head|mw-foot|portal|toc|breadcrumb|comment|cookie|'
                  r'consent|promo|related|recommend|share|social|widget|hidden|modal|popup|'
                  r'newsletter|subscribe|advert|sponsor|\bad\b|-ad-|_ad_|meta-|tags?\b|pager)', re.I)
_POS = re.compile(r'(article|content|main|post|entry|body|story|text|prose|markdown|'
                  r'mw-body|mw-content)', re.I)


class _Node:
    __slots__ = ("tag", "attrs", "parent", "children")

    def __init__(self, tag, attrs=None, parent=None):
        self.tag = tag
        self.attrs = attrs or {}
        self.parent = parent
        self.children = []


class _Tree(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = _Node("#root")
        self.cur = self.root
        self.skip_depth = 0
        self.skip_tag = None

    def handle_starttag(self, tag, attrs):
        if self.skip_depth:
            if tag == self.skip_tag:
                self.skip_depth += 1
            return
        if tag in _SKIP:
            self.skip_tag, self.skip_depth = tag, 1
            return
        if tag in _VOID:
            self.cur.children.append(_Node(tag, dict(attrs), self.cur))
            return
        n = _Node(tag, dict(attrs), self.cur)
        self.cur.children.append(n)
        self.cur = n

    def handle_startendtag(self, tag, attrs):
        if not self.skip_depth and tag not in _SKIP:
            self.cur.children.append(_Node(tag, dict(attrs), self.cur))

    def handle_endtag(self, tag):
        if self.skip_depth:
            if tag == self.skip_tag:
                self.skip_depth -= 1
                if self.skip_depth == 0:
                    self.skip_tag = None
            return
        if tag in _VOID:
            return
        node = self.cur
        while node is not self.root and node.tag != tag:
            node = node.parent
        if node is not self.root:
            self.cur = node.parent

    def handle_data(self, data):
        if not self.skip_depth and data.strip():
            self.cur.children.append(data)


def _text_len(node):
    if isinstance(node, str):
        return len(node.strip())
    return sum(_text_len(c) for c in node.children)


def _link_len(node):
    if isinstance(node, str):
        return 0
    if node.tag == "a":
        return _text_len(node)
    return sum(_link_len(c) for c in node.children)


def _idclass(node):
    return f"{node.attrs.get('id', '')} {node.attrs.get('class', '')}"


def _prune(node):
    """class/id が negative なブロック要素を木から除去(positive なら残す)。"""
    kept = []
    for c in node.children:
        if isinstance(c, str):
            kept.append(c)
            continue
        ic = _idclass(c)
        if c.tag in _BLOCKS and _NEG.search(ic) and not _POS.search(ic):
            continue  # ナビ/サイドバー/フッタ等を丸ごと落とす
        _prune(c)
        kept.append(c)
    node.children = kept


def _para_count(node):
    """直下〜子孫の <p>/<li> 数(本文密度の指標)。"""
    if isinstance(node, str):
        return 0
    c = 1 if node.tag in ("p", "li") and _text_len(node) >= 25 else 0
    return c + sum(_para_count(x) for x in node.children)


def _walk_blocks(node, out):
    if isinstance(node, str):
        return
    if node.tag in _BLOCKS:
        out.append(node)
    for c in node.children:
        _walk_blocks(c, out)


def _pick_main(root):
    cands = []
    _walk_blocks(root, cands)
    best, best_score = None, 0.0
    for n in cands:
        tl = _text_len(n)
        if tl < _MIN_TEXT:
            continue
        density = _link_len(n) / tl if tl else 1.0
        if density > 0.5:                      # リンクだらけ=ナビ等
            continue
        paras = _para_count(n)
        score = (tl * (1 - density)) * (1 + paras)   # 段落が多いほど本文らしい
        ic = _idclass(n)
        if _POS.search(ic) or n.tag in ("article", "main"):
            score *= 1.6
        if _NEG.search(ic):
            score *= 0.3
        if score > best_score:
            best, best_score = n, score
    return best


def _render(node, base):
    if isinstance(node, str):
        return re.sub(r'\s+', ' ', node)
    t = node.tag
    if t == "br":
        return "\n"
    inner = "".join(_render(c, base) for c in node.children)
    stripped = inner.strip()
    if not stripped:                       # 空ブロックは何も出さない(空行スパム防止)
        return ""
    if re.fullmatch(r'h[1-6]', t):
        return f"\n\n{'#' * int(t[1])} {stripped}\n\n"
    if t in ("p", "div", "section", "article", "table", "dl"):
        return f"\n\n{stripped}\n\n"
    if t == "li":
        return f"\n- {stripped}"
    if t in ("ul", "ol"):
        return f"\n{inner.strip()}\n"
    if t == "tr":
        return f"\n{stripped}"
    if t == "blockquote":
        return f"\n\n> {stripped}\n\n"
    if t == "pre":
        return f"\n\n```\n{stripped}\n```\n\n"
    if t == "code":
        return f"`{stripped}`"
    if t in ("strong", "b"):
        return f"**{stripped}**"
    if t in ("em", "i"):
        return f"*{stripped}*"
    if t == "a":
        href = node.attrs.get("href", "")
        if base and href:
            href = urllib.parse.urljoin(base, href)
        return f"[{stripped}]({href})" if href else stripped
    return inner


def _tidy(md):
    md = re.sub(r'[ \t]+', ' ', md)
    md = re.sub(r' *\n *', '\n', md)
    md = re.sub(r'\n{3,}', '\n\n', md)
    return md.strip()


def extract_markdown(html_doc, base=""):
    """本文を抽出して Markdown を返す。抽出できなければ "" を返す(呼び出し側がフォールバック)。"""
    try:
        tb = _Tree()
        tb.feed(html_doc)
    except Exception:
        return ""
    main = _pick_main(tb.root)
    if main is None:
        return ""
    md = _tidy(_render(main, base))
    return md if len(md) >= _MIN_TEXT else ""
