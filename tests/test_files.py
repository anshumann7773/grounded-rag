import httpx
import pytest

from grounded import files

URL = "https://example.test/model.onnx"


@pytest.fixture
def server(monkeypatch):
    """Answers with the given replies in turn, and counts the requests."""
    monkeypatch.setattr(files, "WAITS", (0, 0))
    calls = []

    def start(*replies):
        def get(url, **options):
            calls.append(url)
            reply = replies[min(len(calls), len(replies)) - 1]
            if isinstance(reply, Exception):
                raise reply
            return httpx.Response(reply, content=b"data", request=httpx.Request("GET", url))

        monkeypatch.setattr(httpx, "get", get)
        return calls

    return start


def test_a_busy_server_is_asked_again(server):
    calls = server(429, httpx.ConnectError("no route"), 200)
    assert files.get(URL) == b"data"
    assert len(calls) == 3


def test_a_server_that_stays_busy_ends_in_a_clear_message(server):
    calls = server(429)
    with pytest.raises(files.DownloadError, match="example.test: it answered with error 429. Try again"):
        files.get(URL)
    assert len(calls) == 3


def test_a_missing_file_is_not_asked_for_again(server):
    calls = server(404)
    with pytest.raises(files.DownloadError) as error:
        files.get(URL)
    assert error.value.status == 404 and len(calls) == 1
