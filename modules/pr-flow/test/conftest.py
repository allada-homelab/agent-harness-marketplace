import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pr_flow_testlib import git  # noqa: E402


@pytest.fixture
def repo(tmp_path):
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", origin], check=True)
    main_root = tmp_path / "repo"
    subprocess.run(["git", "clone", "-q", str(origin), str(main_root)], check=True)
    # info/exclude is shared by every linked worktree — ignore the fake-gh test double's
    # debug artifacts everywhere so they never count as "dirty" for teardown's git status check.
    with (main_root / ".git" / "info" / "exclude").open("a") as f:
        f.write(".gh-log\n.gh-replay.json\n")
    git("config", "user.email", "t@example.com", cwd=main_root)
    git("config", "user.name", "t", cwd=main_root)
    git("config", "pr-flow.strictOpen", "true", cwd=main_root)
    (main_root / "README.md").write_text("hello\n")
    git("add", "README.md", cwd=main_root)
    git("commit", "-q", "-m", "init", cwd=main_root)
    git("push", "-q", "-u", "origin", "main", cwd=main_root)
    git("remote", "set-head", "origin", "main", cwd=main_root)
    return main_root, origin
