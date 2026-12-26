"""What a model says at the end, when nothing holds it to the form that was asked for."""

import json
import sys

import pytest
from test_dual_review_command import MODULE, finding

SKILL = MODULE / "skills/dual-agent-pr-review"
sys.dont_write_bytecode = True  # another test reads every file of the skill as text
sys.path.insert(0, str(SKILL / "scripts"))
import answer  # noqa: E402

SCHEMA = json.loads((SKILL / "schemas/findings.json").read_text())


@pytest.mark.parametrize("text", [
    '{"a": {"b": 1}}', 'Here it is:\n```json\n{"a": {"b": 1}}\n```\nDone.', 'I read `f() {}` and `{"x": 1}`: {"a": {"b": 1}}', "{\"a\": {\"b\": 1}} {broken",
])
def test_the_answer_is_found_in_what_stands_around_it(text):
    assert answer.found(text) == {"a": {"b": 1}}


def test_a_line_break_inside_a_text_does_no_harm():
    assert answer.found('{"a": "one\ntwo"}') == {"a": "one\ntwo"}


def test_without_an_answer_there_is_none():
    assert answer.found("I found {nothing} at all.") is None


@pytest.mark.parametrize("change, mistake", [
    ({"line": "12"}, "the answer.findings[0].line is not of the type integer"),
    ({"severity": "high"}, "the answer.findings[0].severity is 'high', and not one of blocking, non-blocking"),
    ({"line": True}, "the answer.findings[0].line is not of the type integer"),
])
def test_what_does_not_fit_is_named_with_its_place(change, mistake):
    assert mistake in answer.wrong({"summary": "s", "findings": [{**finding("A-1"), **change}]}, SCHEMA)


def test_what_nobody_asked_for_is_left_out():
    given = {"summary": "s", "findings": [], "mood": "good"}
    assert answer.wrong(given, SCHEMA) == [] and given == {"summary": "s", "findings": []}


@pytest.mark.parametrize("stop, text", [("stop", "last"), ("length", ""), ("error", "")])
def test_only_a_finished_last_message_counts(stop, text):
    """An answer that was cut off may still hold some small object."""
    events = [{"type": "message_end", "message": {"role": "assistant", "content": [{"type": "text", "text": said}], "stopReason": stop}} for said in ("first", "last")]
    assert answer.last_words("\n".join(map(json.dumps, events)) + '\n{"type": "mess') == text


def test_a_line_separator_in_the_answer_does_not_cut_it():
    """JSON leaves U+2028 and U+0085 as they are, and Python's splitlines() cuts at both."""
    said = '{"summary": "one\u2028two\x85three", "findings": []}'
    event = {"type": "message_end", "message": {"role": "assistant", "content": [{"type": "text", "text": said}], "stopReason": "stop"}}
    assert answer.last_words(json.dumps(event, ensure_ascii=False)) == said
