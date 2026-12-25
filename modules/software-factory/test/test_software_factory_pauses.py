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
    notes#9 are open pull requests. `stopped`: what the stop of the workers says, or why it can't be."""
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    pauses, items, store, ship = load("pauses"), load("items"), load("store"), load("ship")
    monkeypatch.setattr(pauses, "time", SimpleNamespace(time=lambda: world.now))
    world.settings(user='version = 1\n[on]\nparts = ["linear"]\n')
    store.save(store.ITEMS(), {**items.BEFORE, "tickets": {key: {"part": "linear", "done": False}
                                                           for key in ("EX-1", "EX-2")}})
    store.save(store.WATCH(), {
        name: {"url": f"https://github.com/octocat/{name.replace('#', '/pull/')}", "tickets": []}
        for name in ("hello#7", "notes#9")})

    stopped = []

    def stop_all():
        yield from stopped
    monkeypatch.setattr(load("workers"), "stop_all", stop_all)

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
        store.save(store.WATCH(), {**prs, f"{repo}#{number}": {"url": f"https://github.com/{repo}/pull/{number}",
                                                                "tickets": []}})

    def saved():
        return store.load(store.PAUSES())
    yield SimpleNamespace(run=run, saved=saved, opened=opened, pauses=pauses, store=store, now=world.now, ship=ship,
                          stopped=stopped)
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
    (["all", "--days", "7"], "no date"),
    (["all", "--note", "a break"], "no note"),
    (["all", "EX-1"], "no other name"),
    (["all", "--clear"], "it is `pause all`, and `pause all --end`"),
    (["EX-1", "--end"], "it is `pause all`, and `pause all --end`"),
    (["all", "--end"], "there is no pause of everything to end"),
])
def test_a_pause_that_is_refused_writes_nothing(desk, argv, says):
    lines, wrong = desk.run(*argv)
    assert says in wrong and not lines and desk.saved() == {}


# --- pause, list, clear

NOT_THIS = "A landing that runs already goes on; `software-factory pause all` stops it"


def test_a_set_is_paused_and_cleared_by_its_name_which_means_what_is_left_of_it(desk, load):
    desk.store.save(desk.store.ITEMS(), {**desk.store.load(desk.store.ITEMS()), "done": ["EX-3"]})
    load("asked").write({"at": 0, "name": "the notes", "land": False, "items": ["EX-1", "EX-2", "EX-3"]})
    desk.run("the notes", "--days", "2")
    assert list(desk.saved()) == ["EX-1", "EX-2"]
    desk.run("the notes", "--clear")
    assert desk.saved() == {}


def test_several_things_are_paused_at_once_with_a_note(desk):
    lines, _ = desk.run("EX-1", "hello#7", "--days", "7", "--note", "hackathon")
    assert lines == ["EX-1 paused until 12-31 (active): hackathon", "hello#7 paused until 12-31 (active): hackathon",
                     NOT_THIS]
    assert desk.saved()["EX-1"] == {"status": "paused", "until": desk.now + 7 * DAY, "note": "hackathon",
                                    "set": desk.now}


def test_a_pause_until_a_day_ends_as_that_day_begins(desk):
    lines, _ = desk.run("EX-1", "--until", "2027-01-05")
    assert lines == ["EX-1 paused until 01-05 (active)", NOT_THIS]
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
    assert desk.run(word, "--days", "7")[0] == ["hello#7 paused until 12-31 (active)", NOT_THIS]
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


# --- everything at once

SENTENCE = "Everything is paused since 12-24 15:43, until `software-factory pause all --end`"


def test_everything_is_paused_until_that_is_ended(desk):
    desk.run("all")
    assert desk.pauses.everything() == SENTENCE and desk.run()[0] == [SENTENCE, "nothing is paused"]
    with pytest.raises(desk.ship.Fail, match=f"nothing starts or lands now. {SENTENCE}, which only the user can ask"):
        desk.pauses.refuse()
    desk.run("all", "--end")
    assert desk.pauses.everything() == "" and desk.pauses.refuse() is None


def test_the_other_pauses_come_and_go_beside_it(desk):
    desk.run("EX-1", "hello#7", "--days", "7")
    desk.run("all")
    desk.run("EX-1", "--clear")
    desk.pauses.end(["https://github.com/octocat/hello/pull/7"])
    desk.run("EX-2", "--days", "7")
    assert list(desk.saved()) == ["all", "EX-2"]
    desk.run("all", "--end")
    assert list(desk.saved()) == ["EX-2"]


def test_said_again_it_holds_since_the_first_time(desk):
    desk.store.save(desk.store.PAUSES(), {"all": {"set": desk.now - DAY}})
    assert desk.run("all")[0][0].startswith("Everything is paused since 12-23 15:43")


def test_what_became_of_the_workers_is_said_and_one_that_runs_on_is_a_failure(desk):
    desk.stopped += [(True, "stopped: worker EX-1"), (False, "NOT stopped: worker EX-2")]
    assert desk.run("all")[0][1:] == ["stopped: worker EX-1", "NOT stopped: worker EX-2"]
    assert desk.pauses.main(["all"]) == 1
    desk.stopped.pop()
    assert desk.pauses.main(["all"]) == 0


def test_it_holds_also_when_nobody_can_stop_the_workers(desk, load, monkeypatch):
    def fails():
        raise desk.ship.Fail("`claude agents` does not start")
    monkeypatch.setattr(load("workers"), "stop_all", fails)
    assert "the workers that run were NOT stopped: `claude agents` does not start" in desk.run("all")[1]
    assert desk.pauses.everything()
