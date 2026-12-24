from conftest import chunk

from grounded import bm25
from grounded.search import Searcher, fuse
from grounded.store import Hit, Scope

ALL = Scope(("everyone", "staff"))


def test_terms_keep_codes_whole_and_in_parts():
    found = bm25.terms("GitLab's CI/CD needs $5,000 for severity::2, says the manager")
    assert {"ci/cd", "ci", "cd", "5000", "severity::2", "2"} <= set(found)
    assert "the" not in found and "gitlab" in found


def test_keyword_search_prefers_the_rare_word(store, embedder, index):
    index(
        [chunk(f"the team meets on day {i} about the report") for i in range(20)] + [chunk("Zuora holds the report")],
        20260101,
    )
    _, sparse = store.search(embedder.query("x"), bm25.query_vector("Zuora report"), 5, ALL)
    assert "Zuora" in sparse[0].chunk.text


def test_fusion_rewards_agreement():
    a, b, c = (Hit(name, 0, chunk(name), 0, 0) for name in "abc")
    ranked = fuse([a, b], [c, b])
    assert [r.hit.id for r in ranked] == ["b", "a", "c"]
    assert (ranked[0].dense_rank, ranked[0].bm25_rank) == (2, 2)


def test_a_question_without_known_words_still_works(store, embedder, index):
    index([chunk("hello world")], 20260101)
    assert Searcher(store, embedder, None).search("the of and", ALL).results


def test_readers_never_get_pages_above_their_access(store, embedder, index):
    index(
        [chunk("salary bands", "handbook/finance/pay.md"), chunk("salary talk tips", "handbook/hiring/a.md")], 20260101
    )
    searcher = Searcher(store, embedder, None)
    assert len(searcher.search("salary bands", ALL).results) == 2
    seen = searcher.search("salary bands", Scope(("everyone",))).results
    assert [r.hit.chunk.page for r in seen] == ["handbook/hiring/a.md"]
    assert searcher.search("salary bands", Scope(())).results == []


def test_the_index_remembers_older_versions(store, embedder, index):
    old, new, same = chunk("notice is 2 weeks"), chunk("notice is 4 weeks"), chunk("ask your manager")
    assert (index([old, same], 20250101).added, index([new, same], 20260101).added) == (2, 1)
    searcher = Searcher(store, embedder, None)

    def texts(day):
        return {r.hit.chunk.text for r in searcher.search("notice weeks manager", Scope(ALL.groups, day)).results}

    assert texts(None) == texts(20260101) == {new.text, same.text}
    assert texts(20250101) == texts(20251231) == {old.text, same.text}
    assert texts(20241231) == set()
    changes = index([old, same], 20260601)
    assert (changes.added, changes.returned, changes.removed) == (0, 1, 1)
    assert texts(None) == {old.text, same.text}


def test_nothing_is_embedded_twice(store, embedder, index, monkeypatch):
    index([chunk("one"), chunk("two")], 20260101)
    asked = []
    original = embedder.documents
    monkeypatch.setattr(embedder, "documents", lambda texts, **k: asked.extend(texts) or original(texts))
    index([chunk("one"), chunk("three")], 20260201)
    assert [t for t in asked if t != "dimensions"] == ["Page\n\nthree"]
