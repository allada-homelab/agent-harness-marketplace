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
LANDS = {"hello#7": "yes, land them, good night"}
BY_RULE = {"hello#7": "green ones of mine may merge"}


def written(login, body, kind="User", **more):
    return {"author": {"__typename": kind, "login": login}, "body": body, "createdAt": "2026-12-24T11:00:00Z",
            "submittedAt": "2026-12-24T11:00:00Z", **more}


OBJECTION = written("mona", "Please don't merge this before Monday, it breaks our import.")
ANSWER = written("octocat", "Not acting: out of scope of EX-1. @mona", createdAt="2026-12-24T12:00:00Z")
FROM_MONA = '@mona: "Please don\'t merge this before Monday, it breaks our import."'


def threads(*comments):
    """hello#7 with one review thread of these comments."""
    return {"reviewThreads": {"pageInfo": {"hasNextPage": False}, "nodes": [
        {"isResolved": True, "isOutdated": False, "comments": {"nodes": [*comments]}}]}}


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
    of EX-1, `one` of the set, `worker` of its worker (False: there is none), whose last report was read unless
    `unread`, `packet` the commit handed back, `claims` those that switchboard knows. `again()` asks once more, and
    `held()` gives why hello#7 waits."""
    names = ("alone", "asked", "store", "items", "my_prs", "workers", "yes", "ship", "cli", "tools")
    s = SimpleNamespace(**{name: load(name) for name in names})
    world.state.mkdir()
    d = SimpleNamespace(now=world.now, open=[], world=world, turn=s.workers.turn, **vars(s))
    monkeypatch.setattr(s.my_prs, "search", lambda settings: d.open)
    monkeypatch.setattr(s.my_prs, "ask_for", lambda urls, _: {**dict.fromkeys(urls), **{
        one["url"]: one for one in d.open if one["url"] in urls}})
    monkeypatch.setattr(s.workers, "workers", lambda: d.workers)
    monkeypatch.setattr(s.tools, "claims", lambda now: d.claims)
    monkeypatch.setattr(s.ship, "review_threads", lambda pr, comments: pr["reviewThreads"]["nodes"])
    for module in (s.alone, s.yes):
        monkeypatch.setattr(module, "time", SimpleNamespace(time=lambda: d.now), raising=False)

    def set_up(pr_=None, item=None, one=None, worker=None, packet=f"{7:040x}", settings="", read=0, others=(),
               unread=False, claims=None):
        world.settings(user=f"version = 1\n{settings}", account='version = 1\n[on]\nparts = ["linear"]\n')
        s.store.save(s.store.ITEMS(), {**s.items.BEFORE, "written_at": s.items.iso(world.now - read), "tickets": {
            "EX-1": picked(**{"part": "linear", "repo": "octocat/hello", **(item or {})}),
            "EX-9": picked(part="linear")}})
        if s.store.SETS().exists():
            s.store.SETS().unlink()
        s.asked.write({"at": NINE, "session": "", "name": "notes", "said": "build these",
                       "land": "yes, land them, good night", "items": {"EX-1": {}, "EX-2": {}}, **(one or {})})
        s.store.save(s.store.PACKETS(), {URL: packet} if packet else {})
        its = {"key": "EX-1", "id": "w1", "state": "done", "status": "idle", "at": "m", "error": "", "resets": 0}
        d.workers, d.claims = [] if worker is False else [{**its, **(worker or {})}], claims or {}
        s.store.save(s.store.READ(), {} if unread else {one["key"]: s.workers.turn(one) for one in d.workers})
        d.open = [pr(7, **{"body": "Fixes EX-1", "isDraft": True, **(pr_ or {})}), *others]

    def lands(**changed):
        set_up(**{"pr_" if name == "pr" else name: value for name, value in changed.items()})
        return again()

    def again():
        found, _ = s.alone.landings(d.open, d.settings(), d.now)
        return {one["ref"]: found[one["url"]].said for one in d.open if one["url"] in found}

    def held():
        found, held = s.alone.landings(d.open, d.settings(), d.now)
        assert URL not in found
        return held[URL].why

    def run(*argv):
        capsys.readouterr()
        s.alone.main(argv)
        return capsys.readouterr().out.splitlines()

    d.lands, d.again, d.held, d.run, d.set_up, d.settings = lands, again, held, run, set_up, load("settings").load
    return d


# ---- by a set that they let land

def test_the_finished_draft_of_a_set_lands_by_the_words_that_started_it(desk):
    assert desk.lands() == LANDS


@pytest.mark.parametrize("item, settings, lands", [
    ({"repo": "octocat/notes"}, "", {}),
    ({"repo": ""}, "", {}),
    ({"repo": "octocat/notes"}, '[repo."octocat/hello"]\ndeploys = {}\n', LANDS),   # nothing does there
    ({"repo": "Octocat/hello"}, "", LANDS)], ids=["not known", "none is named", "known", "its own"])
def test_in_another_repo_than_its_item_names_it_has_to_be_known_what_a_merge_deploys(desk, item, settings, lands):
    """The user was asked that about the repos that the set was shown with."""
    assert desk.lands(item=item, settings=settings) == lands


def test_an_item_that_only_was_not_read_is_not_called_over(desk):
    """One part of several gives no answer any more."""
    desk.set_up()
    desk.store.save(desk.store.READS(), {"parts": {"linear": {"read": desk.now - 3 * HOUR}}})
    assert desk.held() == "its item was not read for two hours"


def test_the_newest_of_the_default_branch_may_have_come_in_since(desk):
    assert desk.lands(pr=later("Merge branch 'main' into feat/7")) == LANDS


def test_the_second_pull_request_of_an_item_lands_too_once_the_first_one_has(desk):
    landed = {"done": True, "landed": True, "state": "landed"}
    assert desk.lands(pr={"body": "Part of EX-1"}, item=landed) == LANDS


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
    {"one": {"land": ""}},
    {"one": {"items": {"EX-2": {}}}},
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


# ---- what somebody wrote on it

BY_A_RULE = {"settings": RULE, "one": {"items": {"EX-2": {}}}}


@pytest.mark.parametrize("way", [{}, BY_A_RULE], ids=["by a set", "by a rule"])
@pytest.mark.parametrize("wrote, held", [
    ({"comments": [OBJECTION, ANSWER]}, FROM_MONA),
    ({"reviews": [{**OBJECTION, "state": "COMMENTED"}], "comments": [ANSWER]}, FROM_MONA),
    (threads(OBJECTION, ANSWER), FROM_MONA),
    ({"comments": [written("mona", "Not acting: ask Hubot first."), ANSWER]}, '@mona: "Not acting: ask Hubot first."'),
    ({"comments": [written("octocat", "Not like this: keep the old name.")]},
     'what you wrote: "Not like this: keep the old name."'),
    (threads(written("octocat", "Keep the old name here.")), 'what you wrote: "Keep the old name here."'),
], ids=["a comment", "a review", "a thread", "like an agent", "the user's comment", "the user's thread"])
def test_what_a_person_wrote_holds_it_whoever_answered(desk, way, wrote, held):
    way = {**way, "pr": {"isDraft": not way, **wrote}}
    assert desk.lands(**way) == {}
    assert desk.held() == f"first read {held}"


@pytest.mark.parametrize("wrote", [
    written("octocat", "Fixed in 1234567"), written("octocat", "@reviewer"),
    written("review-bot", "Looks risky.", "Bot"), written("hubot", "Coverage fell."),
    written("mona", "<!-- reviewer --> Two findings.")],
    ids=["a worker's answer", "a call of a bot", "a bot", "a program", "a bot in a person's name"])
def test_what_a_program_wrote_holds_nothing(desk, wrote):
    told = ('[repo."octocat/hello"]\nno_reply = ["hubot"]\n'
            'bots = {"reviewer" = {by = "mona", starts = "<!-- reviewer", call = "@reviewer"}}\n')
    assert desk.lands(settings=told, pr={"comments": [wrote, {**ANSWER, "body": "Fixed in 1234567 @mona"}]}) == LANDS


@pytest.mark.parametrize("at, then", [("2026-12-24T12:00:00Z", LANDS), ("2026-12-24T10:30:00Z", {})],
                         ids=["after it", "before it"])
def test_their_own_approval_settles_what_a_person_wrote(desk, at, then):
    approves = {**written("mona", "", state="APPROVED"), "submittedAt": at}
    assert desk.lands(pr={"comments": [OBJECTION, ANSWER], "reviews": [approves]}) == then


@pytest.mark.parametrize("hour, then", [(12, LANDS), (10, {})], ids=["after it", "before it"])
def test_a_yes_of_the_user_that_names_it_settles_what_was_written_before(desk, hour, then):
    desk.set_up(pr_={"comments": [OBJECTION, ANSWER]})
    desk.yes.note({"at": NINE + (hour - 9) * HOUR, "said": "land hello#7", "lands": [], "asked": [URL]})
    assert desk.again() == then


def test_what_lands_without_asking_is_no_yes_of_the_user(desk):
    desk.set_up()
    desk.run()   # it lists hello#7, with a note for `land`
    desk.open[0]["comments"] = [OBJECTION, ANSWER]
    assert desk.again() == {}


# ---- its worker, and what the main session holds back

@pytest.mark.parametrize("way", [{}, {**BY_A_RULE, "pr": {"isDraft": False}}], ids=["by a set", "by a rule"])
@pytest.mark.parametrize("worker, why", [
    ({"worker": {"status": "busy", "state": "working"}}, "its worker EX-1 is not back: working"),
    ({"worker": {"error": "Overloaded"}}, "its worker EX-1 is not back: stopped (Overloaded)"),
    ({"unread": True}, "nobody has read yet what its worker EX-1 said last"),
    ({"claims": {"ticket:EX-1": {"alive": True, "holder": "code-4", "purpose": "factory: question · in French too?"}}},
     'session "code-4" is on it'),
], ids=["it works", "it broke off", "not read", "a question"])
def test_it_waits_until_its_worker_is_back_and_was_heard(desk, way, worker, why):
    assert desk.lands(**way, **worker) == {}
    assert desk.held() == why


@pytest.mark.parametrize("line", [
    "EX-1: migrate the old files too?", f"Migrate the old files too? | {URL}", "hello#7 migrate the old files too?"])
def test_a_question_that_still_waits_on_the_user_holds_it(desk, line):
    desk.set_up()
    desk.store.USER().write_text(f"## Waiting on you\n\n- {line} (since 2026-12-24)\n")
    assert desk.again() == {}
    assert desk.held().lower() == 'you have not answered yet: "migrate the old files too?"'


def test_so_does_one_whose_words_only_name_the_item(desk):
    desk.set_up()
    desk.store.USER().write_text("## Waiting on you\n\n- Which color for EX-1?\n")
    assert desk.held() == 'you have not answered yet: "Which color for EX-1?"'


@pytest.mark.parametrize("key", ["hello#7", "octocat/hello#7", "feat-7"])
def test_a_worker_with_the_name_of_the_pull_request_or_of_its_branch_is_its_own_too(desk, key):
    desk.set_up(**{"pr_": {"isDraft": False}, **BY_A_RULE}, worker={"key": key, "error": "Overloaded"})
    assert desk.held() == f"its worker {key} is not back: stopped (Overloaded)"


def test_it_waits_for_the_workers_of_both_its_items(desk):
    assert desk.lands(pr={"body": "Fixes EX-1\n\nFixes EX-9"}, one={"items": {"EX-1": {}, "EX-9": {}}}) == LANDS
    desk.workers.append({**desk.workers[0], "key": "EX-9", "status": "busy"})
    assert desk.again() == {}
    desk.workers[1]["status"] = "idle"
    desk.store.save(desk.store.READ(), {one["key"]: desk.turn(one) for one in desk.workers})
    assert desk.again() == LANDS


@pytest.mark.parametrize("way", [{}, {**BY_A_RULE, "pr_": {"isDraft": False}}], ids=["by a set", "by a rule"])
def test_one_that_the_main_session_leaves_to_the_user_waits_until_its_next_commit(desk, way):
    desk.set_up(**way)
    said = desk.run("--leave", "hello#7", "It loosens a guard, which their rule leaves out")
    assert said == [f"hello#7 waits for the user with this reason, until it has a new commit: {URL}"]
    assert desk.again() == {}
    assert desk.held() == "first read why it did not land by itself: It loosens a guard, which their rule leaves out"
    desk.open[0].update(later("Merge branch 'main' into feat/7"))
    assert desk.again() != {}


def test_only_an_open_pull_request_can_be_left_to_the_user(desk):
    desk.set_up()
    with pytest.raises(desk.ship.Fail, match="hello#8 is no open pull request of yours"):
        desk.run("--leave", "hello#8", "why")


def test_nothing_lands_for_a_set_that_they_ended(desk):
    desk.set_up()
    desk.asked.end("notes", desk.now)
    assert desk.again() == {}


@pytest.mark.parametrize("paused", ["EX-1", "octocat/hello#7"])
def test_what_is_paused_waits(desk, paused):
    desk.set_up()
    desk.store.save(desk.store.PAUSES(), {paused: {"until": desk.now + HOUR, "note": "", "set": 1}})
    assert desk.again() == {}


@pytest.mark.parametrize("line", ["- EX-1 say hello [hold]", "- hello#7 [hold]", "- hello#7 [hold until May]"])
def test_what_is_on_hold_waits(desk, line):
    desk.set_up()
    desk.store.USER().write_text(f"## Focus order\n\n{line}\n")
    assert desk.again() == {}


def test_one_that_brings_another_along_waits(desk, pr):
    below = pr(8, shas=["b8" * 20])
    assert desk.lands(others=[below]) == LANDS
    assert desk.lands(others=[below], pr={"shas": ["b8" * 20, "a7" * 20]}) == {}


# ---- by a rule in their settings

def test_a_rule_lands_a_green_one_that_has_nothing_to_do_with_a_set(desk):
    assert desk.lands(settings=RULE, pr={"body": "Tidy up", "isDraft": False}) == BY_RULE
    assert desk.lands(pr={"body": "Tidy up", "isDraft": False}) == {}


def test_a_rule_for_some_files_lands_nothing_whose_files_could_not_be_read(desk):
    only = RULE + 'only = ["docs/"]\n'
    assert desk.lands(settings=only, pr={"body": "Tidy up", "isDraft": False, "paths": ["docs/a.md"]}) == BY_RULE
    assert desk.lands(settings=only, pr={"body": "Tidy up", "isDraft": False, "paths": None}) == {}


def test_a_draft_waits_whatever_a_rule_says(desk):
    assert desk.lands(settings=RULE, pr={"body": "Tidy up"}) == {}


def test_a_change_to_a_workflow_goes_by_a_rule_for_the_whole_repo_and_never_by_a_set(desk):
    workflow = {"paths": [".github/workflows/test.yml"], "isDraft": False}
    assert desk.lands(pr=workflow) == {}
    assert desk.lands(settings=RULE, pr=workflow) == BY_RULE


@pytest.mark.parametrize("changed", [
    {"item": {"trusted": False}},
    {"item": {"needs_input": True}},
    {"one": {"land": ""}},   # they have not said that it may land, so it comes back to them
], ids=str)
def test_a_rule_does_not_land_the_work_of_an_item_that_waits_for_them(desk, changed):
    assert desk.lands(settings=RULE, pr={"isDraft": False}, one={"items": {"EX-2": {}}}) == BY_RULE
    assert desk.lands(settings=RULE, pr={"isDraft": False}, **changed) == {}


# ---- the command, and `land`, which asks again

def test_the_command_shows_the_words_the_change_and_how_to_land_it(desk):
    desk.set_up(settings=RULE)
    assert desk.run()[1:] == [
        "", f"hello#7 Say hello: {URL}", '  They let the set "notes" land with: "yes, land them, good night"',
        f"  See the change: gh pr diff {URL}", "  software-factory land 1"]
    desk.set_up(settings=RULE, pr_={"body": "", "isDraft": False})
    assert desk.run()[3] == '  Their rule: "green ones of mine may merge"'


def test_its_note_is_one_that_land_takes_and_names_the_commit_that_was_handed_back(desk, load):
    desk.set_up(pr_=later("Merge branch 'main' into feat/7"))
    desk.run()
    assert load("land").agreed(1) == [{"url": URL, "sha": f"{7:040x}", "after": [], "holds": [], "alone": True}]
    note = json.loads(desk.yes.notes().read_text())
    assert (note["said"], note["alone"], note["deploys"]) == ("yes, land them, good night", True, [])


def test_with_nothing_to_land_it_says_so_and_writes_no_note(desk):
    desk.set_up(one={"items": {"EX-2": {}}})
    assert desk.run() == ["Nothing may land now without asking."]
    assert not desk.yes.notes().exists()


def test_the_code_of_one_that_no_words_cover_is_not_asked_for(desk, monkeypatch):
    """The watcher looks every five minutes, at all of them."""
    monkeypatch.setattr(desk.tools, "unreviewed", lambda pr: pytest.fail("GitHub was asked"))
    assert desk.lands(one={"items": ["EX-2"]}, settings='[repo."octocat/hello"]\nreview = "each"\n') == {}


@pytest.mark.parametrize("changed, why", [
    ({"pr_": {"createdAt": "2026-12-24T08:59:00Z"}}, "it is older than the set"),
    ({"pr_": {"pushed": "2026-12-24T15:40:00Z"}}, "pushed 3 minutes ago"),
    ({"pr_": {"paths": [".github/workflows/test.yml"]}},
     "it changes .github/workflows/test.yml: what runs by itself, or what an agent may do"),
    ({"packet": None}, "no worker has handed it back as finished")], ids=lambda it: it if isinstance(it, str) else "")
def test_it_says_why_a_finished_one_of_a_set_does_not_land(desk, changed, why):
    desk.set_up(**changed)
    assert desk.run()[1:] == ["", "Finished for a set, but not landing yet:", f"- hello#7 Say hello: {why}: {URL}"]


def test_it_does_not_say_so_of_one_that_is_still_being_built(desk):
    desk.set_up(pr_={"mergeable": "CONFLICTING"})
    assert desk.run() == ["Nothing may land now without asking."]


def test_while_everything_is_paused_nothing_may_land_whoever_says_so(desk):
    desk.set_up(settings=RULE)
    desk.run()
    desk.store.save(desk.store.PAUSE_ALL(), {"set": desk.now})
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
    {"pr_": {"body": "Fixes EX-1\n\nAsks: in French too?"}}, {"one": {"land": ""}}, {"item": {"trusted": False}},
    {"packet": "c" * 40}], ids=str)
def test_land_refuses_a_note_that_nothing_covers_any_more(desk, changed):
    desk.set_up()
    desk.run()
    desk.set_up(**changed)
    with pytest.raises(desk.ship.Fail, match="hello#7 may not land without asking now"):
        desk.alone.still(1)


def test_after_a_stop_it_says_what_the_pull_request_lacks_and_how_to_go_on(desk):
    desk.set_up()
    desk.run()
    desk.set_up(pr_={**later("Merge branch 'main' into feat/7"), "pushed": "2026-12-24T15:40:00Z"})
    with pytest.raises(desk.ship.Fail) as refused:
        desk.alone.still(1)
    assert str(refused.value) == ("hello#7 may not land without asking now: pushed 3 minutes ago. "
                                  "`software-factory alone` lists it again once it may")


def test_land_refuses_one_that_their_list_does_not_show_any_more(desk, monkeypatch):
    desk.set_up()
    desk.run()
    monkeypatch.setattr(desk.my_prs, "search", lambda settings: [])
    with pytest.raises(desk.ship.Fail, match="may not land without asking now: nothing that they said covers it"):
        desk.alone.still(1)


def test_land_may_go_on_after_the_merge(desk, monkeypatch):
    desk.set_up()
    desk.run()
    desk.open[0]["state"] = "MERGED"
    monkeypatch.setattr(desk.my_prs, "search", lambda settings: [])
    desk.alone.still(1)


def test_a_yes_of_the_user_is_not_asked_again(desk):
    desk.set_up(one={"land": ""})
    desk.yes.note({"said": "land hello#7", "lands": [{"url": URL, "sha": f"{7:040x}", "after": [], "holds": []}]})
    desk.alone.still(1)


def test_the_command_land_starts_nothing_while_everything_is_paused(desk, load, monkeypatch):
    desk.set_up()
    desk.run()
    load("store").save(load("store").PAUSE_ALL(), {"set": desk.now})
    monkeypatch.setattr("sys.argv", ["software-factory", "land", "1"])
    monkeypatch.setattr(load("land"), "land", lambda number: pytest.fail("it began to land"))
    with pytest.raises(SystemExit, match="nothing starts or lands now"):
        load("cli").main()


def test_the_command_land_asks_first(desk, monkeypatch):
    desk.set_up()
    desk.run()
    desk.asked.end("notes", desk.now)
    monkeypatch.setattr("sys.argv", ["software-factory", "land", "1"])
    with pytest.raises(SystemExit, match="may not land without asking now"):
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
