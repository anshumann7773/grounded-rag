"""Read Markdown pages: front matter, Hugo shortcodes, and a clean list of sections.

The text kept here is the text that is searched, quoted and shown, so a quote
that passes the citation check can be found word for word on the screen.
"""

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from markdown_it import MarkdownIt

SITE = "https://handbook.gitlab.com"

FRONT_MATTER = re.compile(r"\A\s*---\s*\n(.*?)\n---\s*(?:\n|\Z)", re.S)
COMMENT = re.compile(r"<!--.*?-->", re.S)
FENCE = re.compile(r"^( *)(```+|~~~+).*?^ *\2[^\n]*$", re.S | re.M)
SHORTCODE = re.compile(r"\{\{[<%]\s*(/?)\s*([\w/-]*)(.*?)[%>]\}\}", re.S)
SHORTCODE_TITLE = re.compile(r"\b(?:title|summary|header|name)\s*=\s*\"([^\"]*)\"")
FIRST_ARGUMENT = re.compile(r"^\s*\"([^\"]*)\"")
HTML_TAG = re.compile(
    r"</?(?:a|abbr|b|big|blockquote|br|center|code|dd|details|div|dl|dt|em|figure|figcaption|font|h[1-6]|hr|i|iframe|img|input|ins|kbd|li|"
    r"mark|ol|option|p|path|pre|script|select|small|source|span|strong|style|sub|summary|sup|svg|table|tbody|td|th|thead|tr|u|ul|video)"
    r"(?:\s[^<>]*)?/?>",
    re.I,
)
HTML_DROP = re.compile(r"<(script|style|svg)\b.*?</\1>", re.S | re.I)
IMAGE = re.compile(r"!\[([^\]]*)\]\((?:[^()\s]|\([^()]*\))*(?:\s+\"[^\"]*\")?\)")
LINK = re.compile(r"\[((?:[^\[\]]|\[[^\[\]]*\])+)\]\((?:[^()\s]|\([^()]*\))*(?:\s+\"[^\"]*\")?\)")
REFERENCE_LINK = re.compile(r"\[([^\[\]]+)\]\[[^\[\]]*\]")
AUTO_LINK = re.compile(r"<(https?://[^>\s]+)>")
ATTRIBUTES = re.compile(r"\s*\{[#.:][^{}\n]*\}")
EMPHASIS = re.compile(r"(?<![\w*])(\*{1,3})(?=\S)(.+?)(?<=\S)\1(?![\w*])", re.S)
UNDERSCORES = re.compile(r"(?<![\w_])(_{1,3})(?=\S)(.+?)(?<=\S)\1(?![\w_])", re.S)

_markdown = MarkdownIt("commonmark").enable("table")


@dataclass
class Block:
    """One paragraph, list, table or code block."""

    kind: str
    text: str


@dataclass
class Section:
    """The text under one heading. `path` holds the headings above it, the page title first."""

    path: list[str]
    anchor: str
    blocks: list[Block] = field(default_factory=list)


@dataclass
class Page:
    path: str
    title: str
    url: str
    controlled: bool
    sections: list[Section]


def read_page(path: str, source: str, includes: Path | None = None) -> Page:
    """Parse one Markdown file. `path` is relative to the content folder."""
    meta, body = split_front_matter(source)
    lines = simplify(body, includes).splitlines()
    title = str(meta.get("title") or "").strip()

    sections: list[Section] = []
    headings: list[tuple[int, str]] = []
    used_anchors: dict[str, int] = {}
    tokens = _markdown.parse("\n".join(lines))
    if not title:
        title = next(
            (clean(tokens[i + 1].content) for i, t in enumerate(tokens) if t.type == "heading_open"),
            Path(path).stem.replace("-", " ").capitalize(),
        )
    sections.append(Section([title], ""))

    for i, token in enumerate(tokens):
        if token.level != 0 or token.map is None or token.nesting < 0:
            continue
        if token.type == "heading_open":
            text = clean(tokens[i + 1].content)
            if not text:
                continue
            level = int(token.tag[1])
            headings = [h for h in headings if h[0] < level] + [(level, text)]
            above = [h for _, h in headings]
            if above[0] == title:
                above = above[1:]
            sections.append(Section([title, *above], unique_anchor(text, used_anchors)))
            continue
        raw = "\n".join(lines[token.map[0] : token.map[1]])
        kind = {
            "bullet_list_open": "list",
            "ordered_list_open": "list",
            "table_open": "table",
            "fence": "code",
            "code_block": "code",
        }.get(token.type, "text")
        text = raw.strip("\n") if kind == "code" else clean(raw)
        if text and token.type != "hr":
            sections[-1].blocks.append(Block(kind, text))

    return Page(path, title, page_url(path), bool(meta.get("controlled_document")), [s for s in sections if s.blocks])


def split_front_matter(source: str) -> tuple[dict, str]:
    match = FRONT_MATTER.match(source)
    if not match:
        return {}, source
    try:
        meta = yaml.safe_load(match[1])
    except yaml.YAMLError:
        meta = None
    return (meta if isinstance(meta, dict) else {}), source[match.end() :]


def simplify(body: str, includes: Path | None, depth: int = 0) -> str:
    """Remove comments and HTML, and turn shortcodes into plain text. Code blocks stay as they are."""

    def shortcode(match: re.Match) -> str:
        closing, name, rest = match.groups()
        if closing:
            return "\n"
        if name == "include" and includes and depth < 3:
            target = FIRST_ARGUMENT.match(rest)
            file = (includes / target[1]).resolve() if target else None
            if file and file.is_file() and file.is_relative_to(includes.resolve()):
                return "\n" + simplify(split_front_matter(file.read_text("utf-8"))[1], includes, depth + 1) + "\n"
            return ""
        if name in ("yes", "no"):
            return name
        if name.startswith("member-by-name"):
            argument = FIRST_ARGUMENT.match(rest)
            return argument[1] if argument else ""
        heading = SHORTCODE_TITLE.search(rest)
        if heading and name in ("alert", "details", "panel", "card", "note"):
            return f"\n{heading[1]}\n\n"
        return ""

    def prose(text: str) -> str:
        text = HTML_DROP.sub("", COMMENT.sub("", text))
        text = SHORTCODE.sub(shortcode, text)
        return re.sub(r"<br\s*/?>", " ", text, flags=re.I)

    out, end = [], 0
    for fence in FENCE.finditer(body):
        out += [prose(body[end : fence.start()]), fence[0]]
        end = fence.end()
    return "".join([*out, prose(body[end:])])


def clean(text: str) -> str:
    """Strip Markdown marks that a reader never sees, and keep the words."""
    text = HTML_TAG.sub("", IMAGE.sub(r"\1", text))
    text = AUTO_LINK.sub(r"\1", text)
    for _ in range(2):
        text = LINK.sub(r"\1", text)
    text = REFERENCE_LINK.sub(r"\1", text)
    text = ATTRIBUTES.sub("", text)
    for _ in range(2):
        text = UNDERSCORES.sub(r"\2", EMPHASIS.sub(r"\2", text))
    text = re.sub(r"\\([\\`*_{}\[\]()#+.!|<>-])", r"\1", text)
    text = text.replace("`", "").replace("&nbsp;", " ").replace("&amp;", "&").replace("\u00a0", " ")
    text = re.sub(r"(?m)^( *)[*+] ", r"\1- ", text)
    text = re.sub(r"(?m)^ *> ?", "", text)
    text = re.sub(r"(?<=\S)[ \t]{2,}", " ", text)
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"(?m)[ \t]+$", "", text)).strip("\n")


def unique_anchor(heading: str, used: dict[str, int]) -> str:
    """The id Hugo gives a heading, so that links open at the right place."""
    anchor = re.sub(r"[^\w\- ]", "", heading.lower()).strip().replace(" ", "-")
    count = used.get(anchor, 0)
    used[anchor] = count + 1
    return f"{anchor}-{count}" if count else anchor


def page_url(path: str) -> str:
    parts = path.removesuffix(".md").split("/")
    if parts[-1] in ("_index", "index"):
        parts.pop()
    return "/".join([SITE, *parts, ""])
