"""scripts/quiet.py: when it is quiet, since when, and when the digest is due. In UTC; 2026-12-17 is a Thursday."""
import os
import time
from datetime import datetime

import pytest

H, MIN = 3600, 60
NIGHT, BEGAN = "2026-12-17T22:00", "2026-12-17T23:01"


def at(text):
    return text and datetime.fromisoformat(f"{text}+00:00").timestamp()


@pytest.fixture
def quiet(load, world, monkeypatch):
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    yield load("quiet")
    monkeypatch.undo()
    time.tzset()


@pytest.mark.parametrize("now, ago, is_quiet", [
    ("2026-12-17T10:00", 2 * H, False), ("2026-12-17T10:00", 3 * H + MIN, True),   # working hours: three hours
    ("2026-12-17T20:00", 59 * MIN, False), ("2026-12-17T20:00", 61 * MIN, True),   # after them: one
    ("2026-12-17T07:59", 61 * MIN, True), ("2026-12-19T12:00", 61 * MIN, True),    # before them, and on a Saturday
    ("2026-12-17T20:00", 10, False),
])
def test_it_is_quiet_three_hours_after_the_last_prompt_and_one_outside_working_hours(quiet, now, ago, is_quiet):
    assert quiet.is_quiet(at(now), at(now) - ago) is is_quiet


def test_it_is_never_quiet_before_the_first_prompt(quiet, world):
    assert quiet.last_prompt() is None
    assert quiet.is_quiet(at("2026-12-17T20:00"), None) is False


def test_the_last_prompt_is_the_time_of_its_file(quiet, load):
    file = load("store").LAST_PROMPT()
    file.parent.mkdir(parents=True)
    file.touch()
    os.utime(file, (at(NIGHT), at(NIGHT)))
    assert quiet.last_prompt() == at(NIGHT)


@pytest.mark.parametrize("now, last, began", [
    ("2026-12-17T20:00", "2026-12-17T18:30", "2026-12-17T19:31"),   # an hour after it, once working hours were over
    ("2026-12-17T14:00", "2026-12-17T10:00", "2026-12-17T13:01"),   # three hours after it, within them
    ("2026-12-17T20:00", "2026-12-17T19:30", None),
])
def test_when_quiet_mode_began(quiet, now, last, began):
    assert quiet.since(at(now), at(last)) == at(began)


@pytest.mark.parametrize("now, last, seen, given, due", [
    ("2026-12-18T08:05", NIGHT, BEGAN, None, True),
    ("2026-12-18T08:05", NIGHT, BEGAN, "2026-12-18T08:01", False),   # once that day
    ("2026-12-18T07:55", NIGHT, BEGAN, None, False),
    ("2026-12-19T08:05", NIGHT, BEGAN, None, False),                 # a Saturday
    ("2026-12-18T08:05", None, None, None, False),
])
def test_the_digest_comes_on_a_weekday_from_eight(quiet, now, last, seen, given, due):
    assert quiet.digest_due(at(now), at(last), at(seen), at(given) or 0) is due


@pytest.mark.parametrize("now, last, seen, given, due", [
    ("2026-12-19T12:00", "2026-12-19T11:59", "2026-12-18T20:00", "2026-12-18T08:05", True),
    ("2026-12-19T12:00", "2026-12-19T11:59", "2026-12-18T20:00", "2026-12-18T21:00", False),   # that night had its own
    ("2026-12-19T12:00", "2026-12-19T11:59", None, None, False),                               # it was never quiet
    ("2026-12-18T09:00", "2026-12-18T08:59", BEGAN, "2026-12-18T08:05", False),                # it came at eight
])
def test_the_first_prompt_after_a_quiet_time_brings_the_digest(quiet, now, last, seen, given, due):
    assert quiet.digest_due(at(now), at(last), at(seen), at(given) or 0) is due
