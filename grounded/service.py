"""Everything a running system needs, put together from the settings."""

import os
from functools import cached_property
from pathlib import Path

from grounded import llm
from grounded.checks import Checker
from grounded.ingest import Access
from grounded.models import EMBEDDERS, RERANKERS
from grounded.search import Searcher
from grounded.store import Scope, Store

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("GROUNDED_DATA", ROOT / "data"))
EMBEDDER = os.environ.get("GROUNDED_EMBEDDER", "arctic")
RERANKER = os.environ.get("GROUNDED_RERANKER", "minilm")


class Service:
    def __init__(self, qdrant: str | None = None, embedder: str = EMBEDDER, reranker: str = RERANKER):
        self.qdrant = qdrant or os.environ.get("QDRANT_URL") or "http://localhost:6333"
        self.names = (embedder, reranker)

    @cached_property
    def store(self) -> Store:
        return Store(self.qdrant, f"handbook-{self.names[0]}")

    @cached_property
    def embedder(self):
        return EMBEDDERS[self.names[0]]()

    @cached_property
    def searcher(self) -> Searcher:
        reranker = RERANKERS[self.names[1]]() if self.names[1] != "none" else None
        return Searcher(self.store, self.embedder, reranker)

    @cached_property
    def checker(self) -> Checker:
        return Checker()

    def fetch_models(self) -> None:
        """Download every small model, so that the first question doesn't have to wait for them."""
        for model in (self.embedder, self.searcher.reranker, self.checker.span_model, self.checker.claim_model):
            if model:
                model.fetch()

    @cached_property
    def llm(self):
        return llm.from_environment()

    @cached_property
    def access(self) -> Access:
        return Access(ROOT / "access.yaml")

    def scope(self, reader: str | None = None, day: int | None = None) -> Scope:
        """An unknown reader sees only what is open to everyone."""
        readers = self.access.readers
        name = reader or next(iter(readers))
        return Scope(tuple(readers.get(name, [self.access.default])), day)
