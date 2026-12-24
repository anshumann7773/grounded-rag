"""Small stand-ins for the models, so the tests need no downloads and finish in seconds."""

import json
import zlib
from pathlib import Path

import numpy as np
import pytest

from grounded import bm25
from grounded.chunks import Chunk
from grounded.ingest import Access, VectorCache, sync
from grounded.store import Store

ROOT = Path(__file__).resolve().parent.parent


class WordEmbedder:
    """Texts that share words get similar vectors."""

    def documents(self, texts, batch_size=16):
        out = np.zeros((len(texts), 64), dtype=np.float32)
        for row, text in zip(out, texts):
            for term in bm25.terms(text):
                row[zlib.crc32(term.encode()) % 64] += 1
            row += 1e-3
        return out / np.linalg.norm(out, axis=1, keepdims=True)

    def query(self, text):
        return self.documents([text])[0]


class YesChecker:
    """Uses the real quote and number tests, and trusts every sentence otherwise."""

    def __new__(cls):
        from grounded.checks import Checker

        checker = Checker.__new__(Checker)
        checker.threshold = 0.5
        checker.support = lambda sentence, passage, heading="": (1.0, [])
        return checker


class Says:
    """A language model with a fixed answer, sent a few letters at a time."""

    def __init__(self, *sentences, answered=True):
        items = [{"passage": p, "quote": q, "sentence": s} for p, q, s in sentences]
        self.model = "test-model"
        self.text = json.dumps({"answered": answered, "sentences": items})

    def stream(self, system, user, schema):
        for i in range(0, len(self.text), 7):
            yield self.text[i : i + 7]


@pytest.fixture
def embedder():
    return WordEmbedder()


@pytest.fixture
def checker():
    return YesChecker()


@pytest.fixture
def store():
    return Store(":memory:")


@pytest.fixture
def index(store, embedder, tmp_path):
    access = Access(ROOT / "access.yaml")
    cache = VectorCache(tmp_path / "vectors.npz")
    return lambda chunks, day: sync(store, chunks, embedder, cache, access, day)


def chunk(text, page="handbook/a.md", heading="Page"):
    return Chunk(page, heading, (heading,), "https://handbook.gitlab.com/handbook/a/", text)
