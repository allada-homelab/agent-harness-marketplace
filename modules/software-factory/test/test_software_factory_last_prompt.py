"""hooks/last-prompt: only what the user typed counts as their prompt."""
import json
import os
import subprocess
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parent.parent / "hooks" / "last-prompt"
APP = {"CLAUDE_CODE_SESSION_ATTENDED": "0", "CLAUDE_CODE_BRIDGE_MCP_CARRIER": "1"}   # the user drives it from the app
JOB = {"CLAUDE_CODE_SESSION_ATTENDED": "0", "CLAUDE_JOB_DIR": "/jobs/1"}             # the user may have opened it
NOTICE = '[Cross-session idle notice] "EX-12", which you asked to be notified about, is idle now'


@pytest.fixture
def types(world, monkeypatch):
    """types("hi"): whether the hook noted a prompt; it says nothing and never fails, or it would hold up the prompt."""
    for name in [*os.environ]:   # the tests may run in a session of any kind
        if name.startswith("CLAUDE_"):
            monkeypatch.delenv(name)

    def run(said, env=None):
        done = subprocess.run([HOOK], input=said, text=True, capture_output=True, timeout=30,
                              env={**os.environ, **(env or {})})
        assert (done.returncode, done.stdout, done.stderr) == (0, "", "")
        return (world.state / "last-prompt").exists()
    return run


@pytest.fixture
def started():
    """started(env): the id of a program that runs and was started with only these variables."""
    running = []

    def start(env):
        running.append(subprocess.Popen(["sleep", "60"], env=env))
        return str(running[-1].pid)
    yield start
    for one in running:
        one.kill()
        one.wait()


def prompt(text):
    return json.dumps({"session_id": "s1", "hook_event_name": "UserPromptSubmit", "prompt": text})


@pytest.mark.parametrize("said, typed", [
    (prompt("start the next one"), True),
    (prompt("why did this come?\n<task-notification>\n"), True),
    (prompt("<task-notification>\n<task-id>b1</task-id>\n</task-notification>"), False),
    (prompt('Another Claude session sent a message:\n<agent-message from="a1">\ndone\n</agent-message>'), False),
    (prompt('Another Claude session sent a message:\n<cross-session-message from="s2">\nhi\n</cross-session-message>'),
     False),
    (prompt('<agent-message from="a1">\ndone\n</agent-message>'), False),
    (prompt('<cross-session-message from="s2">\nhi\n</cross-session-message>'), False),
    (prompt(NOTICE), False),
    (prompt("Your claude.ai usage limit has reset. Continue the task you were working on"), False),
    (prompt("Your claude.ai usage is available again before the usage-limit reset. Continue the task"), False),
    (prompt("Continue from where you left off."), False),
    ('{"session_id": "s1"}', True),
    ("not json", True),
])
@pytest.mark.parametrize("env", [{}, APP], ids=["terminal", "app"])
def test_only_what_the_user_typed_counts(types, world, env, said, typed):
    world.state.mkdir()
    assert types(said, env) is typed


def test_what_starts_a_worker_is_not_typed(types, world, load):
    """The main session writes it, as the first prompt of the worker's own session."""
    world.state.mkdir()
    assert types(prompt(load("workers").LEAD.format(key="EX-12", title="Say hello"))) is False


def test_what_the_plugin_says_after_a_turn_that_broke_off_is_not_typed(types, world, load):
    world.state.mkdir()
    said = load("reads").GO_ON
    assert types(prompt(said)) is False
    assert types(prompt(f"The software-factory plugin sent a message:\n{said}")) is False


@pytest.mark.parametrize("env, typed", [
    ({"CLAUDE_CODE_SESSION_ATTENDED": "1"}, True),
    ({"CLAUDE_CODE_SESSION_ATTENDED": "0"}, False),                             # a script's `claude -p`
    (JOB, True),
])
def test_the_prompt_of_a_script_is_not_typed(types, world, env, typed):
    world.state.mkdir()
    assert types(prompt("write the notes of the week"), env) is typed


@pytest.mark.skipif(not Path("/proc/self/environ").exists(), reason="only Linux shows what a program was started with")
@pytest.mark.parametrize("env", [JOB, APP], ids=["background", "app"])
def test_a_script_that_such_a_session_runs_is_not_the_user(types, world, started, env):
    """Its `claude -p` has the variables of the session, whose own Claude Code no command of a session started."""
    world.state.mkdir()
    script, session = started({**env, "CLAUDE_CODE_CHILD_SESSION": "1"}), started({"HOME": "/"})
    assert types(prompt("write the notes of the week"), {**env, "CLAUDE_PID": script}) is False
    assert types(prompt("write the notes of the week"), {**env, "CLAUDE_PID": session}) is True


def test_a_new_prompt_moves_the_time(types, world):
    world.state.mkdir()
    types(prompt("hi"))
    os.utime(world.state / "last-prompt", (1, 1))
    types(prompt("hi again"))
    assert (world.state / "last-prompt").stat().st_mtime > 1


def test_nobody_who_does_not_use_the_factory_gets_its_folder(types, world):
    assert types(prompt("hi")) is False
    assert not world.state.exists()
