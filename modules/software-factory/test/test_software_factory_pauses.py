"""scripts/pauses.py: `software-factory pause`, which takes an end within 90 days and only names it knows."""
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest

DAY = 24 * 3600


@pytest.fixture
def desk(load, world, monkeypatch, capsys):
    """`run("EX-1", "--days", "7")`: (the lines it prints, what it refuses). EX-1 and EX-2 are listed items; hello#7 and
    notes#9 are open pull requests."""
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    pauses, items, store, ship = load("pauses"), load("items"), load("store"), load("ship")
    monkeypatch.setattr(pauses, "time", SimpleNamespace(time=lambda: world.now))
    store.save(store.ITEMS(), {**items.BEFORE, "tickets": {"EX-1": {"done": False}, "EX-2": {"done": False}}})
    store.save(store.WATCH(), {name: {"url": f"https://github.com/octocat/{name.replace('#', '/pull/')}"}
                               for name in ("hello#7", "notes#9")})

    def run(*argv):
        try:
            pauses.main(argv)
            wrong = ""
        except ship.Fail as e:
            wrong = str(e)
        except SystemExit:
            return [], capsys.readouterr().err
        return capsys.readouterr().out.splitlines(), wrong

    def saved():
        return store.load(store.PAUSES())
    yield SimpleNamespace(run=run, saved=saved, pauses=pauses, store=store, now=world.now)
    monkeypatch.undo()
    time.tzset()


# --- what it refuses

@pytest.mark.parametrize("argv, says", [
    (["EX-1"], "a name goes with --days, --until or --clear"),
    (["--days", "7"], "each of those with a name"),
    (["--clear"], "each of those with a name"),
    (["EX-1", "--days", "7", "--clear"], "not allowed with"),
    (["EX-1", "--until", "Friday"], "invalid day value"),
    (["EX-1", "--days", "120"], "at most 90 days from now"),
    (["EX-1", "--until", "2027-03-26"], "at most 90 days from now"),
    (["EX-1", "--days", "0"], "in the future"),
    (["EX-1", "--until", "2026-12-24"], "in the future"),
    (["ex-1", "--days", "7"], "'ex-1' is no item on your lists"),
    (["#7", "--days", "7"], "'#7' is no item on your lists, and no pull request, which is written like hello#7"),
    (["EX-1", "EX-77", "--days", "7"], "'EX-77' is no item"),
])
def test_a_pause_that_is_refused_writes_nothing(desk, argv, says):
    lines, wrong = desk.run(*argv)
    assert says in wrong and not lines and desk.saved() == {}


# --- pause, list, clear

def test_a_set_is_paused_and_cleared_by_its_name_which_means_what_is_left_of_it(desk, load):
    desk.store.save(desk.store.ITEMS(), {**desk.store.load(desk.store.ITEMS()), "done": ["EX-3"]})
    load("asked").write({"at": 0, "name": "the notes", "land": False, "items": ["EX-1", "EX-2", "EX-3"]})
    desk.run("the notes", "--days", "2")
    assert list(desk.saved()) == ["EX-1", "EX-2"]
    desk.run("the notes", "--clear")
    assert desk.saved() == {}


def test_several_things_are_paused_at_once_with_a_note(desk):
    lines, _ = desk.run("EX-1", "hello#7", "--days", "7", "--note", "hackathon")
    assert lines == ["EX-1 paused until 12-31 (active): hackathon", "hello#7 paused until 12-31 (active): hackathon"]
    assert desk.saved()["EX-1"] == {"status": "paused", "until": desk.now + 7 * DAY, "note": "hackathon",
                                    "set": desk.now}


def test_a_pause_until_a_day_ends_as_that_day_begins(desk):
    lines, _ = desk.run("EX-1", "--until", "2027-01-05")
    assert lines == ["EX-1 paused until 01-05 (active)"]
    assert desk.pauses.datetime.fromtimestamp(desk.saved()["EX-1"]["until"]).isoformat() == "2027-01-05T00:00:00"


def test_a_pause_that_is_over_is_marked_and_does_not_hold(desk):
    desk.run("EX-1", "EX-2", "--days", "7")
    late = desk.saved()
    late["EX-1"]["until"] = desk.now - 60
    desk.store.save(desk.store.PAUSES(), late)
    assert desk.run()[0] == ["EX-1 paused until 12-24 (OVER: resume, extend or clear it)",
                             "EX-2 paused until 12-31 (active)"]
    assert desk.pauses.active(late, desk.now) == {"EX-2"}


def test_clear_ends_only_the_pause_it_names(desk):
    desk.run("EX-1", "hello#7", "--days", "7")
    assert desk.run("EX-1", "--clear")[0] == ["hello#7 paused until 12-31 (active)"]
    assert desk.run("hello#7", "--clear")[0] == ["nothing is paused"]


def test_a_pause_can_be_cleared_when_its_item_is_on_no_list_any_more(desk):
    desk.run("EX-1", "--days", "7")
    desk.store.ITEMS().unlink()
    assert desk.run("EX-1", "--clear") == (["nothing is paused"], "")


def test_a_pull_request_is_paused_under_the_name_the_lists_show(desk):
    desk.run("https://github.com/octocat/hello/pull/7", "octocat/notes#9", "--days", "7")
    assert [*desk.saved()] == ["hello#7", "notes#9"]
    prs = desk.store.load(desk.store.WATCH())
    prs["mona/hello#3"] = {"url": "https://github.com/mona/hello/pull/3"}
    desk.store.save(desk.store.WATCH(), prs)
    desk.run("https://github.com/mona/hello/pull/3", "--days", "7")
    assert "mona/hello#3" in desk.saved(), "its owner, because two of these repos are called hello"


@pytest.mark.parametrize("first, second", [("pauses", "items"), ("items", "pauses")])
def test_items_and_pauses_load_in_either_order(desk, first, second):
    """Each uses the other."""
    scripts = desk.pauses.__file__.rpartition("/")[0]
    subprocess.run([sys.executable, "-c", f"import {first}, {second}"], cwd=scripts, check=True)
