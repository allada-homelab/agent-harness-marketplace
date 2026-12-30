"""The line at the first session of the day: when it is said, what it says, and that the hook never fails aloud."""
import io
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_software_factory_last_prompt import APP

MODULE = Path(__file__).resolve().parent.parent
GROUPS = """version = 1
[groups]
personal = ["octocat/*"]
work = ["example/app", "octocat/shared"]
[on]
groups = ["personal"]
"""


@pytest.fixture(autouse=True)
def attended(world, monkeypatch):
    """What Claude Code gives a hook of a session that somebody sits in front of."""
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ATTENDED", "1")


def event(world, **over):
    return {"hook_event_name": "SessionStart", "session_id": "here", "source": "startup", "cwd": str(world.tmp),
            "transcript_path": str(world.tmp / "transcript.jsonl"), **over}


@pytest.fixture
def day(load, world, pr, monkeypatch, capsys):
    """`day.start()`: what Claude gets to read when a session starts, "" when nothing. `day.sections`: the section of
    each open PR. `day.busy`: numbers of those at work. `day.reads`: how often GitHub was read. `day.now`: the time."""
    nudge, my_prs, sets, rows = (load(name) for name in ("nudge", "my_prs", "sets", "rows"))
    it = SimpleNamespace(sections=["merge"] * 3, busy=(), reads=0, now=world.now)

    def search(settings, group=None):
        it.reads += 1
        return [pr(n) for n in range(1, len(it.sections) + 1)]

    def build(prs, settings, open_sessions, now, old=False):
        """One row for each section, as when one session opened all of its PRs."""
        return [rows.Row(n, section, [{**p, "aside": "", "at_work": "is on it" if p["number"] in it.busy else ""} for p, its in zip(prs, it.sections, strict=True) if its == section])
                for n, section in enumerate(dict.fromkeys(it.sections), 1)]

    def start(**over):
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(event(world, **over))))
        nudge.main()
        out = capsys.readouterr().out
        return json.loads(out)["hookSpecificOutput"]["additionalContext"] if out else ""

    monkeypatch.setattr(my_prs, "search", search)
    monkeypatch.setattr(sets, "sessions", dict)
    monkeypatch.setattr(rows, "build", build)
    monkeypatch.setattr(nudge.time, "time", lambda: it.now)
    it.start = start
    return it


def clone(world, origin):
    """A folder inside a clone of `origin`."""
    folder = world.tmp / "clone" / "src"
    folder.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", folder.parent], check=True)
    subprocess.run(["git", "-C", folder, "remote", "add", "origin", origin], check=True)
    return str(folder)


def test_the_line_reaches_claude_with_what_to_do_with_it(day):
    assert day.start() == (
        "The user's software-factory plugin has one line a day for them. They can't see it here, so it belongs in "
        "your next reply, word for word:\n"
        '3 PRs wait only for your yes: say "show them"\n'
        "When they say it, that is the skill /software-factory:prs.")


def test_one_pr_is_not_several(day):
    day.sections = ["merge"]
    assert '\n1 PR waits only for your yes: say "show it"\n' in day.start()


def test_only_what_a_yes_would_land_counts(day):
    day.sections = ["merge", "fix", "merge", "drafts", "left", "merge", "waits", "you"]
    day.busy = (3,)
    assert "\n2 PRs wait" in day.start()


def test_nothing_waits_and_nothing_is_said(day):
    day.sections = ["fix", "drafts"]
    assert day.start() == ""


def test_once_a_day(day, world):
    assert day.start() and not day.start()
    assert day.reads == 1   # the second start doesn't even ask GitHub
    day.now += 24 * 3600
    assert day.start() and not day.start()
    assert len(list(world.state.glob("nudged-*"))) == 1   # no file for every day of the year


def test_two_sessions_that_start_together_say_it_once(day, load, monkeypatch):
    said, search = [], load("my_prs").search

    def slow(*args):
        monkeypatch.setattr(load("my_prs"), "search", search)
        said.append(day.start())   # another session gets there while this one still reads
        return search(*args)

    monkeypatch.setattr(load("my_prs"), "search", slow)
    said.append(day.start())
    assert [bool(line) for line in said] == [True, False]


@pytest.mark.parametrize("over, env", [
    ({"source": "resume"}, {}),
    ({"source": "clear"}, {}),
    ({"source": "compact"}, {}),
    ({"source": "fork"}, {}),
    ({}, {"CLAUDE_CODE_SESSION_ATTENDED": "0"}),                  # headless: `claude -p`
    ({}, {"CLAUDE_CODE_SESSION_ATTENDED": ""}),                   # another program than Claude Code
    ({}, {"CLAUDE_JOB_DIR": "jobs/1"}),                           # background: `claude --bg`
    ({}, APP),                                                    # maybe a script's: what started it can't be seen
    ({"session_id": "another"}, {}),                              # another program, started from a Claude Code session
])
def test_nobody_would_read_it(day, world, monkeypatch, over, env):
    (world.tmp / "transcript.jsonl").touch()
    with monkeypatch.context() as other:
        for name, value in env.items():
            other.setenv(name, value)
        assert day.start(**over) == "" and day.reads == 0
    assert day.start()   # and the day's line is still to come


@pytest.fixture
def app(world, day, started, load, monkeypatch):
    """A session in the Claude app. `app.prompt_after`: the seconds until the user's first prompt, None: there is none."""
    it = SimpleNamespace(prompt_after=0, waited=0, env={**APP, "CLAUDE_PID": started({"HOME": "/"})})

    def sleep(seconds):
        it.waited += seconds
        begin()

    def begin():
        if it.prompt_after is not None and it.waited >= it.prompt_after:
            (world.tmp / "transcript.jsonl").touch()

    def start():
        begin()
        with monkeypatch.context() as here:
            for name, value in it.env.items():
                here.setenv(name, value)
            return day.start()
    monkeypatch.setattr(load("nudge").time, "sleep", sleep)
    it.start = start
    return it


@pytest.mark.parametrize("after", [0, 6])
def test_a_session_in_the_app_gets_the_line_with_its_first_prompt(day, app, after):
    app.prompt_after = after
    assert "\n3 PRs wait" in app.start()
    assert app.waited == after
    assert not day.start()   # it was the line of the day


def test_the_empty_session_that_the_app_s_server_opens_does_not_use_up_the_day(day, app):
    """`claude remote-control` opens one each time it starts, such as when the computer does."""
    app.prompt_after = None
    assert app.start() == "" and day.reads == 0
    assert app.waited <= 60
    assert day.start()   # the line is still to come, in the session that the user works in


def test_no_wait_once_the_line_was_said(day, app):
    assert day.start()
    app.prompt_after = None
    assert app.start() == "" and app.waited == 0


def test_a_script_that_an_app_session_runs_does_not_get_it(day, app, started):
    app.env["CLAUDE_PID"] = started({**APP, "CLAUDE_CODE_CHILD_SESSION": "1"})
    assert app.start() == "" and day.reads == 0
    assert day.start()


@pytest.mark.parametrize("origin", [
    "git@github.com:example/app.git",
    "https://github.com/Example/App",
    "ssh://git@github.com/example/app.git/",
    "git@github-second-account:example/app.git",
])
def test_not_in_a_repo_of_a_group_that_is_off(day, world, origin):
    world.settings(user=GROUPS)
    assert day.start(cwd=clone(world, origin)) == "" and day.reads == 0
    assert day.start()   # and the day's line is still to come, here outside of every repo


@pytest.mark.parametrize("origin", [
    "https://github.com/octocat/hello.git",
    "https://github.com/octocat/shared.git",                      # in both groups, and one of them is on
    "https://github.com/hubot/tools.git",                         # in no group
])
def test_in_every_other_repo(day, world, origin):
    world.settings(user=GROUPS)
    assert day.start(cwd=clone(world, origin))


def test_without_groups_every_repo_is_on(day, world):
    assert day.start(cwd=clone(world, "https://github.com/example/app.git"))


def test_a_failed_read_says_nothing_and_leaves_the_day_open(day, load, monkeypatch, capsys):
    def fail(*args):
        raise load("ship").Fail("no answer")
    with monkeypatch.context() as broken:
        broken.setattr(load("my_prs"), "search", fail)
        with pytest.raises(load("ship").Fail):
            day.start()
    assert capsys.readouterr().out == ""
    assert day.start()


# From here on the hook itself: the line in hooks.json, run the way Claude Code runs it.

[ENTRY] = json.loads((MODULE / "hooks/hooks.json").read_text())["hooks"]["SessionStart"]
[HOOK] = ENTRY["hooks"]


def hook(world, **over):
    path = os.pathsep.join((os.path.dirname(sys.executable), os.environ["PATH"]))   # `python3` is the one of the tests
    given = {"input": json.dumps(event(world)), "CLAUDE_PLUGIN_ROOT": str(MODULE), "PATH": path, **over}
    ran = subprocess.run(["/bin/sh", "-c", HOOK["command"]], input=given.pop("input"), text=True, capture_output=True,
                         timeout=30, env={**os.environ, **given})
    return ran.returncode, ran.stdout, ran.stderr


@pytest.fixture
def github(world, node):
    """Two PRs that wait only for a yes, and a draft."""
    page = {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": [node(7), node(8), node(9, isDraft=True)]}
    world.answers([{"data": {"search": page}}], "graphql")


def test_the_session_does_not_wait_for_the_hook():
    assert HOOK["async"] is True


def test_the_hook_counts_what_the_list_counts(world, github):
    code, out, err = hook(world)
    assert (code, err) == (0, "")
    assert "\n2 PRs wait only for your yes" in json.loads(out)["hookSpecificOutput"]["additionalContext"]
    assert "2 wait only for your yes" in world.run("list").stdout


def test_the_hook_in_a_session_in_the_app(world, github, app):
    code, out, err = hook(world, **app.env, input=json.dumps(event(world, transcript_path=__file__)))
    assert (code, err) == (0, "")
    assert "\n2 PRs wait only for your yes" in json.loads(out)["hookSpecificOutput"]["additionalContext"]


def test_the_hook_is_silent_when_github_fails(world):
    world.answers("", err="HTTP 502", rc=1)
    assert hook(world) == (0, "", "")
    assert world.asked()


@pytest.mark.parametrize("broken", [
    {"input": "{"},
    {"CLAUDE_PLUGIN_ROOT": "gone"},
    {"PATH": "gone"},                                             # no python3
])
def test_the_hook_is_silent_when_it_can_not_run(world, github, broken):
    assert hook(world, **broken) == (0, "", "")
