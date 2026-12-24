import pytest
from conftest import ROOT, chunk

from grounded.ingest import Access, VectorCache, sync
from grounded.search import Searcher
from grounded.store import Scope

PAY = "handbook/people/pay.md"
EVERYONE = Scope(("everyone",))


@pytest.fixture
def rules(store, embedder, tmp_path):
    """Sync with access rules that can change between two runs."""
    access = Access(ROOT / "access.yaml")
    cache = VectorCache(tmp_path / "vectors.npz")

    def run(chunks, day, rules):
        access.rules, access.default = rules, "everyone"
        return sync(store, chunks, embedder, cache, access, day)

    return run


def test_new_access_rules_reach_passages_that_are_already_indexed(store, embedder, rules):
    old, new = chunk("the salary was 10", PAY), chunk("the salary is 20", PAY)
    searcher = Searcher(store, embedder, None)

    def seen(day=None):
        return {r.hit.chunk.text for r in searcher.search("salary", Scope(EVERYONE.groups, day)).results}

    rules([old], 20260101, {})
    rules([new], 20260201, {})
    assert seen() == {new.text} and seen(20260115) == {old.text}
    rules([new], 20260301, {"handbook/people/": "staff"})
    assert seen() == seen(20260115) == set()
    rules([new], 20260401, {})
    assert seen() == {new.text}


def test_versions_have_to_be_indexed_in_order(store, index):
    index([chunk("one"), chunk("two")], 20260101)
    index([chunk("one")], 20260301)
    with pytest.raises(ValueError, match="older"):
        index([chunk("one"), chunk("two")], 20260201)
    assert index([chunk("one")], 20260301).added == 0  # The same day again is fine.
