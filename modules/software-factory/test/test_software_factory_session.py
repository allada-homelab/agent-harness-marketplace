"""scripts/session.py: what kind of session this runs in. What follows from it is in the tests of the hook and the nudge."""
import pytest
from test_software_factory_last_prompt import APP, JOB

OPEN = {"CLAUDE_CODE_SESSION_ATTENDED": "1"}


@pytest.mark.parametrize("env, kind, of_a_command", [   # `of_a_command`: when a command of a session started it
    (OPEN, "terminal", "terminal"),
    ({**JOB, **OPEN}, "background", "background"),
    (JOB, "background", "script"),
    ({**JOB, **APP}, "background", "script"),
    (APP, "app", "script"),
    ({"CLAUDE_CODE_SESSION_ATTENDED": "0"}, "script", "script"),
    ({}, None, None),
])
def test_the_kind_of_session(world, load, monkeypatch, started, env, kind, of_a_command):
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    for born, its in (({"HOME": "/"}, kind), ({**env, "CLAUDE_CODE_CHILD_SESSION": "1"}, of_a_command)):
        monkeypatch.setenv("CLAUDE_PID", started(born))
        assert load("session").kind() == its


@pytest.mark.parametrize("pid", [{}, {"CLAUDE_PID": "none"}], ids=["not given", "not to be read"])
def test_where_it_can_not_be_told(world, load, monkeypatch, pid):
    for name, value in {**APP, **pid}.items():
        monkeypatch.setenv(name, value)
    assert load("session").kind() is None
