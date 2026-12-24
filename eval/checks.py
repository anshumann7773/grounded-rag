"""Does the checker tell a true sentence from a slightly false one?

    python eval/checks.py [--save]

Every question has a true answer and one with a single detail changed: another
number, name, or condition. Both are checked against the same passage.
"""

import argparse
from pathlib import Path

from common import QUESTIONS, plain, save, share

from grounded.checks import Checker
from grounded.ingest import read_chunks


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("docs", type=Path, help="a downloaded handbook, such as data/handbook/2026-12-23")
    parser.add_argument("--save", action="store_true")
    args = parser.parse_args()

    checker, kept, caught = Checker(), [], []
    questions = QUESTIONS["answerable"]
    pages = {q["page"] for q in questions}
    chunks = [c for c in read_chunks(args.docs) if c.page in pages]
    by: dict[str, list[bool]] = {"quote": [], "number": [], "support": []}
    for q in questions:
        chunk = next(c for c in chunks if c.page == q["page"] and plain(q["quote"]) in plain(c.indexed_text))
        true, false = (
            checker.check(q[a], q["quote"], chunk.text, chunk.heading, q["question"])
            for a in ("answer", "wrong_answer")
        )
        kept.append(true.supported)
        caught.append(not false.supported)
        for name, hits in by.items():
            hits.append(name in false.problems)
        if not true.supported:
            print("lost:  ", true.problems, q["answer"])
        if false.supported:
            print("missed:", round(false.support, 2), q["wrong_answer"])
    result = {"kept": share(kept), "caught": share(caught), "caughtBy": {k: sum(v) for k, v in by.items()}}
    print(result)
    if args.save:
        save("checks", result)


if __name__ == "__main__":
    main()
