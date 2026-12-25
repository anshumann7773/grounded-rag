"""Ask the whole system: are its answers right, and does it stay quiet when the handbook does?

    python eval/answers.py [--split test] [--save NAME]

An answer is right when it contains the key fact, a pattern written with each
question. Answers are kept in data/answers-<model>.jsonl, so a run can be continued.
Each is counted three times: as the model wrote it, as the app shows it, and as it
would look if the judges could remove a sentence too.
"""

import argparse
import json
import re
import statistics
import time

from common import QUESTIONS, load, save, share

from grounded import answer
from grounded.service import DATA, Service
from grounded.store import Scope

# Which failed tests take a sentence out of the answer.
UNCHECKED, SHOWN, STRICT = set(), {"quote", "number"}, {"quote", "number", "support"}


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
            f"{i}/{len(questions)} {row['seconds']:.0f} s  {q['question']}\n    {' '.join(texts(row, SHOWN)) or '-'}",
            flush=True,
        )

    result = report([(q, done[q["question"]]) for q in questions])
    if args.save:
        others = [a for a in load("answers", []) if a["model"] != args.save]
        save("answers", [*others, {"model": args.save, **result}])


def ask(service: Service, question: str) -> dict:
    results = service.searcher.search(question, Scope(("everyone", "staff"))).results
    start = time.perf_counter()
    reply = answer.answer(question, results, service.llm, service.checker)
    return {
        "question": question,
        "sentences": [[s.text, s.check.problems] for s in reply.sentences + reply.removed],
        "seconds": time.perf_counter() - start,
    }


def texts(row: dict, removing: set[str]) -> list[str]:
    return [text for text, problems in row["sentences"] if not removing & set(problems)]


def report(rows: list[tuple[dict, dict]]) -> dict:
    known = [(q, r) for q, r in rows if "key" in q]
    unknown = [r for q, r in rows if "key" not in q]

    def right(q: dict, sentences: list[str]) -> bool:
        return bool(re.search(q["key"], " ".join(sentences), re.I))

    def count(removing: set[str]) -> dict:
        answers = [(q, texts(r, removing)) for q, r in known]
        return {
            "right": share([right(q, a) for q, a in answers]),
            "wrong": share([bool(a) and not right(q, a) for q, a in answers]),
            "silent": share([not a for _, a in answers]),
            "refused": share([not texts(r, removing) for r in unknown]),
        }

    marked: dict[bool, list[bool]] = {True: [], False: []}
    for q, r in known:
        shown = texts(r, SHOWN)
        if shown:
            marked[len(texts(r, STRICT)) < len(shown)].append(right(q, shown))
        if not right(q, shown):
            print(f"not right: {q['question']}\n    want: {q['answer']}\n    got: {r['sentences']}")
    for r in unknown:
        if texts(r, SHOWN):
            print(f"should be silent: {r['question']}\n    got: {r['sentences']}")
    result = {
        **count(SHOWN),
        "unchecked": count(UNCHECKED),
        "strict": count(STRICT),
        "rightWhenConfirmed": share(marked[False]),
        "rightWhenMarked": share(marked[True]),
        "seconds": round(statistics.median(r["seconds"] for _, r in rows), 1),
    }
    print(json.dumps(result, indent=1))
    return result


if __name__ == "__main__":
    main()
