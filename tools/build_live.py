"""Pack today's index into small files, so the public demo can search inside the browser.

    python -m tools.build_live data/handbook/2026-12-23 OUTPUT_FOLDER

Writes the vectors and the BM25 index (gzip), and the passages in parts of 128,
of which the browser only fetches the ones it needs.
"""

import gzip
import json
import sys
from itertools import pairwise
from pathlib import Path

import numpy as np

from grounded import bm25
from grounded.ingest import VectorCache, read_chunks
from grounded.models import ARCTIC, MINILM
from grounded.service import DATA, Service

PART = 128


def main(docs: Path, out: Path) -> None:
    service = Service()
    chunks = sorted(read_chunks(docs), key=lambda c: c.page)
    vectors = VectorCache(DATA / "vectors-arctic.npz").vectors
    (out / "passages").mkdir(parents=True, exist_ok=True)
    pack(out / "vectors.bin", np.array([vectors[c.id] for c in chunks], dtype=np.int8).tobytes())

    postings: dict[int, list[tuple[int, float]]] = {}
    forms: dict[str, str] = {}
    for number, chunk in enumerate(chunks):
        for term, weight in bm25.document_vector(chunk.indexed_text).items():
            postings.setdefault(term, []).append((number, weight))
        for word in bm25.PART.findall(chunk.indexed_text.lower()):
            if word not in forms:
                forms[word] = next(iter(bm25.terms(word)), "")
    order = sorted(postings)
    pack(out / "keywords.bin", b"".join(encode(postings[t]) for t in order))
    write(out / "keywords.json", {
        "ids": [b - a for a, b in pairwise([0, *order])],
        "counts": [len(postings[t]) for t in order],
        # A word is only listed when its stem differs, so the browser needs no stemmer.
        "stems": {word: stem for word, stem in sorted(forms.items()) if stem and stem != word},
        "stopWords": sorted(bm25.STOP_WORDS),
    })  # fmt: skip

    for start in range(0, len(chunks), PART):
        rows = [[c.id, c.path, c.url, c.text] for c in chunks[start : start + PART]]
        write(out / "passages" / f"{start // PART}.json", rows)
    groups = [service.access.group(c.page) for c in chunks]
    write(out / "index.json", {
        "passages": len(chunks), "part": PART, "dimensions": len(vectors[chunks[0].id]),
        "groups": runs(groups), "readers": service.access.readers,
        "embedder": {"repo": ARCTIC.repo, "revision": ARCTIC.revision, "file": ARCTIC.file},
        "reranker": {"repo": MINILM.repo, "revision": MINILM.revision, "file": "onnx/model_qint8_arm64.onnx"},
        "queryPrefix": service.embedder.query_prefix,
    })  # fmt: skip
    size = sum(f.stat().st_size for f in out.rglob("*") if f.is_file())
    print(f"{len(chunks):,} passages, {len(order):,} terms, {size / 1e6:.0f} MB in {out}")


def encode(posting: list[tuple[int, float]]) -> bytes:
    """Passage numbers as gaps of one or more bytes, each followed by the weight in one byte."""
    out, last = bytearray(), 0
    for number, weight in posting:
        gap, last = number - last, number
        while gap > 127:
            out.append(gap & 127 | 128)
            gap >>= 7
        out += bytes((gap, round(weight / (bm25.K1 + 1) * 255)))
    return bytes(out)


def runs(values: list[str]) -> list[list]:
    """[["everyone", 812], ["staff", 90], ...]: how many passages in a row belong to each group."""
    ends = [i for i, (a, b) in enumerate(pairwise(values), 1) if a != b] + [len(values)]
    return [[values[start], end - start] for start, end in pairwise([0, *ends])]


def pack(file: Path, data: bytes) -> None:
    file.with_suffix(".bin.gz").write_bytes(gzip.compress(data, 9, mtime=0))


def write(file: Path, data) -> None:
    file.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
