"""Cut pages into passages that make sense on their own.

A passage never crosses a page, follows the headings, and only splits a list
between items and a table between rows, repeating the table's header.
"""

import hashlib
import re
from dataclasses import dataclass

from grounded.pages import Block, Page, Section

MAX_WORDS = 260
MIN_WORDS = 60


@dataclass(frozen=True)
class Chunk:
    page: str
    title: str
    path: tuple[str, ...]
    url: str
    text: str
    controlled: bool = False

    @property
    def heading(self) -> str:
        return " > ".join(self.path)

    @property
    def indexed_text(self) -> str:
        """What the search sees: the headings give a passage its context."""
        return f"{self.heading}\n\n{self.text}"

    @property
    def id(self) -> str:
        """Depends only on the content, so an unchanged passage keeps its id when a page is edited."""
        return hashlib.sha256("\x1f".join((self.page, self.heading, self.text)).encode()).hexdigest()[:32]


def chunk_page(page: Page, max_words: int = MAX_WORDS, min_words: int = MIN_WORDS) -> list[Chunk]:
    """Pack each section, joining short neighbours that share the heading above them."""
    chunks: list[Chunk] = []
    group: list[Section] = []

    def flush() -> None:
        if group:
            chunks.extend(_pack(page, group, max_words))
            group.clear()

    for section in page.sections:
        size = _words(section)
        joined = sum(map(_words, group)) + size
        together = group and joined <= max_words and _related(group[0], section)
        if not together or (size >= min_words and sum(map(_words, group)) >= min_words):
            flush()
        group.append(section)
    flush()
    seen: set[str] = set()
    return [c for c in chunks if not (c.id in seen or seen.add(c.id))]


def _related(first: Section, second: Section) -> bool:
    """Same parent heading, or the second one sits below the first."""
    parent = first.path[:-1] if len(first.path) > 1 else first.path
    return second.path[: len(parent)] == parent


def _words(section: Section) -> int:
    return sum(len(b.text.split()) for b in section.blocks)


def _pack(page: Page, group: list[Section], max_words: int) -> list[Chunk]:
    path = _common_path(group)
    pieces: list[tuple[str, int]] = []
    for section in group:
        inner = section.path[len(path) :]
        if inner:
            pieces.append((" > ".join(inner), 0))
        for block in section.blocks:
            pieces += [(text, len(text.split())) for text in split_block(block, max_words)]

    texts, current, size = [], [], 0
    for text, words in pieces:
        if current and size + words > max_words:
            texts.append("\n\n".join(current))
            current, size = [], 0
        current.append(text)
        size += words
    if current:
        texts.append("\n\n".join(current))
    # A few words left over at the end read better with the passage before them.
    if len(texts) > 1 and len(texts[-1].split()) < 25:
        tail = texts.pop()
        texts[-1] += "\n\n" + tail

    url = page.url + (f"#{group[0].anchor}" if group[0].anchor else "")
    return [Chunk(page.path, page.title, tuple(path), url, text, page.controlled) for text in texts]


def _common_path(group: list[Section]) -> list[str]:
    path = list(group[0].path)
    for section in group[1:]:
        while section.path[: len(path)] != path:
            path.pop()
    return path


def split_block(block: Block, max_words: int) -> list[str]:
    if len(block.text.split()) <= max_words:
        return [block.text]
    if block.kind == "table":
        lines = block.text.splitlines()
        header = "\n".join(lines[:2])
        return [f"{header}\n{rows}" for rows in _fill(lines[2:], max_words - len(header.split()), "\n")]
    if block.kind == "list":
        items = re.split(r"\n(?=(?:- |\d+[.)] ))", block.text)
        if len(items) == 1:
            items = block.text.splitlines()
        return _fill(items, max_words, "\n")
    if block.kind == "code":
        return _fill(block.text.splitlines(), max_words, "\n")
    return _fill(re.split(r"(?<=[.!?])\s+", block.text), max_words, " ")


def _fill(parts: list[str], max_words: int, joiner: str) -> list[str]:
    out, current, size = [], [], 0
    for part in parts:
        words = len(part.split())
        if words > max_words:  # One huge item: cut it by words as a last resort.
            if current:
                out.append(joiner.join(current))
                current, size = [], 0
            tokens = part.split()
            out += [" ".join(tokens[i : i + max_words]) for i in range(0, words, max_words)]
            continue
        if current and size + words > max_words:
            out.append(joiner.join(current))
            current, size = [], 0
        current.append(part)
        size += words
    if current:
        out.append(joiner.join(current))
    return out


def fixed_windows(page: Page, words: int = 200, overlap: int = 40) -> list[Chunk]:
    """The usual baseline: equal windows that ignore structure. Used only to compare."""
    text = "\n\n".join("\n\n".join([s.path[-1], *(b.text for b in s.blocks)]) for s in page.sections)
    spans = [m.span() for m in re.finditer(r"\S+", text)]
    out = []
    for start in range(0, len(spans), words - overlap):
        window = spans[start : start + words]
        out.append(Chunk(page.path, page.title, (page.title,), page.url, text[window[0][0] : window[-1][1]]))
        if start + words >= len(spans):
            break
    return out
