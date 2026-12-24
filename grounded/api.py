"""The web server: the question goes in, checked sentences stream out one by one."""

import json
import logging
import time
from collections.abc import Iterator
from datetime import date
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from grounded import answer
from grounded.files import DownloadError
from grounded.ingest import day_number
from grounded.llm import ModelError
from grounded.search import Result
from grounded.service import Service

WEB = Path(__file__).resolve().parent.parent / "web"
log = logging.getLogger("grounded")


class Question(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    reader: str | None = None
    on: date | None = None


def create_app(service: Service | None = None) -> FastAPI:
    service = service or Service()
    app = FastAPI(title="Grounded", description="Answers from the handbook, with checked citations")

    @app.get("/api/status")
    def status() -> dict:
        return {
            "model": service.llm.model,
            "passages": service.store.count(),
            "days": service.store.days(),
            "readers": list(service.access.readers),
        }

    @app.post("/api/search")
    def search(body: Question) -> dict:
        try:
            return found(service, body)[1]
        except DownloadError as error:
            raise HTTPException(503, str(error)) from error

    @app.post("/api/ask")
    def ask(body: Question) -> StreamingResponse:
        headers = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
        return StreamingResponse(events(service, body), media_type="text/event-stream", headers=headers)

    app.mount("/", StaticFiles(directory=WEB, html=True))
    return app


def found(service: Service, body: Question) -> tuple[list[Result], dict]:
    scope = service.scope(body.reader, day_number(body.on) if body.on else None)
    outcome = service.searcher.search(body.question, scope)
    return outcome.results, {
        "passages": [passage(r) for r in outcome.results],
        "considered": [ranks(r) for r in outcome.considered],
        "milliseconds": outcome.milliseconds,
    }


def ranks(result: Result) -> dict:
    return {
        "id": result.hit.id,
        "heading": result.hit.chunk.heading,
        "meaning": result.dense_rank,
        "keywords": result.bm25_rank,
        "merged": result.fused_rank,
    }


def passage(result: Result) -> dict:
    chunk = result.hit.chunk
    return {"id": result.hit.id, "path": chunk.path, "url": chunk.url, "text": chunk.text, "since": result.hit.since}


def events(service: Service, body: Question) -> Iterator[str]:
    """`found`, then one `sentence` each, then `done`. `failed` replaces whatever could not be finished."""
    start = time.perf_counter()
    try:
        results, shown = found(service, body)
        yield event("found", shown)
        for sentence in answer.write(body.question, results, service.llm, service.checker):
            yield event("sentence", answer.as_dict(sentence))
        yield event("done", {"milliseconds": round((time.perf_counter() - start) * 1000)})
    except (ModelError, DownloadError) as error:
        yield event("failed", {"message": str(error)})
    except Exception:
        log.exception("Could not answer")
        yield event("failed", {"message": "Something went wrong on the server. Its log has the details."})


def event(name: str, data: dict) -> str:
    return f"event: {name}\ndata: {json.dumps(data)}\n\n"
