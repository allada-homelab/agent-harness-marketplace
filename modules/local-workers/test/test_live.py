"""Opt-in check against the real pi: set LW_LIVE_TESTS=1."""

import os
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(not os.environ.get("LW_LIVE_TESTS"), reason="hits the real pi; set LW_LIVE_TESTS=1")

PLUGIN = Path(__file__).resolve().parent.parent


def test_real_pi_run_answers_and_resumes(tmp_path):
    env = {**os.environ, "XDG_STATE_HOME": str(tmp_path)}
    run = [str(PLUGIN / "bin" / "pi-run"), "--read-only", "--timeout", "300"]
    first = subprocess.run([*run, "Read README.md in this directory. Reply with only its first heading, verbatim."],
                           cwd=PLUGIN, env=env, capture_output=True, text=True, timeout=330)
    assert first.returncode == 0, first.stderr
    assert "local-workers" in first.stdout
    session = first.stderr.split("pi-run: session ")[1].split()[0]
    again = subprocess.run([*run, "--session", session, "What heading did you just quote? Reply with it only."],
                           cwd=tmp_path, env=env, capture_output=True, text=True, timeout=330)
    assert again.returncode == 0, again.stderr
    assert "local-workers" in again.stdout
