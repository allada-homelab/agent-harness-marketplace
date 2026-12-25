"""rows.py: which section a PR stands in, what its row says, the text the user reads, and the saved list `yes` answers.

The neighbours are stand-ins. A test says what they answer for a PR through keys of that PR that start with `_`."""
import os
import sys
import time
from collections import namedtuple
from types import SimpleNamespace

import pytest

Action = namedtuple("Action", "who action step", defaults=("",))
Mistake = namedtuple("Mistake", "text repos lands", defaults=[False])
MERGE = Action("you", "could merge now", "merge")
DRAFT = Action("you", "a finished draft", "draft")
RED = Action("agent", "red: test")
RUNNING = Action("others", "still running: test")
LONG_AGO = "2026-12-10T10:00:00Z"


@pytest.fixture
def settings():
    return SimpleNamespace(mistakes=(), facts={}, wrong_facts=[], wrong_parts=[])


@pytest.fixture
def rows(load, world, settings, monkeypatch):
    def facts_of(repo, mine, marker=None):
        return {"deploys": {}, "review": "off", "wrong": [], **mine.facts.get(repo, {})}

    neighbours = {
        "my_prs": SimpleNamespace(next_action=lambda pr, facts: pr.get("_action", MERGE)),
        "facts": SimpleNamespace(of=facts_of),
        "tools": SimpleNamespace(no_review=lambda pr, facts: pr.get("_no_review", False)),
        "parts": SimpleNamespace(mistakes=lambda mine: [*mine.mistakes, *mine.wrong_facts, *mine.wrong_parts]),
        "pauses": SimpleNamespace(everything=lambda: "", set_aside=lambda prs, now: {
            pr["url"]: [(pr["_aside"], "")] for pr in prs if "_aside" in pr}),
        "sets": SimpleNamespace(brings=lambda pr, prs: pr.get("_brings", []),
                                busy=lambda prs, open_sessions, now: {pr["url"]: pr.get("_at_work", "") for pr in prs},
                                left_alone=lambda pr, mine: pr.get("_left", False),
                                hidden=lambda pr, mine: pr.get("_hidden", False)),
    }
    for name, module in neighbours.items():
        monkeypatch.setitem(sys.modules, name, module)
    return load("rows")


@pytest.fixture
def build(rows, settings, world):
    return lambda *prs, **how: rows.build(list(prs), settings, {}, world.now, **how)


@pytest.fixture
def text(rows, settings, world, build, monkeypatch):
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    yield lambda *prs, **how: rows.text(build(*prs, **how), settings, world.now)
    monkeypatch.undo()
    time.tzset()


@pytest.fixture
def saved(rows, build, world):
    """The PRs of a list as `yes` reads them, by name."""
    def read(*prs):
        rows.save(build(*prs))
        return {p["ref"]: p for r in rows.shown() for p in r["prs"]}
    return read


@pytest.fixture
def to_know(rows, build):
    """The last cell of each line."""
    return lambda *prs: [line.rpartition(" | ")[2].removesuffix(" |") for row in build(*prs) for line in rows.lines(row)]


def refs(found):
    return [[p["ref"] for p in r.prs] for r in found]


# Sections and numbers

@pytest.mark.parametrize("section, of_the_pr", [
    ("merge", {"_action": MERGE}),
    ("drafts", {"_action": DRAFT, "isDraft": True}),
    ("you", {"_action": Action("you", "approved and green: apply, then merge")}),
    ("you", {"_action": Action("you", "read the failed plan: plan/app"), "isDraft": True}),
    ("fix", {"_action": RED}),
    ("waits", {"_action": RUNNING}),
    ("left", {"_action": MERGE, "_left": True}),
])
def test_the_next_action_decides_the_section(build, pr, section, of_the_pr):
    assert [r.section for r in build(pr(**of_the_pr))] == [section]


def test_numbers_run_through_the_whole_list(build, pr):
    found = build(pr(1, _left=True), pr(2, _action=RUNNING), pr(3, _action=RED), pr(4, _action=DRAFT), pr(5), pr(6))
    assert [(r.n, r.section) for r in found] == [
        (1, "merge"), (2, "merge"), (3, "drafts"), (4, "fix"), (5, "waits"), (6, "left")]


def test_a_left_alone_pr_that_could_merge_stands_before_the_others(build, pr):
    assert refs(build(pr(1, _left=True, _action=RED), pr(2, _left=True))) == [["hello#2"], ["hello#1"]]


def test_a_merge_with_marks_stands_after_those_without_then_by_repo_and_number(build, pr):
    found = build(pr(3, _at_work="busy"), pr(10), pr(9), pr(20, "octocat/app"), pr(1, "example/notes"))
    assert refs(found) == [["app#20"], ["hello#9"], ["hello#10"], ["notes#1"], ["hello#3"]]


def test_a_stacked_merge_stands_after_the_one_below_it(build, pr):
    found = build(pr(3, onto="hello#5"), pr(4, _brings=["hello#6"]), pr(5, _at_work="busy"), pr(6, _at_work="busy"))
    assert refs(found) == [["hello#5"], ["hello#3"], ["hello#6"], ["hello#4"]]


def test_a_stacked_merge_waits_when_the_one_below_it_does(build, to_know, pr):
    """hello#9 aims at hello#8, which aims at hello#7: with that one red, neither can go."""
    stack = pr(7, _action=RED), pr(8, onto="hello#7", baseRefName="feat/7"), pr(9, onto="hello#8", baseRefName="feat/8")
    assert [(row.section, row.prs[0]["ref"]) for row in build(*stack)] == [
        ("fix", "hello#7"), ("waits", "hello#8"), ("waits", "hello#9")]
    assert to_know(*stack)[1:] == ["ready, but not the one before it · lands after hello#7",
                                   "ready, but not the one before it · lands after hello#8"]


def test_a_stacked_merge_stands_after_the_one_below_it_inside_a_shared_row(build, pr):
    found = build(pr(5, session="s", onto="hello#6"), pr(6, session="s", _at_work="busy"))
    assert refs(found) == [["hello#6", "hello#5"]]


@pytest.fixture
def after(pr):
    """after("hello#3"): hello#2, whose text says that it lands after this one."""
    return lambda ref, **over: pr(2, after=[{"url": "", "ref": ref, "live": False}], **over)


def test_one_that_lands_after_another_stands_after_it(build, to_know, pr, after):
    prs = pr(1), after("notes#3"), pr(3, "octocat/notes")
    assert refs(build(*prs)) == [["hello#1"], ["notes#3"], ["hello#2"]]
    assert to_know(*prs) == ["", "", "lands after notes#3"]


@pytest.mark.parametrize("other", [{"_action": RED}, {"_action": DRAFT}, {"_left": True}, {"_hidden": True}])
def test_one_that_lands_after_another_waits_when_that_one_is_not_ready(build, to_know, pr, after, other):
    [row] = [row for row in build(after("hello#3"), pr(3, **other)) if row.prs[0]["ref"] == "hello#2"]
    assert (row.section, row.prs[0]["say"]) == ("waits", ["ready, but not the one before it"])


def test_two_that_wait_for_each_other_are_both_listed(build, pr, after):
    third = pr(3, after=[{"url": "", "ref": "hello#2", "live": False}])
    assert refs(build(after("hello#3"), third)) == [["hello#2"], ["hello#3"]]


@pytest.mark.parametrize("action, said", [
    (Action("others", "lands once notes#3 runs"), "lands once notes#3 runs"),
    (RED, "red: test · lands once notes#3 runs")])
def test_one_that_has_to_run_first_is_named_once_wherever_the_pr_stands(to_know, pr, action, said):
    assert to_know(pr(_action=action, after=[{"url": "", "ref": "notes#3", "live": True}])) == [said]


def test_two_prs_that_bring_each_other_are_both_listed(build, pr):
    assert refs(build(pr(4, _brings=["hello#6"]), pr(6, _brings=["hello#4"]))) == [["hello#4"], ["hello#6"]]


# What is folded or hidden

def test_a_pr_without_a_push_for_a_week_is_only_counted(text, pr):
    said = text(pr(1, _action=RED, pushed=LONG_AGO), pr(2, _left=True, pushed=LONG_AGO), pr(3))
    assert "hello#1" not in said and "hello#2" not in said
    assert said.splitlines()[-1] == '2 PRs without a push for a week: say "show the old ones"'


def test_an_old_pr_that_only_waits_for_the_yes_stays_a_row(build, pr):
    assert refs(build(pr(1, pushed=LONG_AGO))) == [["hello#1"]]


def test_the_old_ones_are_rows_when_asked_for(text, pr):
    said = text(pr(1, _action=RED, pushed=LONG_AGO), old=True)
    assert "hello#1" in said and "for a week" not in said


def test_a_hidden_pr_is_only_counted_in_the_first_line(text, pr):
    said = text(pr(1), pr(2, _hidden=True), pr(3, _hidden=True))
    assert "hello#2" not in said
    assert said.splitlines()[0] == "1 open PR · 1 waits only for your yes · 2 hidden by your settings · read 15:43"


# PRs of one session

def test_prs_of_one_session_in_one_section_share_a_row(build, pr):
    found = build(pr(1, session="session_01Example"), pr(2, session="session_01Example"), pr(3))
    assert refs(found) == [["hello#1", "hello#2"], ["hello#3"]]


def test_prs_of_one_session_in_two_sections_do_not_share_a_row(build, pr):
    found = build(pr(1, session="session_01Example"), pr(2, session="session_01Example", _action=RED))
    assert refs(found) == [["hello#1"], ["hello#2"]]


def test_a_shared_row_says_once_what_all_its_prs_say(to_know, pr, settings):
    settings.facts["octocat/blog"] = {"deploys": {"": "the public blog"}}
    assert to_know(pr(1, session="s", _action=RED, _at_work="busy"), pr(2, session="s", _action=RED, _at_work="busy"),
                   pr(3, "octocat/blog", session="s", _action=Action("agent", "conflicts with main"), _at_work="busy")
                   ) == ["all 3 of 1: busy · red: test", "red: test", "conflicts with main · DEPLOYS: the public blog"]


# Marks and wording

@pytest.mark.parametrize("mark, of_the_pr", [
    ("brings hello#5, hello#6", {"_brings": ["hello#5", "hello#6"]}),
    ('aims at branch "next", not main', {"baseRefName": "next"}),
    ("no checks", {"commits": {"nodes": [{"commit": {"statusCheckRollup": None}}]}}),
    ("no review", {"_no_review": True}),
    ('session "blue" is on it', {"_at_work": 'session "blue" is on it'}),
    ("paused until 12-26", {"_aside": "paused until 12-26"}),
    ('first read @mona: "rename it"', {"approval": ['@mona: "rename it"']}),
])
def test_a_mark_says_what_to_know_before_the_yes(to_know, pr, mark, of_the_pr):
    assert to_know(pr(**of_the_pr)) == [mark]


def test_why_the_main_session_left_it_to_the_user_is_said_until_its_next_commit(to_know, pr, load, world):
    one, store = pr(), load("store")
    world.state.mkdir(exist_ok=True)
    store.save(store.LEFT(), {one["url"]: {"sha": one["headRefOid"], "why": "it deletes a file"}})
    assert to_know(one) == ["first read why it did not land by itself: it deletes a file"]
    assert to_know({**one, "headRefOid": "f" * 40}) == [""]


def test_what_is_to_do_after_the_merge_is_shown_as_it_is_written(to_know, pr):
    assert to_know(pr(body="Then: make seed <!-- ; make clean --> | tee log")) == [
        "after its merge: `make seed <!-- ; make clean --> \\| tee log`"]


@pytest.mark.parametrize("action, said", [
    (Action("you", 'asks you: "in French too?"'), 'asks you: "in French too?"'),
    (RED, 'red: test · asks you: "in French too?"')])
def test_a_question_of_its_text_is_said_once_wherever_the_pr_stands(to_know, pr, action, said):
    assert to_know(pr(body="Asks: in French too?", _action=action)) == [said]


def test_a_pr_with_nothing_to_know_has_no_mark(to_know, pr):
    assert to_know(pr()) == [""]


def test_a_stacked_merge_says_after_which_one_it_lands(to_know, pr):
    assert to_know(pr(5), pr(6, onto="hello#5", baseRefName="feat/5")) == ["", "lands after hello#5"]


@pytest.mark.parametrize("marks, paths", [
    ("DEPLOYS: the home cluster", ["charts/app.yaml", "kubernetes/app.yaml", "README.md"]),
    ("DEPLOYS: the home cluster and the public blog", ["charts/app.yaml", "blog/hello.md"]),
    ("DEPLOYS: the home cluster and the public blog", None),
    ("", ["README.md"]),
])
def test_only_a_changed_folder_that_deploys_is_marked(to_know, pr, settings, marks, paths):
    settings.facts["octocat/hello"] = {
        "deploys": {"kubernetes/": "the home cluster", "charts/": "the home cluster", "blog/": "the public blog"}}
    assert to_know(pr(paths=paths)) == [marks]


def test_a_deploy_told_in_a_whole_sentence_is_cut(to_know, pr, settings):
    settings.facts["octocat/hello"] = {"deploys": {"": "a" * 71}}
    assert to_know(pr()) == [f"DEPLOYS: {'a' * 69}…"]


@pytest.mark.parametrize("say, action", [
    ("could merge now", MERGE), ("a finished draft", DRAFT), ("red: test", RED)])
def test_a_left_alone_row_says_how_far_its_pr_is(to_know, pr, say, action):
    assert to_know(pr(_left=True, _action=action, isDraft=action is DRAFT)) == [say]


def test_what_an_approval_said_stands_there_before_the_pr_is_ready(to_know, pr):
    assert to_know(pr(_action=RUNNING, approval=['@mona: "not before noon"', '@hubot: "nice"'])) == [
        'still running: test · first read @mona: "not before noon"; @hubot: "nice"']


@pytest.mark.parametrize("action", [RED, RUNNING])
def test_a_draft_that_is_not_finished_is_called_one(to_know, pr, action):
    assert to_know(pr(_action=action, isDraft=True)) == [f"{action.action} · a draft"]


# The text

def test_the_list_as_the_user_reads_it(text, pr, settings):
    settings.mistakes = (Mistake("account.toml: [on] leaev is not a setting", None),)
    settings.wrong_facts = [Mistake('user.toml: [repo."octocat/app"] review can\'t be "bgi"', ("octocat/app",))]
    settings.facts["octocat/blog"] = {"deploys": {"": "the public blog"}}
    assert text(
        pr(7), pr(8, title="Yes | no", _brings=["hello#7"], _at_work="opened 1 minute ago"),
        pr(4, "octocat/blog", title="A post about tests", additions=140, deletions=0),
        pr(5, "octocat/notes", session="s", _action=RED), pr(6, session="s", title="Say more", _action=RUNNING),
        pr(9, session="s", title="Say less", _action=RED, _at_work="opened 1 minute ago"),
        pr(2, _action=RED, pushed=LONG_AGO),
    ) == """\
Mistakes in your settings:
- account.toml: [on] leaev is not a setting. Nothing lands until it is mended
- user.toml: [repo."octocat/app"] review can't be "bgi"

7 open PRs · 2 wait only for your yes · read 15:43

A number that stands at several PRs means all of them, which come from one session. One alone goes by its name, \
such as notes#5.

## Merge on your yes: 3, 1 still being worked on

| # | PR | What it is | Size | To know |
|---|---|---|---|---|
| 1 | [hello#7](https://github.com/octocat/hello/pull/7) | Say hello | +12 -3 |  |
| 2 | [blog#4](https://github.com/octocat/blog/pull/4) | A post about tests | +140 -0 | DEPLOYS: the public blog |
| 3 | [hello#8](https://github.com/octocat/hello/pull/8) | Yes \\| no | +12 -3 | brings hello#7 · opened 1 minute ago |

## To fix: 2

| # | PR | What it is | Size | To know |
|---|---|---|---|---|
| 4 | [notes#5](https://github.com/octocat/notes/pull/5) | Say hello | +12 -3 | all 2 of 4: red: test |
| 4 | [hello#9](https://github.com/octocat/hello/pull/9) | Say less | +12 -3 | opened 1 minute ago |

## Waiting for checks or people: 1

| # | PR | What it is | Size | To know |
|---|---|---|---|---|
| 5 | [hello#6](https://github.com/octocat/hello/pull/6) | Say more | +12 -3 | still running: test |

1 PR without a push for a week: say "show the old ones\""""


def owed(number, *steps, repo="octocat/hello"):
    """A merged pull request as owed.py gives it."""
    return {"url": f"https://github.com/{repo}/pull/{number}", "title": "Say hello", "additions": 12, "deletions": 3,
            "then": list(steps)}


def test_what_is_still_to_do_after_a_merge_comes_last_one_row_for_each_step(text, pr):
    merged = [owed(4, "make seed", "tell mona"), owed(7, "make seed", repo="mona/hello")]
    said = text(pr(7), pr(8, _left=True), owed=merged)
    assert said.startswith("2 open PRs · 1 waits only for your yes · read 15:43\n")
    assert said.partition("## Still to do after a merge: 3\n\n")[2] == """\
| # | PR | What it is | Size | To know |
|---|---|---|---|---|
| 3 | [octocat/hello#4](https://github.com/octocat/hello/pull/4) | Say hello | +12 -3 | `make seed` |
| 4 | [octocat/hello#4](https://github.com/octocat/hello/pull/4) | Say hello | +12 -3 | `tell mona` |
| 5 | [mona/hello#7](https://github.com/mona/hello/pull/7) | Say hello | +12 -3 | `make seed` |"""


def test_what_the_user_put_aside_does_not_wait_for_their_yes(text, pr):
    said = text(pr(7), pr(8, _aside="on hold"))
    assert said.startswith("2 open PRs · 1 waits only for your yes · read 15:43\n\n## Merge on your yes: 2\n")


def test_a_long_title_is_cut_at_70_characters(text, pr):
    assert f"| {'a' * 69}… |" in text(pr(title="a" * 71)) and f"| {'a' * 70} |" in text(pr(title="a" * 70))


def test_a_bar_or_a_line_break_in_a_mark_does_not_break_the_table(text, pr):
    assert "| no \\| way out |" in text(pr(_action=Action("agent", "no | way\nout")))


def test_a_list_without_prs_says_so(text):
    assert text() == "0 open PRs · 0 wait only for your yes · read 15:43"


# The saved list

def test_the_saved_list_holds_what_yes_needs(rows, build, pr, world, settings):
    settings.facts["octocat/hello"] = {"deploys": {"": "the public blog"}}
    rows.save(build(pr(8, _brings=["hello#7"], isDraft=True, _action=DRAFT,
                       body="Asks: in French too?\nThen: make seed")))
    assert rows.shown() == [{"n": 1, "section": "drafts", "prs": [
        {"url": "https://github.com/octocat/hello/pull/8", "ref": "hello#8", "sha": f"{8:040x}", "base": "main",
         "deploys": ["the public blog"], "brings": ["hello#7"], "draft": True, "approval": [], "at_work": "",
         "aside": "", "no_review": False, "asks": ["in French too?"], "holds": ["Asks: in French too?"],
         "then": ["make seed"], "ok": False}]}]


def test_the_saved_list_holds_what_done_needs(rows, build):
    rows.save(build(owed=[owed(4, "make seed")]))
    assert rows.shown() == [{"n": 1, "section": "owed", "prs": [
        {"url": "https://github.com/octocat/hello/pull/4", "ref": "hello#4", "step": "make seed"}]}]


def test_a_merge_with_nothing_against_it_is_ok(saved, pr):
    assert saved(pr())["hello#7"]["ok"] is True


@pytest.mark.parametrize("against", [
    {"_action": DRAFT, "isDraft": True}, {"_action": RED}, {"_left": True}, {"_at_work": "busy"}, {"_no_review": True},
    {"_brings": ["hello#9"]}, {"_aside": "on hold"},
])
def test_the_green_ones_leave_out(saved, pr, against):
    assert saved(pr(**against), pr(9, _action=RED))["hello#7"]["ok"] is False


def test_the_green_ones_hold_one_that_brings_only_others_you_could_merge(saved, pr):
    assert saved(pr(8, _brings=["hello#7"]), pr(7))["hello#8"]["ok"] is True


def test_a_wrong_fact_about_a_repo_takes_it_out_of_the_green_ones(saved, pr, settings):
    settings.facts["octocat/hello"] = {"wrong": ["review can't be read"]}
    assert {name: p["ok"] for name, p in saved(pr(7), pr(7, "octocat/notes")).items()} == {
        "hello#7": False, "notes#7": True}


def test_a_wrong_fact_about_a_repo_is_a_mark_and_no_other_section(to_know, build, pr, settings):
    settings.facts["octocat/hello"] = {"wrong": ["review can't be read"]}
    assert to_know(pr()) == ["your settings have a mistake about its repo"]
    assert [row.section for row in build(pr())] == ["merge"]


@pytest.mark.parametrize("repos, ok", [(("OctoCat/*",), False), (("example/app",), True), (None, False)])
def test_a_mistake_in_the_settings_takes_out_the_repos_it_is_about(saved, pr, settings, repos, ok):
    settings.mistakes = (Mistake("wrong", repos),)
    assert saved(pr())["hello#7"]["ok"] is ok


def test_a_mistake_in_your_own_words_or_a_part_is_named_and_holds_up_no_merge(saved, text, pr, settings):
    settings.mistakes = (Mistake("words/all/chekc.md is read at no step", None, lands=True),)
    settings.wrong_parts = [Mistake("parts/slack/part.toml is not there", None, lands=True)]
    assert saved(pr())["hello#7"]["ok"]
    assert text(pr()).startswith("Mistakes in your settings:\n- words/all/chekc.md is read at no step\n"
                                 "- parts/slack/part.toml is not there\n\n")


def test_its_first_line_says_that_everything_is_paused(rows, text, pr, monkeypatch):
    monkeypatch.setattr(rows.pauses, "everything", lambda: "Everything is paused")
    assert text(pr()).startswith("Everything is paused\n\n")


def test_a_session_gets_its_own_last_list(rows, build, pr, world, monkeypatch):
    seen = {}
    for session, number in (("here", 1), ("here", 2), ("there", 3), ("elsewhere", None), ("here", None)):
        monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", session)
        if number:
            rows.save(build(pr(number)))
        seen[session] = rows.shown() and rows.shown()[0]["prs"][0]["ref"]
    assert seen == {"here": "hello#2", "there": "hello#3", "elsewhere": None}


def test_the_newest_50_lists_are_kept(rows, world, monkeypatch):
    for number in range(52):
        monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", str(number))
        rows.save([])
        os.utime(rows.place(), (number, number))
    assert {int(p.stem) for p in (world.state / "lists").iterdir()} == set(range(2, 52))
