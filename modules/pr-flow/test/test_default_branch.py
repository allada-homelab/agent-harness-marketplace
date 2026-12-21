"""A repo whose default branch has none of the well-known names is protected all the same."""
import pytest
from pr_flow_testlib import git, run
from test_hint import fire, guard


@pytest.fixture
def trunk(repo):
    root, origin = repo
    git("branch", "-m", "main", "trunk", cwd=root)
    git("push", "-q", "-u", "origin", "trunk", cwd=root)
    git("symbolic-ref", "HEAD", "refs/heads/trunk", cwd=origin)
    git("push", "-q", "origin", "--delete", "main", cwd=root)
    git("remote", "set-head", "origin", "trunk", cwd=root)
    return root


def test_open_refuses_the_default_branch(trunk):
    r = run("open", cwd=trunk, replay={})
    assert r.returncode == 2 and "protected branch trunk" in r.stderr


def test_start_refuses_the_default_branch_as_a_slug(trunk):
    r = run("start", "trunk", cwd=trunk)
    assert r.returncode == 2 and "trunk is a protected branch name" in r.stderr


def test_teardown_refuses_the_default_branch(trunk):
    r = run("teardown", "trunk", cwd=trunk, replay={})
    assert r.returncode == 2 and "trunk is protected" in r.stderr
    assert git("rev-parse", "--verify", "trunk", cwd=trunk)


def test_watch_on_the_default_branch_names_the_worktree_commands(trunk):
    r = run("watch", cwd=trunk, replay={})
    assert r.returncode == 2 and "trunk has no PR to watch" in r.stderr


def test_hook_guards_the_main_checkout_on_the_default_branch(trunk, tmp_path):
    rc, err = guard(trunk, "git commit -m x")
    assert rc == 2 and "pr-flow start" in err
    assert guard(trunk, "git status")[0] == 0
    hint = fire(tmp_path, trunk / "README.md")
    assert hint and "trunk" in hint


def test_hook_stays_silent_on_a_feature_branch_of_a_trunk_repo(trunk, tmp_path):
    git("switch", "-q", "-c", "feat/x", cwd=trunk)
    assert guard(trunk, "git commit -m x")[0] == 0
    assert fire(tmp_path, trunk / "README.md") is None
