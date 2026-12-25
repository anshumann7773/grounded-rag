"""Record real answers from the running app for the public demo, which has no server.

python -m tools.record_demo MODEL_NAME OUTPUT_FOLDER [--url http://localhost:8000]
"""

import argparse
import json
import re
from datetime import date
from pathlib import Path

import httpx

QUESTIONS = json.loads((Path(__file__).parent / "demo_questions.json").read_text())


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("model", help="the model's name as readers should see it")
    parser.add_argument("out", type=Path)
    parser.add_argument("--url", default="http://localhost:8000")
    args = parser.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    with httpx.Client(base_url=args.url, timeout=900) as client:
        status = client.get("/api/status").raise_for_status().json()
        answers = []
        for number, entry in enumerate(QUESTIONS, 1):
            body = {"question": entry["question"], "reader": entry.get("reader", status["readers"][0])}
            body["on"] = entry.get("on")
            text = client.post("/api/ask", json=body).raise_for_status().text
            events = [(name, json.loads(data)) for name, data in re.findall(r"^event: (\w+)\ndata: (.*)$", text, re.M)]
            if events[-1][0] != "done":
                raise SystemExit(f"{entry['question']}: {events[-1]}")
            (args.out / f"{number}.json").write_text(json.dumps(events, ensure_ascii=False))
            answers.append({**body, "label": entry.get("label"), "file": f"{number}.json"})
            print(f"{entry.get('label') or entry['question']}")
            for name, data in events:
                if name == "sentence":
                    print("   ", "fine:   " if data["supported"] else f"{data['problems']}:", data["text"])
    status |= {"model": args.model, "recordedOn": date.today().isoformat()}
    index = {"status": status, "answers": answers}
    (args.out / "index.json").write_text(json.dumps(index, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
