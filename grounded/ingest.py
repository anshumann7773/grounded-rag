"""Keep the search index in step with the documents."""

import io
import tarfile
import time
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import httpx
import numpy as np
import yaml

from grounded.chunks import Chunk, chunk_page
from grounded.models import Embedder
from grounded.pages import read_page
from grounded.store import Store

PROJECT = "https://gitlab.com/api/v4/projects/gitlab-com%2Fcontent-sites%2Fhandbook/repository"
FOLDERS = ("content", "assets/includes")
VECTORS = "https://github.com/anshumann7773/grounded-rag/releases/download/vectors-1"
SKIP = ("/readmes/",)  # Personal pages, where people describe themselves


def download(day: date, target: Path) -> str:
    """Fetch the handbook as it was at the end of `day`. Returns the commit it came from."""
    marker = target / "commit.txt"
    if marker.exists():
        return marker.read_text().strip()
    with httpx.Client(timeout=180, follow_redirects=True) as client:
        query = {"until": f"{day.isoformat()}T23:59:59Z", "per_page": 1}
        response = client.get(f"{PROJECT}/commits", params=query).raise_for_status()
        commit = response.json()[0]["id"]
        for folder in FOLDERS:
            query = {"sha": commit, "path": folder}
            archive = client.get(f"{PROJECT}/archive.tar.gz", params=query).raise_for_status().content
            _unpack(archive, target)
    marker.write_text(commit + "\n")
    return commit


def _unpack(archive: bytes, target: Path) -> None:
    """Write only the Markdown files, without the folder name GitLab puts in front."""
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        for member in tar:
            parts = Path(member.name).parts[1:]
            if member.isfile() and member.name.endswith(".md") and ".." not in parts:
                file = target.joinpath(*parts)
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(tar.extractfile(member).read())


def read_chunks(docs: Path) -> list[Chunk]:
    root = docs / "content"
    chunks: list[Chunk] = []
    for file in sorted(root.rglob("*.md")):
        path = file.relative_to(root).as_posix()
        if not any(part in f"/{path}" for part in SKIP):
            chunks += chunk_page(read_page(path, file.read_text("utf-8"), docs / "assets"))
    return chunks


class Access:
    def __init__(self, file: Path):
        config = yaml.safe_load(file.read_text())
        self.rules, self.default = config["rules"], config["default"]
        self.readers: dict[str, list[str]] = config["readers"]

    def group(self, page: str) -> str:
        return next((group for folder, group in self.rules.items() if page.startswith(folder)), self.default)


class VectorCache:
    """Embeddings on disk, found by passage id, so that nothing is computed twice."""

    def __init__(self, file: Path):
        self.file = file
        self.vectors: dict[str, np.ndarray] = {}
        if file.exists():
            with np.load(file) as data:
                self.vectors = dict(zip(data["ids"].tolist(), data["vectors"]))

    @classmethod
    def open(cls, folder: Path, embedder: str) -> "VectorCache":
        """Start from the published vectors if there are any, which saves about 20 minutes of computing."""
        file = folder / f"vectors-{embedder}.npz"
        if not file.exists():
            with httpx.Client(timeout=180, follow_redirects=True) as client:
                response = client.get(f"{VECTORS}/{file.name}")
            if response.status_code == 200:
                folder.mkdir(parents=True, exist_ok=True)
                file.write_bytes(response.content)
        return cls(file)

    def embed(self, chunks: list[Chunk], embedder: Embedder, step: int = 1024) -> np.ndarray:
        missing = [c for c in chunks if c.id not in self.vectors]
        start = time.time()
        for i in range(0, len(missing), step):
            part = missing[i : i + step]
            vectors = embedder.documents([c.indexed_text for c in part])
            # Unit vectors fit in one byte per number with no measurable loss in search quality.
            self.vectors.update(zip((c.id for c in part), np.round(vectors * 127 / _peak(vectors)).astype(np.int8)))
            self.save()
            done = i + len(part)
            left = (time.time() - start) / done * (len(missing) - done)
            print(f"  embedded {done:,} of {len(missing):,}, about {left / 60:.0f} min left", flush=True)
        rows = np.array([self.vectors[c.id] for c in chunks], dtype=np.float32)
        return rows / np.linalg.norm(rows, axis=1, keepdims=True)

    def save(self) -> None:
        self.file.parent.mkdir(parents=True, exist_ok=True)
        part = self.file.with_suffix(".part.npz")
        np.savez(part, ids=np.array(list(self.vectors)), vectors=np.array(list(self.vectors.values())))
        part.replace(self.file)


def _peak(vectors: np.ndarray) -> np.ndarray:
    return np.abs(vectors).max(axis=1, keepdims=True)


@dataclass
class Changes:
    total: int
    added: int
    returned: int
    removed: int
    regrouped: int = 0  # passages that other readers may see now, because the access rules changed


def sync(
    store: Store, chunks: list[Chunk], embedder: Embedder, cache: VectorCache, access: Access, day: int
) -> Changes:
    """Add what is new, close what is gone, and leave everything else alone."""
    wanted = {c.id: c for c in chunks}
    probe = embedder.query("dimensions")
    store.create(len(probe))
    if store.has_changes_after(day):
        raise ValueError(f"the index already has a newer version, so an older one ({day}) can't be added any more")
    regrouped = store.regroup(access.group)
    current = store.current_ids()
    returned = store.reopen(wanted.keys() - current)
    fresh = [c for id, c in wanted.items() if id not in current and id not in returned]
    store.add(fresh, cache.embed(fresh, embedder), [access.group(c.page) for c in fresh], day) if fresh else None
    gone = current - wanted.keys()
    store.close(gone, day)
    return Changes(len(wanted), len(fresh), len(returned), len(gone), regrouped)


def day_number(day: date) -> int:
    return day.year * 10000 + day.month * 100 + day.day
