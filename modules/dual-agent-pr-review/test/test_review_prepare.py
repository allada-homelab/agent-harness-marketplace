"""Adapter so check.sh's pytest runs the bash suite beside this file (what
`dual_review.sh prepare` records about a PR); the cases live in review_prepare.sh."""
import subprocess
from pathlib import Path


def test_review_prepare_suite():
    suite = Path(__file__).with_name("review_prepare.sh")
    result = subprocess.run(["bash", str(suite)], capture_output=True, text=True, timeout=300)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "0 failed" in result.stdout
