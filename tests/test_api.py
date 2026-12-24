import json
from types import SimpleNamespace

import pytest
from conftest import ROOT, Says, chunk
from fastapi.testclient import TestClient

from grounded.api import create_app
from grounded.files import DownloadError
from grounded.ingest import Access
from grounded.llm import ModelError
from grounded.search import Searcher
from grounded.service import Service
from grounded.store import Store

RULE = "Submit an expense report within 30 days."


@pytest.fixture
def ask(store, embedder, checker, index):
    """A running app with two passages, one of them only for staff."""
    index(
        [chunk(RULE, "handbook/finance/expenses.md", "Expenses"), chunk("Expenses are fun.", heading="Other")], 20260101
    )
    access = Access(ROOT / "access.yaml")
    service = SimpleNamespace(store=store, searcher=Searcher(store, embedder, None), checker=checker, access=access)
    service.scope = lambda *args: Service.scope(service, *args)

    def send(llm, **body):
        service.llm = llm
        response = TestClient(create_app(service)).post("/api/ask", json={"question": "When are expenses due?", **body})
        response.raise_for_status()
        return [
            (block.split("\n")[0].removeprefix("event: "), json.loads(block.split("\n")[1].removeprefix("data: ")))
            for block in response.text.strip().split("\n\n")
        ]

    send.service = service
    return send


def number_of(events, text):
    return next(i for i, p in enumerate(events[0][1]["passages"], 1) if p["text"] == text)


def test_an_answer_streams_with_its_source(ask):
    number = number_of(ask(Says()), RULE)
    events = ask(Says((number, "within 30 days", "You have 30 days."), (number, "within 30 days", "You have 60 days.")))
    assert [name for name, _ in events] == ["found", "sentence", "sentence", "done"]
    good, bad = events[1][1], events[2][1]
    start, end = good["quote_span"]
    assert good["supported"] and RULE[start:end] == "within 30 days"
    assert not bad["supported"] and bad["problems"] == ["number"]


@pytest.mark.parametrize("reader", ["Contractor", "somebody else"])
def test_hidden_pages_never_leave_the_server(ask, reader):
    assert RULE in json.dumps(ask(Says(), reader="Team member"))
    assert "30 days" not in json.dumps(ask(Says(), reader=reader))


def test_a_day_before_the_first_version_finds_nothing(ask):
    events = ask(Says(), on="2020-01-01")
    assert events[0][1]["passages"] == [] and events[-1][0] == "done"


def test_a_failing_model_is_reported(ask):
    class Down:
        def stream(self, *_):
            raise ModelError("Can't reach the model")
            yield

    assert ask(Down())[-1] == ("failed", {"message": "Can't reach the model"})


def test_status(ask):
    ask.service.llm = Says()
    ask.service.store.days = lambda: [20260101]  # Only the server version of Qdrant can list values.
    status = TestClient(create_app(ask.service)).get("/api/status").json()
    assert status == {
        "model": "test-model", "passages": 2, "days": [20260101], "readers": ["Team member", "Contractor"],
    }  # fmt: skip


def test_status_before_the_first_sync(embedder):
    service = SimpleNamespace(llm=Says(), store=Store(":memory:"), access=Access(ROOT / "access.yaml"))
    status = TestClient(create_app(service)).get("/api/status").json()
    assert (status["passages"], status["days"]) == (0, [])


def test_a_model_that_cannot_be_downloaded_is_explained(ask):
    def refused(*args):
        raise DownloadError("https://example.test/x", "it answered with error 429", 429)

    ask(Says())
    ask.service.searcher.search = refused
    [(name, data)] = ask(Says())
    assert name == "failed" and "example.test: it answered with error 429" in data["message"]
    response = TestClient(create_app(ask.service)).post("/api/search", json={"question": "When are expenses due?"})
    assert response.status_code == 503 and "example.test" in response.json()["detail"]
