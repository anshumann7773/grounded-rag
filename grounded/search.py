"""Hybrid search: meaning and keywords in parallel, merged by rank, then reranked."""

import time
from dataclasses import dataclass, field

from grounded import bm25
from grounded.models import Embedder, Reranker
from grounded.store import Hit, Scope, Store

RRF_K = 60


@dataclass
class Result:
    """One passage, with its place in every step so that a ranking can be explained."""

    hit: Hit
    dense_rank: int | None = None
    bm25_rank: int | None = None
    fused_rank: int = 0
    rerank_score: float | None = None


@dataclass
class Found:
    """`results` go to the language model. `considered` is everything the reranker looked at, best first."""

    results: list[Result]
    considered: list[Result]
    milliseconds: dict[str, int] = field(default_factory=dict)


class Searcher:
    def __init__(self, store: Store, embedder: Embedder, reranker: Reranker | None):
        self.store, self.embedder, self.reranker = store, embedder, reranker

    def search(self, question: str, scope: Scope = Scope(), limit: int = 6, depth: int = 40, pool: int = 24) -> Found:
        """`depth` hits from each index are merged, and the best `pool` of them are reranked."""
        times, start = {}, time.perf_counter()

        def lap(step: str) -> None:
            nonlocal start
            now = time.perf_counter()
            times[step], start = round((now - start) * 1000), now

        vector = self.embedder.query(question)
        lap("embed")
        dense, sparse = self.store.search(vector, bm25.query_vector(question), depth, scope)
        lap("search")
        results = fuse(dense, sparse)[:pool]
        if self.reranker:
            scores = self.reranker.scores(question, [r.hit.chunk.indexed_text for r in results])
            for result, score in zip(results, scores):
                result.rerank_score = float(score)
            results.sort(key=lambda r: -r.rerank_score)
            lap("rerank")
        return Found(results[:limit], results, times)


def fuse(dense: list[Hit], sparse: list[Hit], k: int = RRF_K) -> list[Result]:
    """Reciprocal rank fusion. Uses only the ranks, because the two kinds of score can't be compared."""
    merged: dict[str, Result] = {}
    for rank, hit in enumerate(dense, 1):
        merged[hit.id] = Result(hit, dense_rank=rank)
    for rank, hit in enumerate(sparse, 1):
        merged.setdefault(hit.id, Result(hit)).bm25_rank = rank

    def score(r: Result) -> float:
        return sum(1 / (k + rank) for rank in (r.dense_rank, r.bm25_rank) if rank)

    ranked = sorted(merged.values(), key=lambda r: (-score(r), r.hit.id))
    for rank, result in enumerate(ranked, 1):
        result.fused_rank = rank
    return ranked
