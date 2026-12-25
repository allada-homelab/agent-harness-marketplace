"""scripts/watch.py: what wakes the main session, and that nothing is said twice or lost.

GitHub, the clock and what the other sources answer are stand-ins; every decision about a pull request is my_prs.py's
own. Times are UTC. 2026-12-17 is a Thursday, and `NOW` a Thursday afternoon."""
import json
import os
import signal
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from copy import deepcopy
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

NOW, HOUR, MIN = 1798127000, 3600, 60
HELLO = "https://github.com/octocat/hello/pull"
LOOK = ["nothing new (2 open PRs)"]


class Waits(Exception):
    """The watcher has said nothing and waits on."""


class Dies(BaseException):
    """The computer goes down."""


def at(text):
    return datetime.fromisoformat(f"{text}+00:00").timestamp()


def thread(link):
    said = {"author": {"login": "mona"}, "body": "drop this flag", "url": link}
    return {"pageInfo": {"hasNextPage": False},
            "nodes": [{"isResolved": False, "isOutdated": False, "comments": {"nodes": [said]}}]}


def checks(*names, status="COMPLETED", conclusion="SUCCESS", description=None):
    """A pull request's checks. With a `description` they are of the older kind, which has one."""
    old = {"__typename": "StatusContext", "state": "PENDING", "description": description}
    new = {"__typename": "CheckRun", "status": status, "conclusion": conclusion, "startedAt": "2026-12-24T10:01:00Z",
           "detailsUrl": "", "checkSuite": {"workflowRun": None}}
    nodes = [{**old, "context": name} if description else {**new, "name": name} for name in names]
    contexts = {"pageInfo": {"hasNextPage": False}, "nodes": nodes}
    return {"nodes": [{"commit": {"statusCheckRollup": {"contexts": contexts}}}]}


ASKED = {"reviewThreads": thread(f"{HELLO}/7#discussion_r1")}        # agent: answer 1 review comment
CONFLICT = {"mergeable": "CONFLICTING"}                               # agent: conflicts with main
RUNS = {"commits": checks("test", status="IN_PROGRESS", conclusion=None)}
RUNS_LINT = {"commits": checks("lint", status="IN_PROGRESS", conclusion=None)}
RED = {"commits": checks("test", conclusion="FAILURE")}
WAITS = {"reviewDecision": "REVIEW_REQUIRED"}                         # others: waits for a review
DRAFT = {"isDraft": True}                                             # you: a finished draft


@pytest.fixture
def desk(load, world, pr, monkeypatch, capsys):
    """`look()`: the lines of one watcher, [] when it waits on; it is stopped after `wait` seconds. `open`: the user's
    open pull requests, #7 with a thread to answer and #8 a finished draft. `gone`: what became of others; `refused`:
    those about which GitHub gives no answer. `says`: what the other sources answer, an exception when they fail.
    `then`: {seconds of waiting: what happens then}."""
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    world.settings(account='version = 1\n[on]\nparts = ["linear"]\n')
    before = signal.getsignal(signal.SIGUSR1)
    scripts = SimpleNamespace(**{name: load(name) for name in (
        "watch", "my_prs", "store", "items", "reads", "review_queue", "live", "sidebar", "workers", "ship", "quiet",
        "alone", "asked")})
    s = scripts
    d = SimpleNamespace(now=NOW, open=[pr(7, **ASKED), pr(8, **DRAFT)], gone={}, refused=(), down=False, err="",
                        then={}, waited=0, refreshed=[], awake=[], pr=pr, world=world, **vars(scripts),
                        says={"reads": {}, "asks": {}, "live": {}, "rereviews": {}, "workers": {}, "approvals": {},
                              "stalled": [], "start": {}, "sets": [], "refresh": None, "landings": {}, "held": {}})

    def answer(name):
        if isinstance(d.says[name], BaseException):
            raise d.says[name]
        return deepcopy(d.says[name])

    def reads_due(now, awake):
        d.awake.append(awake)
        return answer("reads")

    def refresh(name):
        def run(now):
            assert now == d.now
            d.refreshed.append(name)
            answer("refresh")
        return run

    def search(settings):
        if d.down:
            raise s.ship.Fail("gh is not signed in")
        return deepcopy(d.open)

    def ask_for(urls, fields):
        """Only what it was asked for, as GitHub."""
        if {*urls} & {*d.refused}:
            raise s.ship.Fail("gh is not signed in")
        return {url: d.gone.get(url) and {name: value for name, value in d.gone[url].items() if name in fields}
                for url in urls}

    def save(path, data, really=s.store.save):
        really(path, data)
        os.utime(path, (d.now, d.now))

    def sleep(seconds):
        start, d.now, d.waited = d.waited, d.now + seconds, d.waited + seconds
        for when, what in d.then.items():
            if start < when <= d.waited:
                what()
        if d.waited >= d.until:
            raise Waits

    for module, name, stand_in in (
            (s.reads, "due", reads_due), (s.items, "load", lambda now: answer("asks")),
            (s.items, "asks", lambda state, now: {i: line for i, line in state.items() if i != "state"}),
            (s.live, "due", lambda: answer("live")), (s.live, "refresh", refresh("live")),
            (s.review_queue, "refresh", refresh("reviews")),
            (s.review_queue, "approvals", lambda: answer("approvals")),
            (s.review_queue, "rereviews", lambda: answer("rereviews")), (s.workers, "due", lambda: answer("workers")),
            (s.sidebar, "current",
             lambda now, missed=None: {name: answer(name) for name in ("stalled", "start", "sets")}),
            (s.alone, "landings", lambda prs, mine, now: (answer("landings"), answer("held"))),
            (s.my_prs, "search", search), (s.my_prs, "ask_for", ask_for), (s.store, "save", save),
            (s.watch, "time", SimpleNamespace(time=lambda: d.now, sleep=sleep))):
        monkeypatch.setattr(module, name, stand_in)

    def look(*argv, wait=1):
        d.waited, d.until = 0, wait
        d.says["asks"] = d.says["asks"] and {"state": True, **d.says["asks"]}
        capsys.readouterr()
        try:
            s.watch.main([*argv])
            waits = False
        except Waits:
            waits = True
        finally:
            said = capsys.readouterr()
            d.err = said.err
        assert not (waits and said.out)
        return said.out.splitlines()

    d.look = look
    d.rows = lambda: s.store.load(s.store.WATCH())
    d.row = lambda name="hello#7": d.rows()[name]
    d.reported = lambda: s.store.load(s.store.REPORTED())

    def typed(when=None):
        s.store.save(s.store.LAST_PROMPT(), None)
        os.utime(s.store.LAST_PROMPT(), (when and at(when) or d.now,) * 2)

    def user(text):
        s.store.USER().write_text(text)

    def paused(**until):
        s.store.save(s.store.PAUSES(), {name.replace("hello_", "octocat/hello#"): {"until": end, "note": "", "set": 1}
                                        for name, end in until.items()})

    def listed(**items):
        s.store.save(s.store.ITEMS(), {**s.items.BEFORE, "tickets": {
            key.replace("_", "-"): {"part": "linear", "blocked_by": [], **item} for key, item in items.items()}})
    d.typed, d.user, d.paused, d.listed = typed, user, paused, listed
    yield d
    signal.signal(signal.SIGUSR1, before)
    monkeypatch.undo()
    time.tzset()


# --- the first look, and one with nothing new

def test_one_that_its_text_puts_after_another_waits_when_that_one_does(desk):
    named = [{"url": f"{HELLO}/7", "ref": "hello#7", "live": False}]
    desk.open = [desk.pr(7, **RUNS), {**desk.pr(8), "after": named}]
    desk.look()
    assert desk.store.load(desk.store.WATCH())["hello#8"]["action"] == "ready, but it lands after hello#7"


def test_the_first_look_is_what_the_next_ones_compare_with(desk):
    assert desk.look() == [], "with nothing to compare with it says nothing and waits on"
    assert desk.look("--once") == LOOK


def test_each_look_saves_when_github_was_read_and_since_when_a_step_holds(desk):
    desk.look()
    desk.now += HOUR
    desk.look()
    assert desk.row()["since"] == NOW
    assert desk.store.WATCH().stat().st_mtime == desk.now - desk.watch.POLL
    desk.open[0] = desk.pr(7, **CONFLICT)
    assert desk.look() == [f"hello#7 Say hello: agent: answer 1 review comment -> agent: conflicts with main {HELLO}/7"]
    assert desk.row()["since"] == desk.now


def test_a_row_has_what_the_sidebar_and_the_readers_need(desk):
    desk.world.settings(user='version = 1\n[on]\nparts = ["linear"]\n[repo."octocat/hello"]\n'
                             'approved_by = "label:ok"\n')
    desk.listed(EX_12={"title": "Say hello"})
    desk.open = [desk.pr(7, body="Part of EX-12\n\nFixes EX-13", headRefName="feat/ex-12-x", labels={"ok"},
                         approval=['@mona: "rename it"', '@hubot: "and this"'], **ASKED), desk.pr(8, **DRAFT)]
    desk.look()
    row = desk.row()
    assert (row["who"], row["action"], row["step"]) == ("agent", "answer 1 review comment", "")
    assert (row["tickets"], row["could_tie"], row["branch"]) == (["EX-12"], ["EX-12", "EX-13"], "feat/ex-12-x")
    assert (row["approved"], row["approval"]) == (True, '@mona: "rename it"; @hubot: "and this"')
    assert (row["draft"], row["decision"], row["url"], row["title"]) == (False, None, f"{HELLO}/7", "Say hello")
    assert (desk.row("hello#8")["step"], desk.row("hello#8")["approved"]) == ("draft", False)


def test_a_stacked_one_waits_for_the_one_below_it(desk):
    """hello#9 stands on #8, and that on #7, which still runs."""
    desk.open = [desk.pr(7, **RUNS), desk.pr(8, onto="hello#7"), desk.pr(9, onto="hello#8")]
    desk.look()
    assert [(row["who"], row["step"], row["action"]) for row in (desk.row("hello#8"), desk.row("hello#9"))] == [
        ("others", "", "ready, but it lands after hello#7"), ("others", "", "ready, but it lands after hello#8")]
    desk.open[0] = desk.pr(7)
    desk.look()
    assert {name: desk.row(name)["step"] for name in ("hello#7", "hello#8", "hello#9")} == dict.fromkeys(
        ("hello#7", "hello#8", "hello#9"), "merge")


def test_one_that_may_land_without_asking_is_a_step_of_an_agent(desk):
    desk.look()
    desk.says["landings"] = {f"{HELLO}/8": "green ones of mine may merge"}
    assert desk.look() == [f"hello#8 Say hello: you: a finished draft -> agent: may land without asking {HELLO}/8"]
    assert (desk.row("hello#8")["who"], desk.row("hello#8")["step"]) == ("agent", "draft")


def test_what_the_user_has_to_read_first_stands_beside_it(desk):
    desk.says["held"] = {f"{HELLO}/8": desk.alone.Held("", read='@mona: "Not yet"', finished=True)}
    desk.look()
    assert desk.row("hello#8")["who"] == "you" and desk.row("hello#8")["approval"] == '@mona: "Not yet"'


def test_when_nobody_can_tell_whether_it_may_land_nothing_changes(desk):
    desk.says["landings"] = {f"{HELLO}/8": "green ones of mine may merge"}
    desk.look()
    desk.says["landings"] = OSError("gone")
    assert desk.look() == [] and "could not be told" in desk.err
    assert desk.row("hello#8")["action"] == "may land without asking"


def test_the_links_to_the_threads_are_left_out(desk):
    """They change with every reply, and it is still the same step."""
    desk.look()
    desk.open[0] = desk.pr(7, reviewThreads=thread(f"{HELLO}/7#discussion_r2"))
    assert desk.look("--once") == LOOK


# --- the user's pull requests

def test_one_line_for_each_change_and_only_once(desk):
    desk.listed(EX_12={"title": "Notes"})
    desk.open = [desk.pr(7, **RUNS), desk.pr(8, **WAITS), desk.pr(9, title="Notes", body="Part of EX-12")]
    desk.look()
    desk.gone = {f"{HELLO}/9": {**desk.pr(9, body="Part of EX-12", state="MERGED")}}
    desk.open = [desk.pr(7, **RED), desk.pr(8, **WAITS, **DRAFT), desk.pr(11, **DRAFT)]
    assert desk.look() == [
        f"hello#7 Say hello: others: still running: test -> agent: red: test {HELLO}/7",
        f"hello#8 Say hello: back to draft; others: waits for a review -> you: a finished draft {HELLO}/8",
        f"hello#9 merged (EX-12): Notes {HELLO}/9",
        f"hello#11 opened (draft): you: a finished draft {HELLO}/11"]
    assert [*desk.rows()] == ["hello#7", "hello#8", "hello#11"]
    assert desk.look("--once") == ["nothing new (3 open PRs)"]


def test_a_review_decision_is_told_in_words(desk):
    desk.open = [desk.pr(7, **WAITS)]
    desk.look()
    desk.open = [desk.pr(7, reviewDecision="APPROVED")]
    assert desk.look()[0].startswith(
        "hello#7 Say hello: review: review required -> approved; others: waits for a review -> you: ")
    desk.open = [desk.pr(7, isDraft=True, reviewDecision=None)]
    assert "back to draft; review: approved -> none; " in desk.look()[0]
    desk.open = [desk.pr(7, **WAITS)]
    assert "out of draft; review: none -> review required; " in desk.look()[0]


@pytest.mark.parametrize("old, new, wakes", [
    (RED, RUNS, False), (WAITS, {**WAITS, **RUNS}, False), (RUNS, RUNS_LINT, False),
    ({**WAITS, **RUNS}, WAITS, True), (RUNS, RED, True), ({**WAITS, **ASKED}, WAITS, True), (RUNS, {}, True),
    (WAITS, {**WAITS, "commits": checks("sign-off", description="two of mona's team")}, False),
])
def test_what_needs_no_step_wakes_nobody(desk, old, new, wakes):
    """Checks that start to run, or run on, and another kind of wait on people."""
    desk.world.settings(user='version = 1\n[repo."octocat/hello"]\nowed_by = "sign-off"\n')
    desk.open = [desk.pr(7, **old)]
    desk.look()
    desk.open = [desk.pr(7, **new)]
    assert len(desk.look()) == wakes


@pytest.mark.parametrize("over", [RED, DRAFT])
def test_what_comes_again_once_the_checks_have_run_is_told_again(desk, over):
    """The fix did not help, or a finished draft was changed. That they ran wakes nobody."""
    desk.open = [desk.pr(7, **over)]
    desk.look()
    desk.open = [desk.pr(7, **{**over, **RUNS})]
    assert desk.look() == []
    desk.open = [desk.pr(7, **over)]
    assert len(desk.look()) == 1


@pytest.mark.parametrize("must_run, over, begins", [
    ('["test"]', RUNS, "still running: "), ('["test"]', {"commits": checks("other")}, "has not run yet: "),
    ("[]", {"commits": checks()}, "pushed just now"),
])
def test_the_three_ways_to_say_that_checks_run(desk, must_run, over, begins):
    desk.world.settings(user=f'version = 1\n[repo."octocat/hello"]\nmust_run = {must_run}\n')
    desk.open = [desk.pr(7, pushed=datetime.now(UTC).isoformat(), **over)]
    desk.look()
    assert desk.row()["action"].startswith(begins)
    assert desk.watch.running(desk.row())


def test_while_checks_run_their_wait_keeps_its_start(desk):
    desk.open = [desk.pr(7, **RUNS)]
    desk.look()
    desk.now += HOUR
    desk.open = [desk.pr(7, **RUNS_LINT)]
    desk.look()
    assert (desk.row()["action"], desk.row()["since"]) == ("still running: lint", NOW)


def test_a_step_that_woke_nobody_keeps_its_start_too(desk):
    desk.open = [desk.pr(7, **WAITS)]
    desk.look()
    desk.now += HOUR
    began, desk.open = desk.now, [desk.pr(7, **WAITS, **RUNS)]
    assert desk.look(wait=3 * desk.watch.POLL) == []
    assert desk.row()["since"] == began


def test_while_github_works_out_whether_it_can_merge_its_last_answer_stands(desk):
    desk.open = [desk.pr(7, **CONFLICT)]
    desk.look()
    desk.open = [desk.pr(7, mergeable="UNKNOWN", mergeStateStatus="UNKNOWN")]
    assert desk.look("--once") == ["nothing new (1 open PRs)"]
    assert (desk.row()["who"], desk.row()["action"]) == ("agent", "conflicts with main")
    desk.open.append(desk.pr(8, mergeable="UNKNOWN", mergeStateStatus="UNKNOWN"))
    line, = desk.look()
    assert line.startswith("hello#8 opened (ready): "), "a new one has no last answer"


def test_what_github_does_not_work_out_anew_counts_at_once(desk):
    desk.open = [desk.pr(7)]
    desk.look()
    unknown = {"mergeable": "UNKNOWN", "mergeStateStatus": "UNKNOWN"}
    desk.open = [desk.pr(7, **unknown)]
    assert desk.look("--once") == ["nothing new (1 open PRs)"] and desk.row()["step"] == "merge"
    desk.open = [desk.pr(7, **unknown, **RUNS)]
    desk.look("--once")
    assert desk.row()["step"] == "" and desk.row()["action"].startswith("still running")


def test_two_repos_of_one_name(desk):
    """The name of #7 gets its owner when the other repo comes, and loses it again; neither is news about #7."""
    desk.look()
    desk.open.append(desk.pr(3, "mona/hello", **DRAFT))
    other = "https://github.com/mona/hello/pull/3"
    assert desk.look() == [f"mona/hello#3 opened (draft): you: a finished draft {other}"]
    assert [*desk.rows()] == ["octocat/hello#7", "octocat/hello#8", "mona/hello#3"]
    desk.open.pop()
    assert desk.look() == [f"mona/hello#3 is on the list of open PRs no more: Say hello {other}"]
    assert [*desk.rows()] == ["hello#7", "hello#8"]
    assert desk.look("--once") == LOOK


def test_left_alone_is_only_told_when_it_is_over_and_hidden_never(desk):
    settings = 'version = 1\n[on]\nleave = ["octocat/notes"]\nhide = ["example/app"]\n'
    desk.world.settings(user=settings)
    notes = "https://github.com/octocat/notes/pull/1"
    desk.look()
    desk.open += [desk.pr(1, "octocat/notes", **RUNS), desk.pr(2, "example/app", **RED)]
    assert desk.look("--once") == ["nothing new (3 open PRs)"]
    assert (desk.row("notes#1")["who"], desk.row("notes#1")["step"]) == ("", "")
    assert desk.row("notes#1")["action"] == "left alone, as your settings say (still running: test)"
    desk.open[2] = desk.pr(1, "octocat/notes", **RED, **DRAFT)
    assert desk.look("--once") == ["nothing new (3 open PRs)"]
    desk.world.settings(user="version = 1\n[on]\nhide = [\"example/app\"]\n")
    assert desk.look() == ["notes#1 Say hello: nobody: left alone, as your settings say (red: test) -> agent: red: "
                           f"test {notes}"]
    desk.world.settings(user=settings)
    desk.look()
    del desk.open[2:]
    assert desk.look() == [f"notes#1 is on the list of open PRs no more: Say hello {notes}"]


# --- one that is on the list no more

@pytest.mark.parametrize("over, says, over_items", [
    ({"state": "MERGED"}, "merged", ["EX-12"]),
    ({"state": "CLOSED"}, "closed", []),
    ({"state": "MERGED", "baseRefName": "feat/base"}, "merged into the branch feat/base, not into main", []),
])
def test_what_became_of_it_and_of_its_items(desk, over, says, over_items):
    """Its text may have changed since the last look. Only a merge into the default branch lands what it finishes."""
    desk.look()
    desk.listed(EX_12={"title": "a"}, EX_13={"title": "b"}, EX_14={"title": "c", "blocked_by": ["EX-12"]})
    desk.gone = {f"{HELLO}/8": desk.pr(8, body="Fixes EX-12\nPart of EX-13", **over)}
    desk.open.pop()
    assert desk.look() == [f"hello#8 {says} (EX-12 EX-13): Say hello {HELLO}/8"]
    items = desk.items.read()
    assert items["done"] == over_items
    assert items["tickets"]["EX-14"]["blocked_by"] == ([] if over_items else ["EX-12"])
    assert items["tickets"]["EX-13"].get("rests", False) == (over["state"] == "MERGED")


def test_a_merged_one_names_what_is_still_to_do_after_it(desk):
    desk.look()
    desk.gone = {f"{HELLO}/8": desk.pr(8, body="Then: make seed\n- [x] Then: rest\nThen: tell mona", state="MERGED")}
    desk.open.pop()
    assert desk.look() == [f"hello#8 merged: Say hello; still to do: `make seed`, `tell mona` {HELLO}/8"]


@pytest.fixture
def missing(desk):
    """hello#8, which finishes EX-12, is on the list no more; GitHub shows nothing of it."""
    desk.listed(EX_12={"title": "a"})
    desk.open[1] = desk.pr(8, body="Fixes EX-12")
    desk.look()
    desk.open.pop()
    return desk


def test_one_that_github_shows_no_more_is_said_to_be_gone(missing):
    assert missing.look() == [f"hello#8 is on the list of open PRs no more (EX-12): Say hello {HELLO}/8"]
    assert missing.items.read()["done"] == []


def test_when_github_gives_no_answer_the_next_look_asks_again(missing):
    missing.refused = [f"{HELLO}/8"]
    assert missing.look() == []
    missing.refused, missing.gone = (), {f"{HELLO}/8": missing.pr(8, body="Fixes EX-12", state="MERGED")}
    assert missing.look() == [f"hello#8 merged (EX-12): Say hello {HELLO}/8"]
    assert missing.items.read()["done"] == ["EX-12"]


def test_a_second_time_without_an_answer_it_is_said_to_be_gone(missing):
    missing.refused = [f"{HELLO}/8"]
    assert missing.look() == []
    assert missing.look() == [f"hello#8 is on the list of open PRs no more (EX-12): Say hello {HELLO}/8"]
    assert missing.look("--once") == ["nothing new (1 open PRs)"]


def test_one_that_the_search_missed_once_is_not_told(missing):
    missing.gone = {f"{HELLO}/8": missing.pr(8)}
    assert missing.look("--once") == ["nothing new (1 open PRs)"]
    missing.open.append(missing.pr(8, body="Fixes EX-12"))
    assert missing.look("--once") == LOOK


def test_one_that_is_open_and_off_the_list_twice_is_told_once(missing):
    missing.gone = {f"{HELLO}/8": missing.pr(8, body="Fixes EX-12")}
    assert missing.look("--once") == ["nothing new (1 open PRs)"]
    assert missing.look() == [f"hello#8 is still open, but not on your list any more (EX-12): Say hello {HELLO}/8"]
    assert missing.look("--once") == ["nothing new (1 open PRs)"]


def test_no_agent_is_sent_out_in_the_look_that_missed_one(missing):
    """The sidebar takes its item for free then, and what comes after it."""
    missing.gone = {f"{HELLO}/8": missing.pr(8)}
    missing.says.update(start={"build": [{"key": "EX-12", "title": "a"}]},
                        stalled=[{"key": "EX-12", "title": "a", "what": "finishing", "url": ""}])
    assert missing.look("--once") == ["nothing new (1 open PRs)"]
    assert missing.look()[1:] == ["stalled: EX-12 a: finishing", "start build: EX-12 a"]


def test_a_look_that_missed_one_repeats_no_start(missing):
    missing.open.append(missing.pr(8))
    missing.says["start"] = {"build": [{"key": "EX-14", "title": "c"}]}
    assert missing.look() == ["start build: EX-14 c"]
    missing.gone = {missing.open.pop()["url"]: missing.pr(8)}
    assert missing.look("--once") == ["nothing new (1 open PRs)"]
    missing.open.append(missing.pr(8))
    assert missing.look("--once") == LOOK


def test_a_set_does_not_end_in_the_look_that_missed_one(missing):
    """Its item is done, but this pull request of it is still to land."""
    missing.asked.write({"at": NOW, "name": "notes", "said": "go on", "land": "yes", "items": {"EX-12": {}}})
    missing.gone = {f"{HELLO}/8": missing.pr(8, body="Fixes EX-12")}
    missing.items.done("EX-12")
    assert missing.look("--once") == ["nothing new (1 open PRs)"] and missing.asked.live()
    missing.gone = {f"{HELLO}/8": missing.pr(8, body="Fixes EX-12", state="MERGED")}
    assert missing.look()[1] == 'the set "notes" is over: it is done'


def test_one_without_an_answer_does_not_keep_the_others_from_being_told(missing):
    missing.refused, missing.gone = [f"{HELLO}/8"], {f"{HELLO}/7": missing.pr(7, state="MERGED")}
    missing.open.clear()
    assert missing.look() == [f"hello#7 merged: Say hello {HELLO}/7"]


def test_a_merge_frees_what_it_blocked_before_the_starts_are_read(desk, monkeypatch):
    desk.listed(EX_12={"title": "a"}, EX_14={"title": "c", "blocked_by": ["EX-12"]})
    desk.look()
    desk.gone = {f"{HELLO}/8": desk.pr(8, body="Fixes EX-12", state="MERGED")}
    desk.open.pop()

    def current(now, missed):
        free = [{"key": key, "title": item["title"]} for key, item in desk.items.known().items()
                if key == "EX-14" and not item["blocked_by"]]
        return {"stalled": [], "start": {"build": free if missed is False else []}}
    monkeypatch.setattr(desk.sidebar, "current", current)
    assert desk.look() == [f"hello#8 merged (EX-12): Say hello {HELLO}/8", "start build: EX-14 c"]


# --- pauses and timers

def test_a_pause_hushes_a_pull_request_by_its_name_or_its_item(desk):
    desk.listed(EX_12={"title": "a"})
    desk.open = [desk.pr(7, body="Part of EX-12", **RUNS), desk.pr(8, **RUNS)]
    desk.look()
    desk.open = [desk.pr(7, body="Part of EX-12", **RED), desk.pr(8, **RED)]
    desk.paused(**{"EX-12": NOW + HOUR, "hello_8": NOW + HOUR})
    assert desk.look("--once") == LOOK


def test_a_pause_hushes_on_when_a_second_repo_of_that_name_joins(desk):
    desk.look()
    desk.open.append(desk.pr(3, "mona/hello", **DRAFT))
    desk.look()
    desk.paused(hello_7=NOW + HOUR)
    desk.open[0] = desk.pr(7, **RED)
    assert desk.look("--once") == ["nothing new (3 open PRs)"]


@pytest.mark.parametrize("name", ["EX-12", "hello_7"])
def test_a_pause_hushes_the_worker_of_its_item_until_it_ends(desk, name):
    """Or the main session would tell it to go on."""
    desk.listed(EX_12={"title": "a"})
    desk.open[0] = desk.pr(7, body="Part of EX-12", **RUNS)
    desk.look()
    desk.paused(**{name: NOW + HOUR})
    desk.says["workers"] = {"a": "worker EX-12 failed: tell it to go on", "b": "worker EX-8 returned"}
    assert [desk.look(), desk.look("--once")] == [["worker EX-8 returned"], LOOK]
    desk.paused()
    assert desk.look() == ["worker EX-12 failed: tell it to go on"]


def test_a_pause_that_is_over_hushes_nothing_and_is_asked_about(desk):
    desk.look()
    desk.open[0] = desk.pr(7, **RED)
    desk.paused(hello_7=NOW - MIN, **{"EX-9": NOW - MIN, "EX-10": NOW - HOUR})
    assert desk.look() == [
        f"hello#7 Say hello: agent: answer 1 review comment -> agent: red: test {HELLO}/7",
        "timer due: the pause of EX-10 ended 12-24: resume, extend or clear it",
        "timer due: the pause of EX-9, hello#7 ended 12-24: resume, extend or clear it"]
    assert desk.look("--once") == LOOK


def test_a_pause_of_what_is_over_ends_without_a_word(desk):
    desk.listed(EX_12={"title": "a", "state": "done", "done": True})
    desk.look()
    desk.gone = {f"{HELLO}/8": desk.pr(8, state="MERGED")}
    desk.open.pop()
    desk.paused(hello_8=NOW - MIN, **{"EX-12": NOW - MIN})
    assert desk.look() == [f"hello#8 merged: Say hello {HELLO}/8"]


def test_the_end_of_a_pause_is_asked_about_once_also_when_a_look_misses_its_pull_request(desk):
    desk.look()
    desk.paused(hello_8=NOW - MIN)
    assert desk.look() == ["timer due: the pause of hello#8 ended 12-24: resume, extend or clear it"]
    desk.gone = {f"{HELLO}/8": desk.open.pop()}
    assert desk.look("--once") == ["nothing new (1 open PRs)"]
    desk.open.append(desk.pr(8, **DRAFT))
    assert desk.look("--once") == LOOK


def test_what_changed_during_a_pause_is_told_when_the_user_ends_it_early(desk):
    """Other lines were told meanwhile, and a look that found nothing new."""
    desk.look()
    desk.open[0] = desk.pr(7, **RED)
    desk.paused(hello_7=NOW + HOUR)
    desk.says["live"] = {"x": "live: hello#6 a fix"}
    assert [desk.look(), desk.look("--once")] == [["live: hello#6 a fix"], LOOK]
    desk.paused()
    assert desk.look() == [f"hello#7 Say hello: agent: answer 1 review comment -> agent: red: test {HELLO}/7"]


def test_a_paused_one_that_merged_is_told(desk):
    desk.look()
    desk.paused(hello_8=NOW + HOUR)
    desk.gone = {f"{HELLO}/8": desk.pr(8, state="MERGED")}
    desk.open.pop()
    assert desk.look() == [f"hello#8 merged: Say hello {HELLO}/8"]


def test_while_everything_is_paused_only_what_ended_and_the_users_timers_are_told(desk):
    desk.look()
    desk.store.save(desk.store.PAUSE_ALL(), {"set": NOW})
    desk.store.save(desk.store.PAUSES(), {"EX-9": {"until": NOW - MIN, "note": ""}})
    desk.user("## Timers\n\n- 2026-12-24T09:00Z call the dentist\n")
    desk.says.update(start={"build": [{"key": "EX-1", "title": "Say more"}]}, workers={"w": "worker EX-2 returned"},
                     live={"x": "live: hello#6 a fix"}, reads={"said a": "reply from hubot"})
    desk.gone = {f"{HELLO}/8": desk.pr(8, state="MERGED")}
    desk.open = [desk.pr(7, **RED)]
    assert desk.look() == [f"hello#8 merged: Say hello {HELLO}/8", "timer due: 2026-12-24T09:00Z call the dentist"]
    assert desk.look("--once") == ["nothing new (1 open PRs)"]


def test_what_waited_for_the_end_of_that_pause_is_told_then_and_what_nobody_did_before_it_again(desk):
    desk.look()
    desk.says.update(start={"build": [{"key": "EX-1", "title": "Say more"}]}, workers={"w": "worker EX-2 returned"})
    assert desk.look() == ["start build: EX-1 Say more", "worker EX-2 returned"]
    desk.store.save(desk.store.PAUSE_ALL(), {"set": NOW})
    desk.open[0] = desk.pr(7, **RED)
    assert desk.look() == []
    desk.store.PAUSE_ALL().unlink()
    assert desk.look() == [f"hello#7 Say hello: agent: answer 1 review comment -> agent: red: test {HELLO}/7",
                           "start build: EX-1 Say more", "worker EX-2 returned"]


def test_a_timer_is_told_once_when_its_time_has_come(desk):
    desk.listed(EX_12={"title": "a"})
    desk.look()
    desk.user("## Timers\n\n- 2026-12-24T15:30Z EX-12 the soak ends\n- 2026-12-24T18:00Z EX-12 not yet\n"
              "- 2026-12-24 ring mona\n- 2026-12-31 Friday\n- someday\n")
    assert desk.look() == ["timer due: 2026-12-24T15:30Z EX-12 the soak ends", "timer due: 2026-12-24 ring mona"]
    assert desk.look("--once") == LOOK


def test_a_timer_that_passed_while_nobody_watched_is_told_however_late(desk):
    desk.look()
    desk.user("## Timers\n\n- 2026-12-19T09:00Z EX-12 look at the numbers\n- 2026-12-20 ring mona\n")
    assert desk.look() == ["timer due: 2026-12-19T09:00Z EX-12 look at the numbers", "timer due: 2026-12-20 ring mona"]
    assert desk.look("--once") == LOOK


# --- the other sources

def test_every_source_is_heard_once_and_in_this_order(desk):
    desk.look()
    desk.says.update(
        reads={"said a": "reply about hello#7, in slack: hubot"},
        asks={"suggest EX-4": "Suggest: EX-4", "suggest EX-6": "", "unclear EX-3": "Unclear: EX-3, EX-5",
              "unclear EX-5": "Unclear: EX-3, EX-5"},
        stalled=[{"key": "hello#7", "title": "Say hello", "what": "red: test", "url": f"{HELLO}/7"},
                 {"key": "EX-7", "title": "seven", "what": "building", "url": ""}],
        start={"build": [{"key": "EX-1", "title": "one"}], "groom": [{"key": "EX-3", "title": "three"}]},
        live={"hello#6": "live: hello#6 a fix"}, approvals={"x": "approved by the user: notes#4"},
        rereviews={"x h2": "pushed since the user's review: notes#5"},
        workers={"EX-12 1": "worker EX-12 returned", "EX-8 1": ""})
    assert desk.look() == [
        "reply about hello#7, in slack: hubot", "Suggest: EX-4", "Unclear: EX-3, EX-5",
        f"stalled: hello#7 Say hello: red: test {HELLO}/7", "stalled: EX-7 seven: building",
        "start build: EX-1 one", "start groom: EX-3 three", "live: hello#6 a fix", "approved by the user: notes#4",
        "pushed since the user's review: notes#5", "worker EX-12 returned"]
    assert desk.look("--once") == LOOK
    desk.says["rereviews"] = {"x h3": "pushed since the user's review: notes#5"}
    assert desk.look() == ["pushed since the user's review: notes#5"], "the next push"


def test_what_is_over_and_comes_again_is_told_again(desk):
    desk.look()
    for _ in range(2):
        desk.says["start"] = {"build": [{"key": "EX-1", "title": "one"}]}
        assert desk.look() == ["start build: EX-1 one"]
        desk.says["start"] = {}
        desk.typed()
        assert desk.look("--once") == LOOK


def test_an_approval_is_told_once_to_each_session(desk, monkeypatch):
    """Until it is passed on, which may wait for the user's yes."""
    desk.look()
    desk.says["approvals"] = {"x": "approved by the user: notes#5"}
    assert [desk.look(), desk.look("--once")] == [["approved by the user: notes#5"], LOOK]
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "another")
    assert [desk.look(), desk.look("--once")] == [["approved by the user: notes#5"], LOOK]


@pytest.mark.parametrize("name", ["reads", "asks", "stalled", "live", "approvals", "rereviews"])
def test_a_source_that_fails_stops_nothing_and_repeats_nothing(desk, name):
    said = {"stalled": [{"key": "hello#7", "title": "t", "what": "w", "url": ""}]}.get(name, {"x": "a line"})
    desk.says[name] = said
    desk.look()
    desk.says[name] = ValueError("half a file") if name != "asks" else None   # None: the last read is too old to tell
    desk.open[0] = desk.pr(7, **CONFLICT)
    assert len(desk.look()) == 1, "the change of the pull request"
    assert desk.err == ("" if name == "asks" else f"watch: {'owed' if name == 'stalled' else name} failed: "
                        "ValueError('half a file')\n")
    desk.says[name] = said
    assert desk.look("--once") == LOOK


def test_workers_that_cannot_be_read_are_said(desk):
    """Nothing else would say that one returned."""
    desk.look()
    desk.says["workers"] = {"EX-12 1": "worker EX-12 returned"}
    desk.look()
    good, desk.says["workers"] = desk.says["workers"], desk.ship.Fail("no daemon")
    assert desk.look() == ["workers failing: no daemon"]
    assert desk.look("--once") == LOOK
    desk.says["workers"] = good
    assert desk.look("--once") == LOOK, "that it returned was said before"


def test_a_look_at_reviews_or_deploys_that_fails_stops_nothing(desk):
    desk.look()
    desk.says["refresh"] = KeyError("prs")
    desk.open[0] = desk.pr(7, **CONFLICT)
    assert len(desk.look()) == 1
    assert desk.err == ("watch: the reviews could not be looked at: KeyError('prs')\n"
                        "watch: what runs could not be looked at: KeyError('prs')\n")


def test_reviews_and_deploys_are_looked_at_each_time(desk):
    desk.look(wait=2 * desk.watch.POLL)
    assert desk.refreshed == ["reviews", "live"] * 2


# --- since when somebody has had to read the trackers

def test_a_session_gets_its_time_to_read(desk, monkeypatch):
    desk.look(wait=2 * desk.watch.POLL)
    assert desk.awake == [NOW, NOW], "from its first look"
    desk.look()
    assert desk.awake[-1] == NOW, "its next watcher goes on"
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "another")
    desk.look()
    assert desk.awake[-1] == desk.now - desk.watch.POLL, "a new session has read nothing yet"
    start, desk.now = desk.now, desk.now + 20 * MIN
    desk.look()
    assert desk.awake[-1] == start + 20 * MIN, "nor has one that was closed for a while"


def test_what_is_still_to_be_done_is_said_again_to_whoever_may_not_have_heard_it(desk, monkeypatch):
    """The session it was said to may be gone, or a usage limit refused the turn."""
    lines = ["start build: EX-1 one", "worker EX-2 returned"]
    desk.look()
    desk.says.update(start={"build": [{"key": "EX-1", "title": "one"}]}, workers={"EX-2 1": lines[1]},
                     reads={"said a": "reply from hubot"})
    assert desk.look() == ["reply from hubot", *lines]
    assert desk.look() == [], "its next watcher does not repeat it"
    desk.now += 20 * MIN
    assert desk.look() == lines
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "another")
    assert desk.look() == lines


def test_the_next_watcher_knows_since_when_it_was_quiet(night):
    """One that dies in quiet mode says nothing, so nothing else would save it."""
    for now in ("2026-12-18T03:00", "2026-12-18T03:05"):   # restarted: less than AWAY apart, and still nobody reads
        night.now = at(now)
        night.look()
        assert night.awake[-1] == at(now)
    night.now = at("2026-12-18T03:07")
    night.typed()
    assert night.look() == ["morning"]
    assert night.awake[-1] == at("2026-12-18T03:05")


def test_the_computer_slept(desk):
    desk.look()
    desk.then = {desk.watch.POLL: lambda: setattr(desk, "now", desk.now + 2 * HOUR)}
    desk.look(wait=2 * desk.watch.POLL)
    assert desk.awake[-1] == NOW + 2 * desk.watch.POLL + 2 * HOUR


# --- quiet mode

@pytest.fixture
def night(desk):
    """23:00 on a Thursday, two hours after the last prompt; the last look was at 22:40."""
    desk.now = at("2026-12-17T21:00")
    desk.typed()
    desk.look()
    desk.now = at("2026-12-17T21:59")
    desk.look()
    desk.now = at("2026-12-17T23:00")
    desk.refreshed.clear()
    return desk


def test_at_night_only_what_cannot_wait_wakes(night):
    night.open[1] = night.pr(8)
    night.paused(**{"EX-9": at("2026-12-17T20:00")})
    night.says.update(reads={"said a": "reply from hubot"}, approvals={"x": "approved by the user: notes#5"})
    assert night.look(wait=900) == []
    assert (night.now, night.awake[-2:]) == (at("2026-12-17T23:15"), [at("2026-12-17T21:59"), at("2026-12-17T23:00")])
    assert night.refreshed == []
    assert night.reported()["prs"]["hello#8"]["draft"] is True, "what is held is still to be told"

    night.says["workers"] = {"EX-12 1": "worker EX-12 returned"}
    assert night.look() == ["worker EX-12 returned"]
    night.says["workers"] = {"EX-12 1": ""}   # its report was read
    night.user("## Timers\n\n- 2026-12-17T23:10Z EX-12 the soak ends\n")
    assert night.look() == ["timer due: 2026-12-17T23:10Z EX-12 the soak ends"]
    night.open[0] = night.pr(7, **CONFLICT)
    assert night.look() == [f"hello#7 Say hello: agent: answer 1 review comment -> agent: conflicts with main "
                            f"{HELLO}/7"]
    night.open[0] = night.pr(7, reviewDecision="CHANGES_REQUESTED", **CONFLICT)
    assert night.look() == [f"hello#7 Say hello: review: none -> changes requested {HELLO}/7"]
    night.gone = {f"{HELLO}/7": night.pr(7, state="MERGED")}
    del night.open[0]
    night.open.append(night.pr(9))
    assert night.look() == [f"hello#7 merged: Say hello {HELLO}/7"]
    assert night.look() == [], "the draft, the new one, the pause, the reply and the approval still wait"

    night.now = at("2026-12-18T07:55")
    assert night.look() == [], "no digest before eight"
    night.now = at("2026-12-18T08:05")
    lines = night.look()
    assert lines[0] == "morning"
    assert [line.split(":")[0] for line in lines[1:]] == [
        "hello#8 Say hello", "hello#9 opened (ready)", "timer due", "reply from hubot", "approved by the user"]
    night.now = at("2026-12-18T08:20")
    assert night.look() == [], "once a day"
    assert night.awake[-1] == at("2026-12-18T08:20"), "nobody reads while it is quiet"


@pytest.fixture
def busy(night):
    """The same night, in which a set of EX-1 and EX-2 goes on. hello#8 is EX-1's."""
    night.listed(EX_1={"title": "Say hello", "done": False}, EX_2={"title": "Say more", "done": False})
    night.asked.write({"at": NOW, "name": "notes", "said": "go", "land": "yes", "items": {"EX-1": {}, "EX-2": {}}})
    night.open[1] = night.pr(8, body="Part of EX-1", **DRAFT)
    night.look()
    night.awake.clear()
    return night


def finish(busy):
    """Both items of the set are done, and no open pull request is theirs, which a look has seen."""
    busy.listed(EX_1={"title": "", "done": True}, EX_2={"title": "", "done": True})
    busy.open[1] = busy.pr(8, **DRAFT)
    busy.look()
    busy.awake.clear()


def builds(key, **more):
    return {"build": [{"key": key, "title": "Say more", **more}]}


def test_while_a_set_goes_on_the_night_is_looked_after_like_the_day(busy):
    assert busy.look(wait=15 * MIN) == [] and len(busy.awake) == 3, "it looks every five minutes"
    assert len({*busy.awake}) == 1, "the trackers are read all the time, so nobody slept"
    assert busy.refreshed == [], "reviews and deploys can wait"


def test_one_look_ends_also_at_night_while_a_set_goes_on(busy):
    """The main session looks once after each merge, before it starts the watcher again."""
    assert busy.look("--once") == ["nothing new (2 open PRs)"]


def test_at_night_the_items_of_a_set_start_and_what_stalls_of_it_is_said(busy):
    busy.says["start"] = builds("EX-2", set="notes")
    assert busy.look() == ["start build: EX-2 Say more"]
    busy.says["stalled"] = [{"key": "EX-1", "title": "Say hello", "what": "building", "url": "", "set": "notes"},
                            {"key": "EX-9", "title": "Sing", "what": "building", "url": ""}]
    assert busy.look() == ["stalled: EX-1 Say hello: building"]


def test_every_step_of_its_pull_requests_is_said_and_what_may_land_too(busy):
    busy.open[1] = busy.pr(8, body="Part of EX-1")
    assert busy.look()[0].startswith("hello#8 Say hello: out of draft; you: a finished draft -> you: ")
    busy.says["landings"] = {f"{HELLO}/7": "a rule", f"{HELLO}/8": "the set"}
    assert [line.partition(" -> ")[2] for line in busy.look()] == [
        f"agent: may land without asking {HELLO}/7", f"agent: may land without asking {HELLO}/8"]


def test_one_that_may_land_and_that_nobody_lands_is_said_again_at_night(busy):
    busy.says["stalled"] = [{"key": "hello#7", "title": "", "what": "may land without asking", "url": ""}]
    assert busy.look() == ["stalled: hello#7 : may land without asking"]


def test_nothing_else_wakes_for_a_set(busy):
    busy.open[0] = busy.pr(7)
    busy.says.update(reads={"said a": "reply from hubot"}, asks={"groom": "Groom the backlog"},
                     approvals={"notes#5": "approved by the user: notes#5"}, start=builds("EX-9"))
    assert busy.look() == []
    busy.now = at("2026-12-18T08:05")
    assert [line.split(":")[0] for line in busy.look()] == [
        "morning", "hello#7 Say hello", "reply from hubot", "Groom the backlog", "start build",
        "approved by the user"]


def test_the_morning_waits_for_the_end_of_a_pause_of_everything(busy):
    busy.store.save(busy.store.PAUSE_ALL(), {"set": busy.now})
    busy.says["reads"] = {"said a": "reply from hubot"}
    busy.now = at("2026-12-18T08:05")
    assert busy.look() == []
    busy.store.PAUSE_ALL().unlink()
    assert busy.look()[0] == "morning"


def pause(busy):
    busy.paused(**{"EX-1": at("2026-12-20T08:00"), "EX-2": at("2026-12-20T08:00")})


@pytest.mark.parametrize("over", [pause, finish])
def test_a_set_that_is_paused_or_done_leaves_the_night_quiet(busy, over):
    over(busy)
    busy.says["landings"] = {f"{HELLO}/7": "a rule"}
    assert busy.look(wait=15 * MIN) == [] and len(busy.awake) == 1


def test_the_morning_begins_with_how_far_each_set_is(busy):
    busy.says["sets"] = [{"key": "notes", "what": "1 of 2 done · on you: EX-2"}]
    busy.now = at("2026-12-18T08:05")
    assert busy.look() == ["morning", "set notes: 1 of 2 done · on you: EX-2"]


def test_a_set_that_is_over_is_said_once_and_not_in_the_night(busy):
    finish(busy)
    assert busy.look() == [] and busy.asked.live() == []
    busy.now = at("2026-12-18T08:05")
    assert busy.look() == ["morning", 'the set "notes" is over: all 2 items are done']
    busy.now += HOUR
    assert busy.look() == []


def test_one_opened_at_night_wakes_once_its_checks_fail(night):
    night.open.append(night.pr(9, **DRAFT, **RUNS))
    assert night.look() == [], "held for the morning"
    night.open[-1] = night.pr(9, **DRAFT, **RED)
    assert night.look() == [f"hello#9 opened (draft): agent: red: test {HELLO}/9"]
    assert night.look() == []


def test_one_opened_and_merged_at_night_is_told_and_lands_its_item(night):
    night.listed(EX_12={"title": "a"})
    night.open.append(night.pr(9, body="Fixes EX-12"))
    assert night.look() == [], "held for the morning"
    night.gone = {f"{HELLO}/9": {**night.open.pop(), "state": "MERGED"}}
    assert night.look() == [f"hello#9 merged (EX-12): Say hello {HELLO}/9"]
    assert night.items.read()["done"] == ["EX-12"]


def test_what_was_opened_at_night_is_not_gone_when_a_look_fails(night):
    night.open.append(night.pr(9))
    night.look()
    night.down = True
    assert night.look() == []


def test_after_the_digest_a_prompt_brings_what_was_held_since(night):
    night.now = at("2026-12-18T08:05")
    assert night.look() == ["morning"]
    night.open[1] = night.pr(8, **RUNS, **DRAFT)
    night.now = at("2026-12-18T08:35")
    assert night.look() == []
    night.open[1] = night.pr(8, **WAITS)
    night.typed("2026-12-18T08:40")
    night.now = at("2026-12-18T08:45")
    lines = night.look()
    assert len(lines) == 1 and lines[0].startswith("hello#8 "), "at once, and no second digest"


def test_a_prompt_ends_the_quiet_wait_with_the_digest(night):
    """On a weekend, too."""
    night.now = at("2026-12-19T12:00")
    night.open[1] = night.pr(8)
    night.says["approvals"] = {"x": "approved by the user: notes#5"}
    night.then = {4 * MIN: night.typed}
    lines = night.look(wait=900)
    assert (lines[0], lines[1][:8], lines[2:]) == ("morning", "hello#8 ", ["approved by the user: notes#5"])
    assert night.now == at("2026-12-19T12:04")
    assert night.look() == []


# --- nothing is lost when it dies or GitHub does

def test_a_watcher_that_dies_before_it_speaks_leaves_the_change_to_the_next(desk):
    desk.look()
    desk.open[0] = desk.pr(7, **CONFLICT)
    desk.says["refresh"] = Dies()
    with pytest.raises(Dies):
        desk.look()
    assert desk.row()["action"] == "conflicts with main", "its look was saved"
    desk.says["refresh"] = None
    assert len(desk.look()) == 1
    assert desk.look("--once") == LOOK


def test_one_that_dies_in_its_first_look_leaves_that_look(desk):
    desk.says["refresh"] = Dies()
    with pytest.raises(Dies):
        desk.look()
    desk.says["refresh"] = None
    desk.open[0] = desk.pr(7, **CONFLICT)
    assert len(desk.look()) == 1


def test_the_first_good_look_counts_when_the_one_before_failed(desk):
    def change():
        desk.open[0], desk.says["refresh"] = desk.pr(7, **CONFLICT), Dies()
    desk.down, desk.then = True, {desk.watch.POLL: lambda: setattr(desk, "down", False), 2 * desk.watch.POLL: change}
    with pytest.raises(Dies):
        desk.look(wait=HOUR)
    desk.says["refresh"], desk.then = None, {}
    assert len(desk.look()) == 1


def test_three_failures_in_a_row_end_it(desk):
    desk.look()
    desk.down = True
    with pytest.raises(desk.ship.Fail, match="your open pull requests could not be read: gh is not signed in"):
        desk.look(wait=HOUR)
    assert desk.waited == 2 * desk.watch.POLL
    desk.then = {desk.watch.POLL: lambda: setattr(desk, "down", False),
                 2 * desk.watch.POLL: lambda: setattr(desk, "down", True)}
    assert desk.look(wait=4 * desk.watch.POLL) == [], "two, a good one, and two more"
    with pytest.raises(desk.ship.Fail):
        desk.look("--once")


def test_a_look_that_failed_is_no_empty_list(desk):
    """Else the next look would tell every pull request as opened."""
    desk.look()
    desk.down, desk.says["live"] = True, {"x": "live: hello#6 a fix"}
    assert desk.look() == ["live: hello#6 a fix"]
    assert [*desk.reported()["prs"]] == ["hello#7", "hello#8"]
    for file in (desk.store.WATCH(), desk.store.REPORTED()):
        file.unlink()
    assert desk.look() == ["live: hello#6 a fix"]
    desk.down = False
    assert desk.look() == [], "the first good look is the one to compare with"
    assert desk.look("--once") == LOOK


# --- one watcher, of the newest version, as long as its session is there

def test_it_hands_over_to_the_newest_version(desk, monkeypatch):
    cache = desk.world.tmp / "cache"
    for version in ("0.2.0", "0.10.0", "0.9.0", "0.11.0", "next"):
        (cache / version / "scripts").mkdir(parents=True)
        if version != "0.11.0":   # half installed
            (cache / version / "bin").mkdir()
            (cache / version / "bin" / "software-factory").touch()
    ran = []
    monkeypatch.setattr(desk.watch.os, "execv", lambda *argv: ran.append(argv) or sys.exit(0))
    for version, newer in (("0.2.0", True), ("0.10.0", False), ("next", False)):
        ran.clear()
        monkeypatch.setattr(desk.watch, "__file__", str(cache / version / "scripts" / "watch.py"))
        try:
            desk.look("--once")
        except SystemExit:
            pass
        command = str(cache.resolve() / "0.10.0" / "bin" / "software-factory")
        assert ran == ([(sys.executable, [sys.executable, command, "watch", "--once"])] if newer else [])


def test_the_new_version_knows_what_holds_no_more(desk, monkeypatch):
    """Else a row that comes back would never be said again."""
    desk.look()
    desk.says["start"] = {"build": [{"key": "EX-1", "title": "one"}]}
    assert desk.look() == ["start build: EX-1 one"]
    desk.says["start"] = {}
    desk.then = {desk.watch.POLL: lambda: monkeypatch.setattr(desk.watch, "newest", lambda: "the new one")}
    monkeypatch.setattr(desk.watch.os, "execv", lambda *argv: sys.exit(0))
    with pytest.raises(SystemExit):
        desk.look(wait=HOUR)
    assert desk.reported()["timers"] == []


@pytest.fixture
def start(world):
    """start("--once"): a real watcher in a process of its own, against the fake gh, with every source as it is."""
    scripts = os.path.join(os.path.dirname(os.path.dirname(__file__)), "scripts")
    program = ("import sys; sys.path.insert(0, sys.argv.pop(1)); import watch\n"
               "watch.POLL = 0.2; watch.main(sys.argv[1:])")
    running = []

    def run(*argv, **env):
        one = subprocess.Popen([sys.executable, "-c", program, scripts, *argv], text=True, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, env={**os.environ, **env})
        running.append(one)
        return one
    run.program, run.scripts = program, scripts
    yield run
    for one in running:
        if one.poll() is None:
            one.kill()
        one.communicate()


def until(what, seconds=20):
    end = time.time() + seconds
    while not (found := what()):
        assert time.time() < end, "it did not happen"
        time.sleep(0.05)
    return found


@pytest.fixture
def github(world, node, monkeypatch):
    """The fake gh knows one open pull request, `claude` lists no worker, and switchboard no other session."""
    world.answers([{"data": {"search": {"pageInfo": {"hasNextPage": False}, "nodes": [node(7)]}}}], "search(")
    claude = world.tmp / "bin" / "claude"
    claude.write_text("#!/bin/sh\necho '[]'\n")
    claude.chmod(0o755)
    monkeypatch.setenv("PATH", f"{claude.parent}:{os.environ['PATH']}")
    monkeypatch.setenv("SWITCHBOARD_HOME", str(world.tmp))
    with closing(sqlite3.connect(world.tmp / "switchboard.db")) as db:
        db.executescript("""CREATE TABLE sessions (id, name, pid, last_seen, ended_at, branch, doing);
                            CREATE TABLE leases (resource, holder, holder_name, purpose, since, expires);""")
    return world


def test_with_every_source_as_it_is(github, start):
    """No other script has a stand-in, so this fails when one of them changes what watch.py calls."""
    assert start("--once").communicate(timeout=30) == ("nothing new (1 open PRs)\n", "")
    row = json.loads((github.state / "watch-state.json").read_text())["hello#7"]
    assert (row["who"], row["url"]) == ("you", f"{HELLO}/7")


def test_a_second_watcher_replaces_the_first(github, start):
    lock = github.state / "watch-state.lock"
    first = start(CLAUDE_CODE_SESSION_ID="one")
    until(lambda: (github.state / "watch-state-reported.json").exists())
    assert lock.read_text() == f"{first.pid}\none", "reads.py reads in the session that it names"
    second = start("--once", CLAUDE_CODE_SESSION_ID="two")
    assert second.communicate(timeout=30)[0] == "nothing new (1 open PRs)\n"
    assert first.communicate(timeout=30)[0] == ("watch: replaced by a newer watcher; this one ends (do not start it "
                                                "again)\n")
    assert first.returncode == 0
    assert lock.read_text() == f"{second.pid}\ntwo"


def test_the_first_ends_at_once_also_while_github_is_slow(github, start):
    github.gh.write_text(github.gh.read_text().replace("for a in", "import time; time.sleep(12)\nfor a in"))
    first = start(CLAUDE_CODE_SESSION_ID="one")
    until(github.asked)
    start(CLAUDE_CODE_SESSION_ID="two")
    assert first.communicate(timeout=8)[0].startswith("watch: replaced by a newer watcher")


def test_a_watcher_whose_session_is_gone_ends(github, start):
    shell = f'"$@" >/dev/null 2>"{github.tmp}/err" & echo $!; sleep 1'
    pid = int(subprocess.run(["sh", "-c", shell, "_", sys.executable, "-c", start.program, start.scripts], text=True,
                             capture_output=True, timeout=30).stdout)

    def ended():
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
    until(ended)
    assert "its session is gone" in (github.tmp / "err").read_text()
