"""The test questions themselves: is each pattern for a right answer usable?"""

import json
import re
from pathlib import Path

QUESTIONS = json.loads((Path(__file__).parent.parent / "eval" / "questions.json").read_text())


def test_the_written_answer_counts_as_right():
    assert [q["question"] for q in QUESTIONS["answerable"] if not re.search(q["key"], q["answer"], re.I)] == []


def test_repeating_the_question_does_not_count_as_right():
    assert [q["question"] for q in QUESTIONS["answerable"] if re.search(q["key"], q["question"], re.I)] == []


def test_no_question_is_asked_twice():
    asked = [q["question"] for kind in QUESTIONS.values() for q in kind]
    assert len(asked) == len(set(asked))
