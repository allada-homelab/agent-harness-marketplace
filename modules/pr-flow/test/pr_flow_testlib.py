import json
import os
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "pr-flow" / "pr-flow.py"
FAKE_GH = Path(__file__).resolve().parent / "fake_gh.py"


def git(*args, cwd, input=None):
    return subprocess.run(["git", *args], cwd=cwd, check=True, text=True, capture_output=True,
                          input=input).stdout.strip()


def from_the_other_side(root):
    """The clone as the other side of a dev container sees it: the same folder at a path that git's records do not have.
    `.rename(root)` on what this returns goes back."""
    there = root.parent / "other-side" / root.name
    there.parent.mkdir(exist_ok=True)
    return root.rename(there)


def gh_calls(cwd):
    """The argv of every fake-gh call a `run(..., cwd=cwd, replay=...)` made."""
    return [json.loads(l) for l in (cwd / ".gh-log").read_text().splitlines()]


def _base_env():
    # PR_FLOW_DEVC names no executable by default, so teardown never reaches a real devc/docker.
    # LOCAL_WORKSPACE_FOLDER is dropped so a run inside a dev container tests the host behavior.
    env = {k: v for k, v in os.environ.items() if k != "LOCAL_WORKSPACE_FOLDER"}
    return dict(env, PR_FLOW_GH=str(FAKE_GH), PR_FLOW_SLEEP="0", PR_FLOW_DEVC="pr-flow-test-no-devc",
                PR_FLOW_DOCKER="pr-flow-test-no-docker",
                XDG_CONFIG_HOME="/nonexistent")  # the machine's own private-words list must not reach a test


def popen(*args, cwd, **kw):
    """Start pr-flow.py without waiting. Keywords as for `run`."""
    return subprocess.Popen([sys.executable, str(SCRIPT), *args], cwd=cwd, env=_env(cwd, **kw), text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def run(*args, cwd, input=None, **kw):
    """Run pr-flow.py with a fake gh. `replay` is a dict of canned responses for fake_gh.py, `events` the steps of its
    `gh event listen`."""
    return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=cwd, env=_env(cwd, **kw), text=True,
                          capture_output=True, input=input)


def _env(cwd, env=None, replay=None, events=None):
    e = _base_env()
    if replay is not None:
        p = cwd / ".gh-replay.json"
        p.write_text(json.dumps(replay))
        e["FAKE_GH_REPLAY"] = str(p)
        e["FAKE_GH_LOG"] = str(cwd / ".gh-log")
    if events is not None:
        e["FAKE_GH_EVENTS"] = str(cwd / ".gh-events")
        (cwd / ".gh-events").write_text(json.dumps(events))
    return dict(e, **(env or {}))
