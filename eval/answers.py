"""Ask the whole system: are its answers right, and does it stay quiet when the handbook does?

    python eval/answers.py [--split test] [--save NAME]

An answer is right when it contains the key fact, a pattern written with each
question. Answers are kept in data/answers-<model>.jsonl, so a run can be continued.
"""

import argparse
import json
import re
import statistics
import time

from common import QUESTIONS, save, share

from grounded import answer
from grounded.service import DATA, Service
from grounded.store import Scope


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", default="test", choices=["dev", "test"])
    parser.add_argument("--save", metavar="NAME", help="save the results under this model name")
    args = parser.parse_args()

    service = Service()
    file = DATA / f"answers-{service.llm.model.replace('/', '-')}.jsonl"
    done = {r["question"]: r for r in map(json.loads, file.read_text().splitlines())} if file.exists() else {}
    questions = [q for kind in ("answerable", "unanswerable") for q in QUESTIONS[kind] if q["split"] == args.split]
    for i, q in enumerate(questions, 1):
        if q["question"] in done:
            continue
        done[q["question"]] = row = ask(service, q["question"])
        with file.open("a") as out:
            out.write(json.dumps(row) + "\n")
        print(
            f"{i}/{len(questions)} {row['seconds']:.0f} s  {q['question']}\n    {' '.join(row['kept']) or '-'}",
            flush=True,
        )

    result = report([(q, done[q["question"]]) for q in questions])
    if args.save:
        save("answers", {"model": args.save, **result})


def ask(service: Service, question: str) -> dict:
    results = service.searcher.search(question, Scope(("everyone", "staff"))).results
    start = time.perf_counter()
    reply = answer.answer(question, results, service.llm, service.checker)
    return {
        "question": question,
        "kept": [s.text for s in reply.sentences],
        "removed": [[s.text, s.check.problems] for s in reply.removed],
        "seconds": time.perf_counter() - start,
    }


def report(rows: list[tuple[dict, dict]]) -> dict:
    known = [(q, r) for q, r in rows if "key" in q]
    unknown = [r for q, r in rows if "key" not in q]

    def right(q: dict, sentences: list[str]) -> bool:
        return bool(re.search(q["key"], " ".join(sentences), re.I))

    everything = [r["kept"] + [text for text, _ in r["removed"]] for _, r in known]
    result = {
        "right": share([right(q, r["kept"]) for q, r in known]),
        "rightUnchecked": share([right(q, all) for (q, _), all in zip(known, everything)]),
        "wrong": share([bool(r["kept"]) and not right(q, r["kept"]) for q, r in known]),
        "wrongUnchecked": share([bool(all) and not right(q, all) for (q, _), all in zip(known, everything)]),
        "silent": share([not r["kept"] for _, r in known]),
        "silentUnchecked": share([not all for all in everything]),
        "refused": share([not r["kept"] for r in unknown]),
        "refusedUnchecked": share([not r["kept"] and not r["removed"] for r in unknown]),
        "seconds": round(statistics.median(r["seconds"] for _, r in rows), 1),
    }
    for q, r in known:
        if not right(q, r["kept"]):
            print(
                f"not right: {q['question']}\n    want: {q['answer']}\n    kept: {r['kept']}\n    out: {r['removed']}"
            )
    for r in unknown:
        if r["kept"]:
            print(f"should be silent: {r['question']}\n    kept: {r['kept']}")
    print(json.dumps(result, indent=1))
    return result


if __name__ == "__main__":
    main()
