"""Check one sentence of an answer against the passage it cites.

Three independent tests, because a language model can fail in different ways:
1. The quote must really be in the passage, word for word.
2. Every number in the sentence must appear in the passage.
3. A small model, separate from the one that wrote the answer, must agree that
   the passage supports the sentence. It also marks the words it doubts.
"""

import math
import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher

import numpy as np

from grounded.models import ModelFile, OnnxModel

WORD = re.compile(r"\w+(?:[.,]\d+)*")
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
NUMBER_WORDS = {
    "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7", "eight": "8",
    "nine": "9", "ten": "10", "eleven": "11", "twelve": "12",
}  # fmt: skip
MONTHS = [
    "january", "february", "march", "april", "may", "june",
    "july", "august", "september", "october", "november", "december",
]  # fmt: skip


@dataclass
class Check:
    supported: bool
    problems: list[str] = field(default_factory=list)
    quote_span: tuple[int, int] | None = None
    support: float = 0.0
    doubted: list[tuple[int, int]] = field(default_factory=list)


def find_quote(quote: str, passage: str, close_enough: float = 0.9) -> tuple[int, int] | None:
    """Where the quote stands in the passage. Case, spacing and punctuation may differ, words may not.

    A quote of eight words or more may miss or change a word or two, such as a
    dropped footnote mark. The reader is always shown the passage's own words.
    """
    wanted = [m[0].lower() for m in WORD.finditer(quote)]
    words = list(WORD.finditer(passage))
    have = [m[0].lower() for m in words]
    size = len(wanted)
    if not size:
        return None
    for i in range(len(have) - size + 1):
        if have[i] == wanted[0] and have[i : i + size] == wanted:
            return words[i].start(), words[i + size - 1].end()
    if size < 8:
        return None
    blocks = [b for b in SequenceMatcher(None, have, wanted, autojunk=False).get_matching_blocks() if b.size]
    if not blocks:
        return None
    first, last = blocks[0], blocks[-1]
    length = last.a + last.size - first.a
    if 2 * sum(b.size for b in blocks) / (length + size) < close_enough:
        return None
    return words[first.a].start(), words[last.a + last.size - 1].end()


def numbers(text: str) -> set[str]:
    """Numbers in one spelling: 5,000 and 5000, two and 2, and 03 and 3 are the same."""
    found = set()
    for match in NUMBER.finditer(text):
        plain = re.sub(r",(?=\d{3}\b)", "", match[0]).rstrip(".,")
        found.add(plain.lstrip("0") or "0")
        found.update(p.lstrip("0") or "0" for p in re.split(r"[.,]", plain))
    words = set(re.findall(r"[a-z]+", text.lower()))
    found.update(digit for word, digit in NUMBER_WORDS.items() if word in words)
    found.update(str(i) for i, month in enumerate(MONTHS, 1) if month in words)
    return found


def stated_numbers(text: str) -> set[str]:
    return {re.sub(r",(?=\d{3}\b)", "", m[0]).rstrip(".,").lstrip("0") or "0" for m in NUMBER.finditer(text)}


class SupportModel(OnnxModel):
    """Finds words in a sentence that its source does not back up."""

    def __init__(self, source: ModelFile, **options):
        super().__init__(source, 1024, **options)

    def judge(self, passage: str, sentence: str) -> tuple[float, list[tuple[int, int]]]:
        """Returns the probability that the sentence is supported, and the character ranges in doubt."""
        logits, (encoding,) = self.run([(passage, sentence)])
        doubt = logits[0, :, 1] - logits[0, :, 0]
        tokens = [
            i
            for i, (part, (start, end)) in enumerate(zip(encoding.sequence_ids, encoding.offsets))
            if part == 1 and end > start
        ]
        if not tokens:
            return 0.0, []
        strongest = np.sort(doubt[tokens])[-6:]
        overall = (np.log(np.exp(2 * strongest).sum()) - math.log(len(strongest))) / 2
        spans: list[tuple[int, int]] = []
        for i in tokens:
            if doubt[i] <= 0:
                continue
            start, end = encoding.offsets[i]
            while start < end and sentence[start] == " ":
                start += 1
            if spans and start - spans[-1][1] <= 1:
                spans[-1] = (spans[-1][0], end)
            else:
                spans.append((start, end))
        return float(1 / (1 + np.exp(overall))), spans


class ClaimModel(OnnxModel):
    """Reads a source and a claim, and says whether the source supports the claim as a whole."""

    def __init__(self, source: ModelFile, **options):
        super().__init__(source, 1024, **options)

    def judge(self, passage: str, sentence: str) -> float:
        logits, _ = self.run([(passage, sentence)])
        return float(1 / (1 + np.exp(logits[0, 0] - logits[0, 1])))


SPANS = ModelFile("Tamarillo/groundedness-guard-small", "e60a848bff39", "onnx/model_quantized.onnx")
CLAIMS = ModelFile("Horizon-Labs/hallucination-guard-small", "de598b4cc414", "onnx/model_quantized.onnx")


class Checker:
    def __init__(self, threshold: float = 0.5, **options):
        self.threshold = threshold
        self.span_model = SupportModel(SPANS, **options)
        self.claim_model = ClaimModel(CLAIMS, **options)

    def check(self, sentence: str, quote: str, passage: str, heading: str = "", question: str = "") -> Check:
        problems = []
        span = find_quote(quote, passage)
        if span is None:
            problems.append("quote")
        if stated_numbers(sentence) - numbers(f"{heading}\n{passage}\n{question}"):
            problems.append("number")
        support, doubted = self.support(sentence, passage, heading)
        if support < self.threshold:
            problems.append("support")
        return Check(not problems, problems, span, support, doubted if problems else [])

    def support(self, sentence: str, passage: str, heading: str = "") -> tuple[float, list[tuple[int, int]]]:
        source = f"{heading}\n\n{passage}" if heading else passage
        by_words, doubted = self.span_model.judge(source, sentence)
        return (by_words + self.claim_model.judge(source, sentence)) / 2, doubted
