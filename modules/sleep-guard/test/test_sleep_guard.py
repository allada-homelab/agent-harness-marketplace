import json
import subprocess
import sys
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[1] / "hooks" / "sleep_guard.py"


def run(command, tool="Bash", **extra):
    ev = {"session_id": "s", "cwd": "/", "hook_event_name": "PreToolUse", "tool_name": tool,
          "tool_input": {"command": command, **extra}}
    return subprocess.run([sys.executable, str(HOOK)], input=json.dumps(ev), text=True, capture_output=True)


@pytest.mark.parametrize("command", [
    "sleep 60 && kubectl get pods",
    "sleep 90",
    "  sleep 5; curl -s localhost:8080/health",
    "sleep 1m && echo done",
    "sleep 7.5\ncat log",
    "cd /srv/app && sleep 30 && docker ps",
    "cd 'my dir'; cd sub && sleep 55; tail -5 out.log",
])
def test_blocks_foreground_polling_sleep(command):
    p = run(command)
    assert p.returncode == 2
    assert "until <check>" in p.stderr and "Background subagent" in p.stderr and "job_output` is a tool" in p.stderr


@pytest.mark.parametrize("command", [
    "sleep 2 && curl localhost:8080",                      # settle delay under the threshold
    "sleep 4.9",
    "sleep 30 &",                                          # already backgrounded
    "timeout 300 bash -c 'until curl -sf x; do sleep 5; done'",
    "kubectl apply -f x.yaml; sleep 10; kubectl get pods",  # not the opening command
    "echo sleep 60",
    "sleepy 60",
    "cd /tmp && ls",
])
def test_allows_everything_else(command):
    p = run(command)
    assert p.returncode == 0 and p.stderr == ""


@pytest.mark.parametrize("command", [
    "cd /tmp/x; until grep -q '^rc=' gate.log; do sleep 5; done; tail -8 gate.log",
    "while true; do curl -sf localhost:8080 && break; sleep 2; done",
    "gh pr view 1 && until gh pr checks 1; do sleep 30; done",
    "while ! test -f out.json\ndo\n  sleep 1\ndone",
])
def test_blocks_unbounded_poll_loop(command):
    p = run(command)
    assert p.returncode == 2
    assert "no `timeout`" in p.stderr and "for i in $(seq 60)" in p.stderr


@pytest.mark.parametrize("command", [
    "timeout 300 bash -c 'until curl -sf x; do sleep 5; done'",
    "timeout -k 5 10m sh -c 'while ! test -f a; do sleep 1; done'",
    "for i in $(seq 60); do gh pr checks 1 && break; sleep 5; done",  # bounded count
    "while read -r f; do echo \"$f\"; done < list.txt",               # no sleep: not a poll
    "git log --grep while; sleep 2",
])
def test_allows_bounded_or_non_polling_loops(command):
    p = run(command)
    assert p.returncode == 0 and p.stderr == ""


def test_background_poll_loop_passes():
    assert run("until grep -q done log; do sleep 5; done", run_in_background=True).returncode == 0


def test_background_flag_and_other_tools_pass():
    assert run("sleep 60 && echo", run_in_background=True).returncode == 0
    assert run("sleep 60", tool="Edit").returncode == 0


def test_monitor_calls_arrive_under_their_own_name_and_pass():
    hooks = json.loads((HOOK.parent / "hooks.json").read_text())["hooks"]["PreToolUse"]
    assert [h["matcher"] for h in hooks] == ["Bash|Monitor"]   # with "Bash" alone they arrive as Bash
    assert run("while true; do gh pr checks 1; sleep 30; done", tool="Monitor").returncode == 0


def test_bad_stdin_fails_open():
    p = subprocess.run([sys.executable, str(HOOK)], input="{not json", text=True, capture_output=True)
    assert p.returncode == 0
