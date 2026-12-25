import json

import httpx
import pytest
from conftest import Says, chunk

from grounded.answer import answer, repeats, stream_items
from grounded.checks import find_quote, numbers
from grounded.llm import ModelError, OpenAICompatible
from grounded.search import Result
from grounded.store import Hit

PASSAGE = "Contact the Absence Management team through **Compass** within 24 hours of the injury.\n\nThey will help."


def results(*texts):
    return [Result(Hit(str(i), 0, chunk(t), 0, 0)) for i, t in enumerate(texts)]


def test_quotes_are_found_despite_spacing_and_marks():
    start, end = find_quote("through compass within 24 Hours", PASSAGE)
    assert PASSAGE[start:end] == "through **Compass** within 24 hours"


@pytest.mark.parametrize(
    "quote", ["", "within 48 hours of the injury", "Compass team", "24 hours of the injury and more"]
)
def test_made_up_quotes_are_not_found(quote):
    assert find_quote(quote, PASSAGE) is None


@pytest.mark.parametrize("changed", ["may carry over", "may not carry over more than 15", "may never carry over"])
def test_a_long_quote_may_not_change_a_single_word(changed):
    rule = "Team members who leave in the middle of the year {} days of unused leave to the next one."
    passage = rule.format("may not carry over")
    assert find_quote(passage, passage)
    assert find_quote(rule.format(changed), passage) is None


def test_a_number_may_come_from_the_question_or_the_heading(checker):
    assert checker.check("Your 45 days are fine.", "They will help", PASSAGE, question="Are 45 days fine?").supported
    assert checker.check("In 2026 they help.", "They will help", PASSAGE, heading="Leave in 2026").supported
    assert checker.check("Your 45 days are fine.", "They will help", PASSAGE).problems == ["number"]


def test_numbers_have_many_spellings():
    assert {"5000", "2", "3", "31"} <= numbers("$5,000 within two weeks of March 31")


def test_a_good_sentence_passes(checker):
    out = answer("When?", results(PASSAGE), Says((1, "within 24 hours of the injury", "You have 24 hours.")), checker)
    assert out.found and not out.removed
    assert out.sentences[0].passage == 0


@pytest.mark.parametrize(
    ("quote", "sentence", "problem"),
    [
        ("within 48 hours of the injury", "You have to report it quickly.", "quote"),
        ("within 24 hours of the injury", "You have 48 hours.", "number"),
    ],
)
def test_bad_sentences_are_removed(checker, quote, sentence, problem):
    out = answer("When?", results(PASSAGE), Says((1, quote, sentence)), checker)
    assert not out.found and out.removed[0].check.problems == [problem]


@pytest.mark.parametrize(
    ("text", "again"),
    [
        ("Patched vulnerabilities are made public after 90 days.", True),
        ("Vulnerabilities are made public after 30 days.", False),
        ("Vulnerabilities are not made public before 90 days.", False),
        ("The security team writes to the reporter first.", False),
    ],
)
def test_the_same_thing_is_not_said_twice(text, again):
    assert repeats(text, "Security vulnerabilities are made public 90 days after a patch.") is again


def test_the_judges_mark_a_sentence_but_do_not_remove_it(checker):
    checker.support = lambda sentence, passage, heading="": (0.1, [(0, 3)])
    out = answer("When?", results(PASSAGE), Says((1, "within 24 hours", "You have 24 hours.")), checker)
    assert not out.removed and not out.sentences[0].check.supported
    assert out.sentences[0].check.problems == ["support"] and out.sentences[0].check.doubted == [(0, 3)]


def test_a_wrong_citation_is_corrected(checker):
    found = results("Something else.", PASSAGE)
    for cited in (1, 7, -3):
        out = answer("When?", found, Says((cited, "within 24 hours of the injury", "You have 24 hours.")), checker)
        assert out.sentences[0].passage == 1


def test_no_passages_and_no_sentences_mean_no_answer(checker):
    assert not answer("When?", [], None, checker).found
    assert not answer("When?", results(PASSAGE), Says(answered=False), checker).found


def test_sentences_arrive_before_the_answer_is_complete():
    text = json.dumps({"answered": True, "sentences": [{"a": "} ] {"}, {"a": 'x"y'}]})
    first_end = text.index("},") + 1
    parts = iter([text[:first_end], text[first_end:]])
    items = stream_items(parts)
    assert next(items) == {"a": "} ] {"}
    assert next(parts)  # the rest had not been read yet


@pytest.mark.parametrize("text", ["", "I can't help with that.", '{"answered": true, "sentences": [{"passage": 1, "qu'])
def test_an_unusable_answer_is_not_the_same_as_no_answer(checker, text):
    model = Says()
    model.text = text
    with pytest.raises(ModelError, match="no usable answer"):
        answer("When?", results(PASSAGE), model, checker)


@pytest.mark.parametrize("cited", [None, "the first", "1", [1]])
def test_a_strange_passage_number_is_no_problem(checker, cited):
    out = answer(
        "When?", results(PASSAGE), Says((cited, "within 24 hours of the injury", "You have 24 hours.")), checker
    )
    assert out.sentences[0].passage == 0


@pytest.mark.parametrize("line", ['data: {"error": {"message": "out of memory"}}', "data: {broken", "data: [1]"])
def test_an_error_in_the_middle_of_an_answer_is_reported(monkeypatch, line):
    good = 'data: {"choices": [{"delta": {"content": "Hello"}}]}'
    transport = httpx.MockTransport(lambda request: httpx.Response(200, text=f"{good}\n\n{line}\n\n"))
    monkeypatch.setattr(
        httpx, "stream", lambda *args, **options: httpx.Client(transport=transport).stream(*args, **options)
    )
    parts = OpenAICompatible("http://model/v1", "tiny").stream("", "", {})
    assert next(parts) == "Hello"
    with pytest.raises(ModelError, match="tiny"):
        next(parts)


def test_an_unreachable_model_gives_a_clear_error():
    model = OpenAICompatible("http://127.0.0.1:9/v1", "none")
    with pytest.raises(ModelError, match="Can't reach the model"):
        list(model.stream("", "", {}))
