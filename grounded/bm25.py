"""Keyword search: turn text into the sparse vectors that Qdrant scores as BM25.

Qdrant multiplies in the rarity of each word (IDF) itself, from the collection
as it is at that moment, so adding or removing pages never makes it stale.
"""

import re
import zlib
from collections import Counter

import snowballstemmer

K1 = 1.2
B = 0.75
AVERAGE_LENGTH = 110  # Terms per passage in this handbook. Fixed, so that old and new passages agree.

# Keeps CI/CD, gitlab.com, s-1 and severity::2 findable both as a whole and by their parts.
WORD = re.compile(r"[a-z0-9]+(?:(?:[./_+&'’-]|::)[a-z0-9]+)*")
THOUSANDS = re.compile(r"(?<=\d),(?=\d{3})")
PART = re.compile(r"[a-z0-9]+")
STOP_WORDS = frozenset(
    """
    a about an and any are as at be been but by can could did do does for from had has have how i if in into is it
    its me my no not of on or our should so such than that the their them then there these they this to was we
    were what when where which while who whom why will with would you your
    """.split()  # noqa: SIM905
)

_stem = snowballstemmer.stemmer("english").stemWord


def terms(text: str) -> list[str]:
    out = []
    for match in WORD.finditer(THOUSANDS.sub("", text.lower())):
        word = match[0].replace("’", "'").removesuffix("'s")
        parts = PART.findall(word)
        if len(parts) > 1:
            out.append(word)
        out += [_stem(p) for p in parts if p not in STOP_WORDS and (len(p) > 1 or p.isdigit())]
    return out


def term_id(term: str) -> int:
    return zlib.crc32(term.encode())


def document_vector(text: str) -> dict[int, float]:
    counts = Counter(terms(text))
    norm = K1 * (1 - B + B * sum(counts.values()) / AVERAGE_LENGTH)
    vector: dict[int, float] = {}
    for term, count in counts.items():
        vector[term_id(term)] = count * (K1 + 1) / (count + norm)
    return vector


def query_vector(text: str) -> dict[int, float]:
    return {term_id(term): 1.0 for term in terms(text)}
