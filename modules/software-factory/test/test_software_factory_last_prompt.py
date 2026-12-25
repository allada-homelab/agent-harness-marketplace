"""hooks/last-prompt: only what the user typed counts as their prompt."""
import json
import os
import subprocess
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parent.parent / "hooks" / "last-prompt"
NOTICE = '[Cross-session idle notice] "EX-12", which you asked to be notified about, is idle now'


@pytest.fixture
def types(world, monkeypatch):
    """types("hi"): whether the hook noted a prompt; it says nothing and never fails, or it would hold up the prompt."""
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ATTENDED", raising=False)
    monkeypatch.delenv("CLAUDE_JOB_DIR", raising=False)

    def run(said):
        done = subprocess.run([HOOK], input=said, text=True, capture_output=True, timeout=30, env={**os.environ})
        assert (done.returncode, done.stdout, done.stderr) == (0, "", "")
        return (world.state / "last-prompt").exists()
    return run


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
    ('{"session_id": "s1"}', True),
    ("not json", True),
])
def test_only_what_the_user_typed_counts(types, world, said, typed):
    world.state.mkdir()
    assert types(said) is typed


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
    ({"CLAUDE_CODE_SESSION_ATTENDED": "0", "CLAUDE_JOB_DIR": "/jobs/1"}, True),   # the user may have opened it
])
def test_the_prompt_of_a_script_is_not_typed(types, world, monkeypatch, env, typed):
    world.state.mkdir()
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    assert types(prompt("write the notes of the week")) is typed


def test_a_new_prompt_moves_the_time(types, world):
    world.state.mkdir()
    types(prompt("hi"))
    os.utime(world.state / "last-prompt", (1, 1))
    types(prompt("hi again"))
    assert (world.state / "last-prompt").stat().st_mtime > 1


def test_nobody_who_does_not_use_the_factory_gets_its_folder(types, world):
    assert types(prompt("hi")) is False
    assert not world.state.exists()
