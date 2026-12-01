"""Adapter so check.sh's pytest runs the bash suite beside this file (brief
rendering by `dual_review.sh render`); the cases live in render.sh."""
import subprocess
from pathlib import Path


def test_render_suite():
    suite = Path(__file__).with_name("render.sh")
    result = subprocess.run(["bash", str(suite)], capture_output=True, text=True, timeout=300)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "0 failed" in result.stdout
