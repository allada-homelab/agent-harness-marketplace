"""scripts/sets.py: the sessions open on this computer, who is at work on a PR, what a merge would bring along."""
import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_software_factory_github import page
from test_software_factory_last_prompt import APP

LINK, OTHER = "session_01Example", "session_02Example"


@pytest.fixture
def sets(load):
    return load("sets")


@pytest.fixture
def session(world):
    """session("k3s upgrade", status="busy"): writes the file that Claude Code keeps for an open session."""
    def make(name="k3s upgrade", file="1", **over):
        noted = {"pid": os.getpid(), "bridgeSessionId": LINK, "name": name, "status": "idle", **over}
        noted = {k: v for k, v in noted.items() if v is not None}
        (world.claude / "sessions" / f"{file}.json").write_text(json.dumps(noted))
    return make


@pytest.fixture
def ago(world):
    """ago(4): the time four minutes before now, as GitHub writes it."""
    return lambda minutes: datetime.fromtimestamp(world.now - 60 * minutes, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


# --- sessions

def test_an_open_session_is_found_under_its_link_id(sets, session):
    session("k3s upgrade", status="busy")
    session("notes", file="2", bridgeSessionId=OTHER)
    assert sets.sessions() == {LINK: {"name": "k3s upgrade", "busy": True, "here": False},
                               OTHER: {"name": "notes", "busy": False, "here": False}}


@pytest.mark.parametrize("status, busy", [("idle", False), ("busy", True), ("waiting", True), ("shell", True),
                                          (None, True)])
def test_only_an_idle_session_is_not_busy(sets, session, status, busy):
    """`waiting`: for the user's answer in the middle of its work; `shell`: a command it started still runs."""
    session(status=status)
    assert sets.sessions()[LINK]["busy"] is busy


@pytest.mark.parametrize("pid, inherited, here", [
    ("of the session", None, LINK),       # a command of a session in the Claude app, which isn't given its link id
    ("of the session", LINK, LINK),       # of any other session, such as the main one or a worker's own
    ("of a script", LINK, None),          # of a `claude -p`, which inherits the link id of the session that runs it
    (None, None, None),                   # of no session: from a terminal
])
def test_the_session_the_list_is_shown_in_is_marked(sets, session, monkeypatch, pid, inherited, here):
    session()
    session(file="2", bridgeSessionId=OTHER, pid=os.getppid())
    given = {"CLAUDE_PID": {"of the session": str(os.getpid()), "of a script": "1"}.get(pid),
             "CLAUDE_CODE_BRIDGE_SESSION_ID": inherited}
    for name, value in given.items():
        if value:
            monkeypatch.setenv(name, value)
    assert [link for link, one in sets.sessions().items() if one["here"]] == ([here] if here else [])


def test_a_session_in_the_app_is_not_at_work_on_its_own_pull_request(world, node, session):
    """As its user asks for the list: the session is busy, with just that."""
    session("notes", status="busy")
    world.answers(page(node(7, body=f"https://claude.ai/code/{LINK}")), "graphql")
    assert 'session "notes" is on it' in world.run("list", env={**APP, "CLAUDE_PID": "1"}).stdout
    assert "is on it" not in world.run("list", env={**APP, "CLAUDE_PID": str(os.getpid())}).stdout


def test_a_session_whose_program_has_ended_is_not_open(sets, session):
    ended = subprocess.Popen([sys.executable, "-c", ""])
    ended.wait()
    session(status="busy", pid=ended.pid)
    assert sets.sessions() == {}


@pytest.mark.skipif(not Path("/proc/self/stat").exists(), reason="only Linux says so")
def test_what_has_ended_and_was_not_cleared_away_runs_no_more(sets):
    """As under the first process of many a container."""
    p = subprocess.Popen(["sleep", "300"])
    assert sets.alive(p.pid)
    p.kill()
    os.waitid(os.P_PID, p.pid, os.WEXITED | os.WNOWAIT)
    assert not sets.alive(p.pid)
    p.wait()


def test_a_session_without_a_link_can_have_made_no_pr(sets, session):
    session(bridgeSessionId=None)
    assert sets.sessions() == {}


def test_a_session_without_a_name_is_called_by_its_link(sets, session):
    session(name=None)
    assert sets.sessions()[LINK]["name"] == LINK


def test_no_claude_code_folder_means_no_open_session(sets, world, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(world.tmp / "nowhere"))
    assert sets.sessions() == {}


def test_claude_codes_folder_is_in_the_home_folder_unless_told_otherwise(sets, session, world, monkeypatch):
    session()
    world.claude.rename(world.tmp / ".claude")
    monkeypatch.delenv("CLAUDE_CONFIG_DIR")
    assert LINK in sets.sessions()


def test_no_other_file_there_is_opened(sets, session, world, monkeypatch):
    session()
    (world.claude / "sessions" / "1.abc.key").write_text("secret")
    opened = []
    path = type(world.claude)
    real = path.read_text
    monkeypatch.setattr(path, "read_text", lambda self, *a, **k: opened.append(self.name) or real(self, *a, **k))
    sets.sessions()
    assert opened == ["1.json"]


@pytest.mark.parametrize("body", ["{", json.dumps({"bridgeSessionId": LINK, "status": "busy"})])
def test_a_session_file_that_cant_be_read_is_said_not_skipped(sets, load, world, body):
    (world.claude / "sessions" / "1.json").write_text(body)
    with pytest.raises(load("ship").Fail) as e:
        sets.sessions()
    assert "sessions/1.json" in str(e.value) and "\n" not in str(e.value)


def test_a_session_that_closes_while_the_folder_is_read_is_not_open(sets, session, world):
    session()
    (world.claude / "sessions" / "2.json").symlink_to(world.tmp / "gone")
    assert list(sets.sessions()) == [LINK]


# --- at_work

def opened(busy=False, here=False):
    return {LINK: {"name": "k3s upgrade", "busy": busy, "here": here}}


def test_a_busy_session_is_on_its_prs_however_old_their_last_push_is(sets, pr, ago, world):
    old = pr(session=LINK, pushed=ago(5000), createdAt=ago(5000))
    assert sets.at_work(old, [old], opened(busy=True), world.now) == 'session "k3s upgrade" is on it'
    assert sets.at_work(old, [old], opened(), world.now) == ""


def test_a_busy_session_is_not_on_the_prs_of_others(sets, pr, ago, world):
    for link in (OTHER, None):
        one = pr(session=link, pushed=ago(60), createdAt=ago(60))
        assert sets.at_work(one, [one], opened(busy=True), world.now) == ""


@pytest.mark.parametrize("minutes, said", [
    (0.5, "pushed less than a minute ago"), (1, "pushed 1 minute ago"), (4, "pushed 4 minutes ago"),
    (14.9, "pushed 14 minutes ago"), (15, "")])
def test_a_pr_was_pushed_in_the_last_15_minutes(sets, pr, ago, world, minutes, said):
    """Also from another computer: its session is not among the open ones here."""
    one = pr(session=LINK, pushed=ago(minutes), createdAt=ago(5000))
    assert sets.at_work(one, [one], {}, world.now) == said


def test_opening_a_pr_counts_like_a_push(sets, pr, ago, world):
    one = pr(session=LINK, pushed=ago(300), createdAt=ago(4))
    assert sets.at_work(one, [one], {}, world.now) == "opened 4 minutes ago"


def test_a_push_to_one_pr_of_a_session_counts_for_all_of_them(sets, pr, ago, world):
    quiet = pr(7, session=LINK, pushed=ago(300), createdAt=ago(300))
    fresh = pr(8, session=LINK, pushed=ago(4), createdAt=ago(300))
    other = pr(9, session=OTHER, pushed=ago(300), createdAt=ago(300))
    prs = [quiet, fresh, other]
    assert [sets.at_work(p, prs, {}, world.now) for p in prs] == ["hello#8 was pushed 4 minutes ago"] * 2 + [""]


def test_a_pr_without_a_link_goes_by_its_own_push_alone(sets, pr, ago, world):
    pushed = pr(7, pushed=ago(4), createdAt=ago(300))
    quiet = pr(8, pushed=ago(300), createdAt=ago(4))
    assert [sets.at_work(p, [pushed, quiet], {}, world.now) for p in (pushed, quiet)] == ["pushed 4 minutes ago", ""]


@pytest.fixture
def claimed(sets, load, pr, world, monkeypatch, ago):
    """claimed("ticket:EX-1", "factory: 5 finish"): who that claim puts on hello#7, a pull request of EX-1 on the branch
    of the ask `dark-mode`. It was pushed four minutes ago."""
    monkeypatch.setattr(load("items"), "known", lambda: {"EX-1": {}, "EX-2": {}})

    def make(name, purpose="factory: 5 finish · hello", alive=True):
        claim = {"purpose": purpose, "holder": "hello-1", "alive": alive}
        monkeypatch.setattr(load("tools"), "claims", lambda now: {name: claim})
        one = pr(7, body="Part of EX-1", headRefName="feat/dark-mode", pushed=ago(4))
        assert sets.busy([one], {}, world.now)[one["url"]] == (
            sets.claimed([one], world.now).get(one["url"]) or "pushed 4 minutes ago")
        return sets.claimed([one, pr(8)], world.now).get(one["url"])
    return make


@pytest.mark.parametrize("name", ["pr:hello#7", "pr:octocat/hello#7", "ticket:EX-1", "ticket:dark-mode"])
def test_a_claim_on_a_pr_or_its_item_or_its_ask_puts_its_session_on_it(claimed, name):
    assert claimed(name) == 'session "hello-1" is on it'


@pytest.mark.parametrize("purpose, counts", [
    ("factory: checking · hello", True), ("factory: question · blue or green?", True), ("factory: 7 approve", False)])
def test_a_claim_counts_until_the_next_step_is_the_users(claimed, purpose, counts):
    assert bool(claimed("pr:hello#7", purpose)) is counts


def test_a_claim_on_something_else_or_one_that_is_over_puts_nobody_on_it(claimed):
    assert not claimed("ticket:EX-2") and not claimed("pr:mona/hello#9") and not claimed("pr:hello#7", alive=False)


def test_without_switchboard_nobody_has_a_claim(sets, pr, world):
    assert sets.claimed([pr()], world.now) == {}


def test_the_session_the_list_is_shown_in_is_never_at_work(sets, pr, ago, world):
    one = pr(session=LINK, pushed=ago(1), createdAt=ago(1))
    assert sets.at_work(one, [one], opened(busy=True, here=True), world.now) == ""


# --- brings

def test_a_pr_brings_the_open_one_it_is_built_on_and_not_the_other_way_round(sets, pr):
    below, above = pr(7, shas=["a", "b"]), pr(8, shas=["a", "b", "c"])
    apart, merged = pr(9, shas=["d"]), pr(6, shas=["a"], state="MERGED")
    prs = [merged, below, above, apart]
    assert [sets.brings(p, prs) for p in (below, above, apart)] == [[], ["hello#7"], []]


def test_a_pr_brings_a_newer_one_that_was_joined_into_it(sets, pr):
    train, part = pr(7, shas=["x", "a", "b", "joined"]), pr(8, shas=["a", "b"])
    assert sets.brings(train, [train, part]) == ["hello#8"] and sets.brings(part, [train, part]) == []


def test_a_pr_brings_part_of_one_that_went_on_after_it_was_joined(sets, pr):
    """Commits alone don't say whose the shared ones are, so each says it lands some of the other's."""
    train, part = pr(7, shas=["x", "a", "joined"]), pr(8, shas=["a", "b"])
    assert sets.brings(train, [train, part]) == ["hello#8"] and sets.brings(part, [train, part]) == ["hello#7"]


def test_two_prs_built_on_the_same_third_one_bring_that_one_alone(sets, pr):
    below, one, two = pr(7, shas=["a", "b"]), pr(8, shas=["a", "b", "c"]), pr(9, shas=["a", "b", "d"])
    assert [sets.brings(p, [below, one, two]) for p in (below, one, two)] == [[], ["hello#7"], ["hello#7"]]


def test_a_pr_without_commits_of_its_own_comes_with_nobody(sets, pr):
    empty, one = pr(7, shas=[]), pr(8, shas=["a"])
    assert sets.brings(one, [empty, one]) == [] and sets.brings(empty, [empty, one]) == []


def test_two_prs_with_the_same_commits_bring_each_other(sets, pr):
    one, two = pr(7, shas=["a"]), pr(8, shas=["a"])
    assert sets.brings(one, [one, two]) == ["hello#8"] and sets.brings(two, [one, two]) == ["hello#7"]


def test_a_pr_that_aims_at_another_branch_brings_nothing(sets, pr):
    below = pr(7, shas=["a"])
    above = pr(8, shas=["a", "b"], baseRefName="feat/7", onto="hello#7")
    assert sets.brings(above, [below, above]) == []


def test_a_copy_of_the_repo_is_another_repo(sets, pr):
    here, copy = pr(7, shas=["a", "b"]), pr(3, repo="example/hello", shas=["a"])
    assert sets.brings(here, [here, copy]) == []


# --- left_alone and hidden

@pytest.mark.parametrize("which, field", [("left_alone", "leave"), ("hidden", "hide")])
def test_a_pr_is_named_by_the_end_of_its_first_authors_name_or_by_its_repo(sets, pr, which, field):
    asked, other = getattr(sets, which), {"leave": "hide", "hide": "leave"}[field]
    mine = SimpleNamespace(**{field: ("(my-bot)", "octocat/notes"), other: ("Octo Cat", "octocat/hello")})
    assert asked(pr(first_author="Octo Cat (my-bot)"), mine)
    assert asked(pr(repo="Octocat/Notes"), mine)
    assert not asked(pr(first_author="(my-bot) Octo Cat", last_author="Octo Cat (my-bot)"), mine)
    assert not asked(pr(), SimpleNamespace(leave=(), hide=()))
