"""scripts/alone.py: which pull requests may land now without another question, by the words of a set or of a rule, and
that `land` asks all of it again.

In each test one thing is not as it should be with hello#7, the finished work of a set that the user told to build and
land. GitHub's answers and the list of workers are the tests' own; the rest is the real thing."""
import json
from types import SimpleNamespace

import pytest
from test_software_factory_sidebar import picked

HOUR, NINE = 3600, 1798102800   # nine in the morning; hello#7 was opened at ten, and it is a quarter to four now
URL = "https://github.com/octocat/hello/pull/7"
RULE = '[[alone]]\ndo = "land"\nrepos = ["octocat/*"]\nsaid = "green ones of mine may merge"\n'
LANDS = {"hello#7": "build and land, good night"}
BY_RULE = {"hello#7": "green ones of mine may merge"}


def written(login, body, kind="User", **more):
    return {"author": {"__typename": kind, "login": login}, "body": body, "createdAt": "2026-12-24T11:00:00Z",
            "submittedAt": "2026-12-24T11:00:00Z", **more}


def commit(oid, title, author="Octo Cat"):
    return {"commit": {"oid": oid, "committedDate": "2026-12-24T11:00:00Z", "messageHeadline": title,
                       "author": {"name": author}, "parents": {"totalCount": 1}}}


def later(title, author="Octo Cat"):
    """hello#7 with one more commit than the one that was handed back."""
    first = commit(f"{7:040x}", "Say hello")
    return {"headRefOid": "b" * 40, "history": {"totalCount": 2, "nodes": [first, commit("b" * 40, title, author)]}}


@pytest.fixture
def desk(load, world, pr, monkeypatch, capsys):
    """`lands(…)`: {name: the words that let it land}, with one thing changed: `pr` and `item` are fields of hello#7 and
    of EX-1, `one` of the set, `worker` of its worker (False: there is none), `packet` the commit handed back."""
    names = ("alone", "asked", "store", "items", "my_prs", "workers", "yes", "ship", "cli")
    s = SimpleNamespace(**{name: load(name) for name in names})
    world.state.mkdir()
    d = SimpleNamespace(now=world.now, open=[], world=world, **vars(s))
    monkeypatch.setattr(s.my_prs, "search", lambda settings: d.open)
    monkeypatch.setattr(s.my_prs, "reread", lambda urls: {one["url"]: one for one in d.open if one["url"] in urls})
    monkeypatch.setattr(s.workers, "workers", lambda: d.workers)
    for module in (s.alone, s.yes):
        monkeypatch.setattr(module, "time", SimpleNamespace(time=lambda: d.now), raising=False)

    def set_up(pr_=None, item=None, one=None, worker=None, packet=f"{7:040x}", settings="", read=0, others=()):
        world.settings(user=f"version = 1\n{settings}", account='version = 1\n[on]\nparts = ["linear"]\n')
        s.store.save(s.store.ITEMS(), {**s.items.BEFORE, "written_at": s.items.iso(world.now - read), "tickets": {
            "EX-1": picked(part="linear", **(item or {})), "EX-9": picked(part="linear")}})
        if s.store.SETS().exists():
            s.store.SETS().unlink()
        s.asked.write({"at": NINE, "session": "", "name": "notes", "said": "build and land, good night", "land": True,
                       "items": ["EX-1", "EX-2"], **(one or {})})
        s.store.save(s.store.PACKETS(), {URL: packet} if packet else {})
        its = {"key": "EX-1", "id": "w1", "state": "done", "status": "idle", "at": "m", "error": "", "resets": 0}
        d.workers = [] if worker is False else [{**its, **(worker or {})}]
        d.open = [pr(7, **{"body": "Fixes EX-1", "isDraft": True, **(pr_ or {})}), *others]

    def lands(**changed):
        set_up(**{"pr_" if name == "pr" else name: value for name, value in changed.items()})
        found = s.alone.landings(d.open, d.settings(), d.now)
        return {one["ref"]: found[one["url"]].said for one in d.open if one["url"] in found}

    def run(*argv):
        capsys.readouterr()
        s.alone.main(argv)
        return capsys.readouterr().out.splitlines()

    d.lands, d.run, d.set_up, d.settings = lands, run, set_up, load("settings").load
    return d


# ---- by a set that they told to build and land

def test_the_finished_draft_of_a_set_lands_by_the_words_that_started_it(desk):
    assert desk.lands() == LANDS


def test_the_newest_of_the_default_branch_may_have_come_in_since(desk):
    assert desk.lands(pr=later("Merge branch 'main' into feat/7")) == LANDS


@pytest.mark.parametrize("over", [
    {"body": "Fixes EX-1\n\nAsks: in French too?"},
    {"body": "Fixes EX-1\n\nPart of EX-9"},                      # an item that is not in the set
    {"body": "Says hello."},                                     # it names none
    {"createdAt": "2026-12-24T08:59:00Z"},                       # it was there before the set
    {"marker": "the public blog\n"},                             # its merge deploys
    {"baseRefName": "next"},
    {"mergeable": "CONFLICTING"},
    {"reviewDecision": "REVIEW_REQUIRED"},
    {"reviewDecision": "CHANGES_REQUESTED"},
    {"comments": [written("mona", "Not this way.")]},
    {"reviews": [written("mona", "Fine, but rename it first", state="APPROVED")],
     "approval": ['@mona: "Fine, but rename it first"']},
    {"pushed": "2026-12-24T15:40:00Z"},                          # somebody may still be at work on it
    {"paths": None},                                             # its files could not be read
    {"paths": ["hello.py", "software-factory/user.toml"]},       # what the factory itself goes by
    {"paths": ["hello.py", ".github/workflows/test.yml"]},       # what runs by itself
    {"paths": ["hello.py", ".claude/settings.json"]},            # what an agent may do
    later("Say more"),
    later("Merge branch 'other' into feat/7", "hubot"),
], ids=str)
def test_a_pull_request_that_is_not_just_what_they_agreed_to_waits(desk, over):
    assert desk.lands(pr=over) == {}


@pytest.mark.parametrize("changed", [
    {"item": {"trusted": False}},
    {"item": {"needs_input": True}},
    {"item": {"done": True}},
    {"read": 3 * HOUR},                                          # what it asks by now, nobody knows
    {"one": {"land": False}},
    {"one": {"items": ["EX-2"]}},
    {"packet": None},                                            # nobody has handed it back as finished
    {"packet": "c" * 40},
    {"worker": False},
    {"worker": {"status": "busy"}},
    {"worker": {"error": "You've hit your session limit"}},
    {"settings": '[repo."octocat/hello"]\nreview = "each"\n'},   # its repo wants a review, and none has read it
    {"settings": '[repo."octocat/hello"]\nreview = "huge"\n'},   # a mistake
    {"settings": "[broken"},                                     # nothing in the file can be read
    {"settings": '[on]\nhide = ["octocat/hello"]\n'},
    {"settings": '[on]\nleave = ["octocat/hello"]\n'},
], ids=str)
def test_what_does_not_come_out_of_the_set_as_agreed_waits(desk, changed):
    assert desk.lands(**changed) == {}


def test_nothing_lands_for_a_set_that_they_ended(desk):
    desk.set_up()
    desk.asked.end("notes", desk.now)
    assert desk.alone.landings(desk.open, desk.settings(), desk.now) == {}


@pytest.mark.parametrize("paused", ["EX-1", "hello#7", "octocat/hello#7"])
def test_what_is_paused_waits(desk, paused):
    desk.set_up()
    desk.store.save(desk.store.PAUSES(), {paused: {"status": "paused", "until": desk.now + HOUR, "note": "", "set": 1}})
    assert desk.alone.landings(desk.open, desk.settings(), desk.now) == {}


@pytest.mark.parametrize("line", ["- EX-1 say hello [hold]", "- hello#7 [hold]", "- hello#7 [hold until May]"])
def test_what_is_on_hold_waits(desk, line):
    desk.set_up()
    desk.store.USER().write_text(f"## Focus order\n\n{line}\n")
    assert desk.alone.landings(desk.open, desk.settings(), desk.now) == {}


def test_one_that_brings_another_along_waits(desk, pr):
    below = pr(8, shas=["b8" * 20])
    assert desk.lands(others=[below]) == LANDS
    assert desk.lands(others=[below], pr={"shas": ["b8" * 20, "a7" * 20]}) == {}


# ---- by a rule in their settings

def test_a_rule_lands_a_green_one_that_has_nothing_to_do_with_a_set(desk):
    assert desk.lands(settings=RULE, pr={"body": "Tidy up", "isDraft": False}) == BY_RULE
    assert desk.lands(pr={"body": "Tidy up", "isDraft": False}) == {}


def test_a_draft_waits_whatever_a_rule_says(desk):
    assert desk.lands(settings=RULE, pr={"body": "Tidy up"}) == {}


def test_a_change_to_a_workflow_goes_by_a_rule_for_the_whole_repo_and_never_by_a_set(desk):
    workflow = {"paths": [".github/workflows/test.yml"], "isDraft": False}
    assert desk.lands(pr=workflow) == {}
    assert desk.lands(settings=RULE, pr=workflow) == BY_RULE


@pytest.mark.parametrize("changed", [
    {"item": {"trusted": False}},
    {"item": {"needs_input": True}},
    {"one": {"land": False}},   # they said "build", so it comes back to them
], ids=str)
def test_a_rule_does_not_land_the_work_of_an_item_that_waits_for_them(desk, changed):
    assert desk.lands(settings=RULE, pr={"isDraft": False}, one={"items": ["EX-2"]}) == BY_RULE
    assert desk.lands(settings=RULE, pr={"isDraft": False}, **changed) == {}


# ---- the command, and `land`, which asks again

def test_the_command_shows_the_words_the_change_and_how_to_land_it(desk):
    desk.set_up(settings=RULE)
    assert desk.run()[1:] == [
        "", f"hello#7 Say hello: {URL}", '  They started the set "notes" with: "build and land, good night"',
        f"  See the change: gh pr diff {URL}", "  software-factory land 1"]
    desk.set_up(settings=RULE, pr_={"body": "", "isDraft": False})
    assert desk.run()[3] == '  Their rule: "green ones of mine may merge"'


def test_its_note_is_one_that_land_takes_and_names_the_commit_that_was_handed_back(desk, load):
    desk.set_up(pr_=later("Merge branch 'main' into feat/7"))
    desk.run()
    assert load("land").agreed(1) == [{"url": URL, "sha": f"{7:040x}", "after": [], "holds": []}]
    note = json.loads(desk.yes.notes().read_text())
    assert (note["said"], note["alone"], note["deploys"]) == ("build and land, good night", True, [])


def test_with_nothing_to_land_it_says_so_and_writes_no_note(desk):
    desk.set_up(packet=None)
    assert desk.run() == ["Nothing may land now without asking."]
    assert not desk.yes.notes().exists()


def test_while_everything_is_paused_nothing_may_land_whoever_says_so(desk):
    desk.set_up(settings=RULE)
    desk.run()
    desk.store.save(desk.store.PAUSES(), {"all": {"set": desk.now}})
    assert [line.partition(" since ")[0] for line in desk.run()] == ["Everything is paused"]
    with pytest.raises(desk.ship.Fail, match="may not land"):
        desk.alone.still(1)


def test_it_leaves_the_list_that_the_user_was_shown_alone(desk, load):
    desk.set_up()
    desk.run()
    assert load("rows").shown() is None


def test_land_goes_on_with_a_note_that_still_holds(desk):
    desk.set_up()
    desk.run()
    desk.alone.still(1)


@pytest.mark.parametrize("changed", [
    {"pr_": {"body": "Fixes EX-1\n\nAsks: in French too?"}}, {"one": {"land": False}}, {"item": {"trusted": False}},
    {"packet": "c" * 40}], ids=str)
def test_land_refuses_a_note_that_nothing_covers_any_more(desk, changed):
    desk.set_up()
    desk.run()
    desk.set_up(**changed)
    with pytest.raises(desk.ship.Fail, match="hello#7 may not land without asking any more"):
        desk.alone.still(1)


def test_land_refuses_one_that_their_list_does_not_show_any_more(desk, monkeypatch):
    desk.set_up()
    desk.run()
    monkeypatch.setattr(desk.my_prs, "search", lambda settings: [])
    with pytest.raises(desk.ship.Fail, match="may not land"):
        desk.alone.still(1)


def test_land_may_go_on_after_the_merge(desk, monkeypatch):
    desk.set_up()
    desk.run()
    desk.open[0]["state"] = "MERGED"
    monkeypatch.setattr(desk.my_prs, "search", lambda settings: [])
    desk.alone.still(1)


def test_a_yes_of_the_user_is_not_asked_again(desk):
    desk.set_up(one={"land": False})
    desk.yes.note({"said": "land hello#7", "lands": [{"url": URL, "sha": f"{7:040x}", "after": [], "holds": []}]})
    desk.alone.still(1)


def test_the_command_land_asks_first(desk, monkeypatch):
    desk.set_up()
    desk.run()
    desk.asked.end("notes", desk.now)
    monkeypatch.setattr("sys.argv", ["software-factory", "land", "1"])
    with pytest.raises(SystemExit, match="may not land without asking any more"):
        desk.cli.main()


@pytest.mark.parametrize("over", [
    {"body": "Fixes EX-1", "after": [{"url": URL[:-1] + "3", "ref": "hello#3", "live": False}]},
    {"body": "Fixes EX-1", "after": [{"url": URL[:-1] + "3", "ref": "hello#3", "live": True}]},
    {"body": "Fixes EX-1\n\nThen: make seed"},
], ids=str)
def test_what_its_text_still_waits_for_keeps_it_from_landing(desk, over):
    assert desk.lands(pr=over) == {}


def test_the_note_names_the_lines_that_were_met_by_then(desk):
    """`After:` one that has landed holds nothing back, but `land` goes on only when it was known at the yes."""
    desk.set_up(pr_={"body": "Fixes EX-1\n\nAfter: hello#3", "after": []})
    desk.run()
    [land] = json.loads(desk.yes.notes().read_text(encoding="utf-8").splitlines()[-1])["lands"]
    assert desk.yes.written(desk.open[0], land) == ""
