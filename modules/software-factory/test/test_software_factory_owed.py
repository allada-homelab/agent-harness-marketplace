"""owed.py: what is still to do after a merge stands in `software-factory list` until it is ticked off in the text of
the pull request, on whichever computer. GitHub is a list of answers, one for each question that a test expects."""
import json
import re
from datetime import datetime

import pytest

DAY = 86400
SEARCH, KNOWN = "is:merged", "p0:resource"


@pytest.fixture
def merged(world, node):
    """merged(4, "Then: make seed"): one of your merged pull requests as GitHub gives it."""
    return lambda number, body, **over: node(number, state="MERGED", body=body, **over)


@pytest.fixture
def github(world):
    """`github(node, …)`: what the search for merged ones finds from now on. `known`: those that the last list had, as
    they are now, None for one that GitHub does not show. `fails`: the question that gets no answer. `me`: who is
    signed in."""
    def answers(*found, known=(), fails=None, me="octocat"):
        world.forget()
        world.answers(f"{me}\n", "api user")
        if fails:
            world.answers("", fails, err="gh: HTTP 502", rc=1)
        world.answers([{"data": {"search": {"nodes": found}}}], SEARCH)
        world.answers({"data": {f"p{i}": one for i, one in enumerate(known)}}, KNOWN)
    return answers


@pytest.fixture
def read(load, world):
    """read(): what is owed as {name: steps}, the clock standing at `world.now` plus `later` seconds."""
    return lambda later=0, only=(): {pr["url"].rpartition("/")[2]: pr["then"]
                                     for pr in load("owed").read(world.now + later, only)}


def times(world):
    """The (first, last) moment of each search, in days before now, the first ones first."""
    spans = [re.search(r"updated:(\S+)\.\.(\S+)", asked).groups() for asked in world.asked() if SEARCH in asked]
    return sorted((tuple(round((world.now - datetime.fromisoformat(t).timestamp()) / DAY, 2) for t in span)
                   for span in spans), key=lambda span: -span[1])


# Which are found

def test_a_merged_one_with_an_open_step_is_owed(github, merged, read):
    github(merged(4, "Then: `make seed`\n- [x] Then: tell mona"), merged(5, "and then it was done"))
    assert read() == {"4": ["make seed"]}


def test_it_stays_owed_long_after_its_last_change_until_it_is_ticked_off(github, merged, read):
    github(merged(4, "Then: make seed"))
    read()
    github(known=[merged(4, "Then: make seed")])
    assert read(later=30 * DAY) == {"4": ["make seed"]}
    github(known=[merged(4, "- [x] Then: make seed")])
    assert read(later=31 * DAY) == {}
    github()
    assert read(later=32 * DAY) == {}


def test_the_first_look_goes_four_weeks_back_and_the_next_only_to_the_last_one(github, merged, read, world):
    """Each question is about a week: GitHub shows a thousand answers to one, and gh has a minute."""
    github()
    read()
    weeks = times(world)
    assert weeks == [(28, 21), (21, 14), (14, 7), (7, 0)]
    read(later=DAY)
    assert times(world)[len(weeks):] == [(0.04, -1)]   # an hour more: a search finds a change only some time later


def test_after_a_long_time_away_it_looks_back_to_the_last_look(github, read, world):
    github()
    read()
    first = len(times(world))
    read(later=31 * DAY)
    weeks = times(world)[first:]
    assert (len(weeks), weeks[0][0]) == (5, 0.04)


def test_each_account_is_looked_back_for_to_its_own_last_look(github, read, world):
    """A search finds only what the one who is signed in wrote."""
    github()
    read()
    github(me="mona")
    read(later=DAY)
    asked = len(times(world))
    github()
    read(later=2 * DAY)
    assert times(world)[asked:] == [(0.04, -2)]


def test_a_look_that_fails_forgets_nothing(github, merged, read, world, load):
    github(merged(4, "Then: make seed"))
    read()
    github(known=[None], fails=SEARCH)
    with pytest.raises(load("ship").Fail):
        read(later=DAY)
    github(known=[merged(4, "Then: make seed")])
    assert read(later=2 * DAY) == {"4": ["make seed"]}
    assert times(world)[-1] == (0.04, -2)


def test_a_group_of_repos_shows_its_own_and_forgets_no_other(github, merged, read):
    both = merged(4, "Then: make seed"), merged(5, "Then: tell mona", repo="octocat/notes")
    github(*both)
    assert read(only=["*/notes"]) == {"5": ["tell mona"]}
    github(known=both)
    assert read(later=DAY) == {"4": ["make seed"], "5": ["tell mona"]}


@pytest.mark.parametrize("answer", [{"known": [None]}, {"fails": KNOWN}], ids=["not shown", "refused"])
def test_one_that_this_account_may_not_see_is_not_forgotten(github, merged, read, answer):
    github(merged(4, "Then: make seed"))
    read()
    github(merged(5, "Then: tell mona"), **answer)
    assert read(later=DAY) == {"5": ["tell mona"]}
    github(known=[merged(5, "- [x] Then: tell mona"), merged(4, "Then: make seed")])
    assert read(later=2 * DAY) == {"4": ["make seed"]}


def test_the_list_is_shown_without_it_when_it_cannot_be_read(github, node, world):
    github(fails=SEARCH)
    world.answers([{"data": {"search": {"nodes": []}}}], "is:open")
    said = world.run("list").stdout
    assert said.startswith("0 open PRs") and "\n\nWhat is still to do after a merge could not be read: " in said


# Ticked off

@pytest.fixture
def done(world, load, merged):
    """done("1", body="Then: make seed"): what `software-factory done` prints for hello#4 with this text, and the texts
    that it writes. The last list had `make seed` of hello#4 in row 1."""
    rows = load("rows")
    rows.place().parent.mkdir(parents=True)
    rows.place().write_text(json.dumps([{"n": 1, "section": "owed", "prs": [
        {"url": "https://github.com/octocat/hello/pull/4", "ref": "hello#4", "step": "make seed"}]}]))

    def run(*what, body="Then: make seed"):
        world.answers({"data": {"p0": merged(4, body)}}, KNOWN)
        world.answers({}, "PATCH")
        ran = world.run("done", *what)
        wrote = [asked.partition("body=")[2] for asked in world.asked()
                 if "-X PATCH repos/octocat/hello/pulls/4" in asked]
        return ran.stdout + ran.stderr, wrote
    return run


@pytest.mark.parametrize("what", ["1", "octocat/hello#4", "https://github.com/octocat/hello/pull/4"])
def test_a_step_is_ticked_off_in_the_text_of_its_pull_request(done, what):
    said, wrote = done(what, body="Seeds.\n\nThen: make seed\n")
    assert said == "ticked off in hello#4: `make seed`\n"
    assert wrote == ["Seeds.\n\n- [x] Then: make seed\n"]


def test_a_row_is_one_step_and_the_others_stay(done):
    assert done("1", body="Then: make seed\nThen: tell mona")[1] == ["- [x] Then: make seed\nThen: tell mona"]


@pytest.mark.parametrize("what, body, sentence", [
    ("2", "Then: make seed", "2 is no step of the last list"),
    ("1", "Then: make other", "hello#4 does not say `make seed` any more"),
    ("hello#4", "Then: make seed\nThen: tell mona", "hello#4 has 2 steps: `software-factory list` numbers them"),
    ("octocat/hello#4", "- [x] Then: make seed", "nothing is still to do after hello#4"),
])
def test_what_is_not_one_open_step_is_refused_and_nothing_is_written(done, what, body, sentence):
    said, wrote = done(what, body=body)
    assert said.startswith(f"software-factory: {sentence}") and not wrote
