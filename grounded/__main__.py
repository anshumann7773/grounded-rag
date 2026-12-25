"""Command line: python -m grounded sync | search | ask | serve"""

import argparse
import sys
from datetime import date

from grounded import answer
from grounded.files import DownloadError
from grounded.ingest import VectorCache, day_number, download, read_chunks, sync
from grounded.llm import ModelError
from grounded.service import DATA, Service


def main() -> None:
    parser = argparse.ArgumentParser(prog="grounded", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("sync", help="download the handbook and update the index")
    command.add_argument(
        "days", nargs="*", type=date.fromisoformat, help="versions to index, oldest first (default: today)"
    )
    for name, text in (("search", "show the passages found"), ("ask", "answer a question")):
        command = commands.add_parser(name, help=text)
        command.add_argument("question")
        command.add_argument("--reader", help="who is asking, from access.yaml")
        command.add_argument("--on", type=date.fromisoformat, help="answer as of this day, such as 2026-01-31")
    command = commands.add_parser("serve", help="start the web app")
    command.add_argument("--host", default="127.0.0.1")
    command.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    service = Service()
    try:
        {"sync": run_sync, "search": run_search, "ask": run_ask, "serve": run_serve}[args.command](service, args)
    except (ModelError, DownloadError) as error:
        sys.exit(str(error))


def run_sync(service: Service, args) -> None:
    cache = VectorCache.open(DATA, service.names[0])
    for day in sorted(args.days) or [date.today()]:
        folder = DATA / "handbook" / day.isoformat()
        commit = download(day, folder)
        print(f"{day}: handbook at {commit[:10]}", flush=True)
        try:
            changes = sync(service.store, read_chunks(folder), service.embedder, cache, service.access, day_number(day))
        except ValueError as error:
            sys.exit(f"{day}: {error}")
        print(
            f"  {changes.total:,} passages: {changes.added:,} new, {changes.returned:,} back, {changes.removed:,} gone"
        )
        if changes.regrouped:
            print(f"  {changes.regrouped:,} moved to another group of readers")
    service.fetch_models()


def _search(service: Service, args):
    return service.searcher.search(args.question, service.scope(args.reader, day_number(args.on) if args.on else None))


def run_search(service: Service, args) -> None:
    found = _search(service, args)
    for i, r in enumerate(found.results, 1):
        print(f"\n[{i}] {r.hit.chunk.heading}\n    {r.hit.chunk.url}")
        print(f"    meaning #{r.dense_rank or '-'}  keywords #{r.bm25_rank or '-'}  merged #{r.fused_rank}")
        print("    " + " ".join(r.hit.chunk.text.split())[:220])
    print("\n" + "  ".join(f"{step} {ms} ms" for step, ms in found.milliseconds.items()))


def run_ask(service: Service, args) -> None:
    results = _search(service, args).results
    result = answer.answer(args.question, results, service.llm, service.checker)
    if not result.found:
        print("The handbook doesn't answer this.")
    for sentence in result.sentences:
        chunk = results[sentence.passage].hit.chunk
        start, end = sentence.check.quote_span
        note = "" if sentence.check.supported else "  (not confirmed, read the source)"
        print(f'{sentence.text}{note}\n    "{" ".join(chunk.text[start:end].split())}"\n    {chunk.url}\n')
    for sentence in result.removed:
        print(f"Removed ({', '.join(sentence.check.problems)}): {sentence.text}")


def run_serve(service: Service, args) -> None:
    import uvicorn

    from grounded.api import create_app

    uvicorn.run(create_app(service), host=args.host, port=args.port)


if __name__ == "__main__":
    main()
