"""The search index in Qdrant: one collection with a dense and a BM25 vector per passage.

Passages are never overwritten. Each one carries the dates between which it was
in the documents, so the same index can answer as of today or as of last year.
"""

import uuid
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass

import numpy as np
from qdrant_client import QdrantClient
from qdrant_client import models as q

from grounded import bm25
from grounded.chunks import Chunk

OPEN = 99999999  # "until" of a passage that is still in the documents


@dataclass
class Hit:
    id: str
    score: float
    chunk: Chunk
    since: int
    until: int


@dataclass(frozen=True)
class Scope:
    """What a reader may see: their groups, and the day they ask about."""

    groups: tuple[str, ...] = ("everyone",)
    day: int | None = None

    def filter(self) -> q.Filter:
        must: list[q.Condition] = [q.FieldCondition(key="group", match=q.MatchAny(any=list(self.groups)))]
        if self.day is None:
            must.append(q.FieldCondition(key="until", range=q.Range(gte=OPEN)))
        else:
            must.append(q.FieldCondition(key="since", range=q.Range(lte=self.day)))
            must.append(q.FieldCondition(key="until", range=q.Range(gt=self.day)))
        return q.Filter(must=must)


class Store:
    def __init__(self, location: str, collection: str = "handbook"):
        """`location` is a server address, a folder, or ":memory:" for tests."""
        if location.startswith("http"):
            self.client = QdrantClient(url=location, timeout=60)
        elif location == ":memory:":
            self.client = QdrantClient(location)
        else:
            self.client = QdrantClient(path=location)
        self.collection = collection

    def create(self, dimensions: int) -> None:
        if self.client.collection_exists(self.collection):
            return
        self.client.create_collection(
            self.collection,
            vectors_config={"dense": q.VectorParams(size=dimensions, distance=q.Distance.COSINE)},
            sparse_vectors_config={"bm25": q.SparseVectorParams(modifier=q.Modifier.IDF)},
        )
        for name, kind in {"group": "keyword", "page": "keyword", "since": "integer", "until": "integer"}.items():
            self.client.create_payload_index(self.collection, name, q.PayloadSchemaType(kind))

    def add(self, chunks: list[Chunk], vectors: np.ndarray, groups: list[str], day: int, batch: int = 256) -> None:
        for start in range(0, len(chunks), batch):
            points = []
            for chunk, vector, group in list(zip(chunks, vectors, groups))[start : start + batch]:
                sparse = bm25.document_vector(chunk.indexed_text)
                points.append(
                    q.PointStruct(
                        id=str(uuid.UUID(chunk.id)),
                        vector={
                            "dense": vector.tolist(),
                            "bm25": q.SparseVector(indices=list(sparse), values=list(sparse.values())),
                        },
                        payload={
                            "page": chunk.page,
                            "title": chunk.title,
                            "path": list(chunk.path),
                            "url": chunk.url,
                            "text": chunk.text,
                            "controlled": chunk.controlled,
                            "group": group,
                            "since": day,
                            "until": OPEN,
                        },
                    )
                )
            self.client.upsert(self.collection, points, wait=True)

    def current_ids(self) -> set[str]:
        """Ids of the passages that are in the documents now."""
        condition = q.Filter(must=[q.FieldCondition(key="until", range=q.Range(gte=OPEN))])
        return {uuid.UUID(str(p.id)).hex for p in self._scroll(condition, with_payload=False)}

    def _scroll(self, condition: q.Filter | None, with_payload: bool | list[str]) -> Iterable[q.Record]:
        offset = None
        while True:
            points, offset = self.client.scroll(
                self.collection, condition, limit=5000, offset=offset, with_payload=with_payload, with_vectors=False
            )
            yield from points
            if offset is None:
                return

    def regroup(self, group: Callable[[str], str]) -> int:
        """Apply the access rules to every passage, also to older versions. Returns how many changed."""
        moved = defaultdict(list)
        for point in self._scroll(None, with_payload=["page", "group"]):
            if (wanted := group(point.payload["page"])) != point.payload["group"]:
                moved[wanted].append(point.id)
        for name, ids in moved.items():
            for start in range(0, len(ids), 1000):
                points = ids[start : start + 1000]
                self.client.set_payload(self.collection, {"group": name}, points=points, wait=True)
        return sum(map(len, moved.values()))

    def has_changes_after(self, day: int) -> bool:
        """Whether a version from a later day is already in the index."""
        later = q.Range(gt=day, lt=OPEN)
        condition = q.Filter(should=[q.FieldCondition(key=name, range=later) for name in ("since", "until")])
        return self.client.count(self.collection, condition, exact=True).count > 0

    def close(self, ids: Iterable[str], day: int) -> None:
        """Mark passages as gone from the documents since `day`."""
        self._set_until(list(ids), day)

    def reopen(self, ids: Iterable[str]) -> set[str]:
        """Bring back passages that were removed earlier. Returns the ids that were known."""
        ids = list(ids)
        known: set[str] = set()
        for start in range(0, len(ids), 1000):
            found = self.client.retrieve(
                self.collection, [str(uuid.UUID(i)) for i in ids[start : start + 1000]], with_payload=False
            )
            known.update(uuid.UUID(str(p.id)).hex for p in found)
        self._set_until(list(known), OPEN)
        return known

    def _set_until(self, ids: list[str], day: int) -> None:
        for start in range(0, len(ids), 1000):
            points = [str(uuid.UUID(i)) for i in ids[start : start + 1000]]
            self.client.set_payload(self.collection, {"until": day}, points=points, wait=True)

    def search(self, dense: np.ndarray, sparse: dict[int, float], limit: int, scope: Scope) -> tuple[list[Hit], ...]:
        """Ask both indexes in one round trip. Returns the dense hits and the BM25 hits."""
        condition = scope.filter()
        requests = [
            q.QueryRequest(query=dense.tolist(), using="dense", limit=limit, filter=condition, with_payload=True)
        ]
        if sparse:
            query = q.SparseVector(indices=list(sparse), values=list(sparse.values()))
            requests.append(q.QueryRequest(query=query, using="bm25", limit=limit, filter=condition, with_payload=True))
        results = [[_hit(p) for p in r.points] for r in self.client.query_batch_points(self.collection, requests)]
        return results[0], results[1] if sparse else []

    def count(self) -> int:
        """Passages that are in the documents now."""
        if not self.client.collection_exists(self.collection):
            return 0
        condition = q.Filter(must=[q.FieldCondition(key="until", range=q.Range(gte=OPEN))])
        return self.client.count(self.collection, condition, exact=True).count

    def days(self) -> list[int]:
        """The days on which the documents changed, oldest first."""
        if not self.client.collection_exists(self.collection):
            return []
        found = {
            h.value for name in ("since", "until") for h in self.client.facet(self.collection, name, limit=1000).hits
        }
        return sorted(found - {OPEN})


def _hit(point) -> Hit:
    p = point.payload
    chunk = Chunk(p["page"], p["title"], tuple(p["path"]), p["url"], p["text"], p["controlled"])
    return Hit(uuid.UUID(str(point.id)).hex, getattr(point, "score", 0.0), chunk, p["since"], p["until"])
