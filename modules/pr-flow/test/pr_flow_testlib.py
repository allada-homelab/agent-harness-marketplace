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


def popen(*args, cwd):
    """Start pr-flow.py without waiting, for tests that race several invocations."""
    return subprocess.Popen([sys.executable, str(SCRIPT), *args], cwd=cwd, env=_base_env(), text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def run(*args, cwd, env=None, replay=None, input=None):
    """Run pr-flow.py with a fake gh. `replay` is a dict of canned responses for fake_gh.py."""
    e = _base_env()
    if replay is not None:
        p = cwd / ".gh-replay.json"
        p.write_text(json.dumps(replay))
        e["FAKE_GH_REPLAY"] = str(p)
        e["FAKE_GH_LOG"] = str(cwd / ".gh-log")
    if env:
        e.update(env)
    return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=cwd, env=e, text=True, capture_output=True,
                          input=input)
