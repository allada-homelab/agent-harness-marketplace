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
    world.settings(user='version = 1\n[on]\nparts = ["linear"]\n')
    store.save(store.ITEMS(), {**items.BEFORE, "tickets": {key: {"part": "linear", "done": False}
                                                           for key in ("EX-1", "EX-2")}})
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

    def opened(repo, number):
        """A PR of the user's in another repo of the same name, so all of them are listed with their owners."""
        prs = {"octocat/" + name: pr for name, pr in store.load(store.WATCH()).items()}
        store.save(store.WATCH(), {**prs, f"{repo}#{number}": {"url": f"https://github.com/{repo}/pull/{number}"}})

    def saved():
        return store.load(store.PAUSES())
    yield SimpleNamespace(run=run, saved=saved, opened=opened, pauses=pauses, store=store, now=world.now)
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
    (["#7", "--days", "7"], "'#7' is no item on your lists, and none of your open pull requests"),
    (["helo#7", "--days", "7"], "which are written like hello#7"),
    (["hello#9", "--days", "7"], "that the watcher has seen, which"),
    (["hello#9", "--days", "7"], "If it was opened since the last look, try again in a few minutes"),
    (["hello#8", "--days", "7"], "'hello#8' is no item"),
    (["https://github.com/mona/hello/pull/7", "--days", "7"], "none of your open pull requests"),
    (["hello#7 hello#8", "--days", "7"], "'hello#7 hello#8' is no item"),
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


@pytest.mark.parametrize("word", ["hello#7", "Hello#7", "octocat/hello#7", "https://github.com/OctoCat/Hello/pull/7"])
def test_a_pull_request_is_kept_with_its_owner_however_it_is_written(desk, word):
    assert desk.run(word, "--days", "7")[0] == ["hello#7 paused until 12-31 (active)"]
    assert [*desk.saved()] == ["octocat/hello#7"]


def test_a_pause_holds_when_a_second_repo_of_that_name_joins_the_lists(desk):
    desk.run("hello#7", "--days", "7")
    desk.opened("mona/hello", 3)
    assert desk.run()[0] == ["octocat/hello#7 paused until 12-31 (active)"]
    assert desk.run("octocat/hello#7", "--clear")[0] == ["nothing is paused"]


def test_a_pause_of_what_is_over_holds_nothing(desk):
    """EX-5 has landed and still has to be closed, and hello#7 is open. An item that nobody lists may only be out of its
    reader's sight."""
    one = {"status": "paused", "until": desk.now + DAY, "note": "", "set": 1}
    names = ("EX-1", "EX-2", "EX-3", "EX-4", "EX-5", "octocat/hello#7", "octocat/hello#8")
    desk.store.save(desk.store.PAUSES(), dict.fromkeys(names, one))
    known = {"EX-1": {"state": "open"}, "EX-2": {"state": "done"}, "EX-3": {}, "EX-5": {"state": "landed"}}
    holds = desk.pauses.load(known, {"octocat/hello"}, ["https://github.com/octocat/hello/pull/7"])
    assert [*holds] == ["EX-1", "EX-4", "EX-5", "hello#7"]


def test_a_pause_from_before_owners_were_kept_still_counts(desk):
    old = {"status": "paused", "until": desk.now + DAY, "note": "", "set": 1}
    desk.store.save(desk.store.PAUSES(), {"hello#7": old, "gone#1": old})
    desk.opened("mona/hello", 3)
    repos = {"octocat/hello", "mona/hello"}
    assert desk.pauses.load({}, repos, [f"https://github.com/{repo}/pull/7" for repo in repos]) == dict.fromkeys(
        ("octocat/hello#7", "mona/hello#7"), old)
    desk.run("octocat/hello#7", "mona/hello#7", "gone#1", "--clear")
    assert desk.saved() == {}


def test_who_uses_only_the_list_has_nothing_put_aside_and_nothing_more_is_read(load, world, pr, monkeypatch):
    pauses = load("pauses")
    monkeypatch.setattr(pauses, "items", None)
    assert pauses.set_aside([pr(7)], world.now) == {}


@pytest.mark.parametrize("first, second", [("pauses", "items"), ("items", "pauses")])
def test_items_and_pauses_load_in_either_order(desk, first, second):
    """Each uses the other."""
    scripts = desk.pauses.__file__.rpartition("/")[0]
    subprocess.run([sys.executable, "-c", f"import {first}, {second}"], cwd=scripts, check=True)
