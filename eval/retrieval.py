"""How often does each step of the search find the passage that holds the answer?

    python eval/retrieval.py [--reranker minilm] [--split test] [--save]

A passage counts as right when it contains the evidence quote, wherever it stands.
"""

import argparse

import numpy as np
from common import QUESTIONS, plain, save, share

from grounded import bm25
from grounded.search import fuse
from grounded.service import RERANKER, Service
from grounded.store import Scope

DEPTH, POOL = 40, 24
TOP = (1, 3, 6)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--reranker", default=RERANKER)
    parser.add_argument("--split", default="test", choices=["dev", "test"])
    parser.add_argument("--save", action="store_true")
    args = parser.parse_args()

    service = Service(reranker=args.reranker)
    scope = Scope(("everyone", "staff"))
    questions = [q for q in QUESTIONS["answerable"] if q["split"] == args.split]
    places: dict[str, list[int | None]] = {"meaning": [], "keywords": [], "merged": [], "reranked": []}
    for q in questions:
        text = q["question"]
        dense, sparse = service.store.search(service.embedder.query(text), bm25.query_vector(text), DEPTH, scope)
        merged = [r.hit for r in fuse(dense, sparse)]
        pool = merged[:POOL]
        scores = service.searcher.reranker.scores(text, [h.chunk.indexed_text for h in pool])
        lists = {
            "meaning": dense,
            "keywords": sparse,
            "merged": merged,
            "reranked": [pool[i] for i in np.argsort(-scores, kind="stable")],
        }
        for name, hits in lists.items():
            places[name].append(place(hits, q["quote"]))

    results = {name: summary(found) for name, found in places.items()}
    print(f"{len(questions)} {args.split} questions, {args.reranker}")
    for name, r in results.items():
        print(f"  {name:9}", *(f"top {k}: {r[f'top{k}']['value']:.3f}" for k in TOP), f"MRR {r['mrr']['value']:.3f}")
    print("  missed:", *(q["question"] for q, p in zip(questions, places["reranked"]) if not p or p > 6), sep="\n    ")
    if args.save:
        save("retrieval", {"passages": service.store.count(), "steps": results})


def place(hits: list, quote: str) -> int | None:
    wanted = plain(quote)
    return next((i for i, h in enumerate(hits, 1) if wanted in plain(h.chunk.indexed_text)), None)


def summary(found: list[int | None]) -> dict:
    out = {f"top{k}": share([p is not None and p <= k for p in found]) for k in TOP}
    out["mrr"] = share([1 / p if p and p <= 10 else 0 for p in found])
    return out


if __name__ == "__main__":
    main()
