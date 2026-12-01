import json

import pytest
from pr_flow_testlib import git, run


def gh_calls(root):
    return [json.loads(l) for l in (root / ".gh-log").read_text().splitlines()]


def body(wt, text="Why.\n\nVerified by: pytest -q (12 passed)\n"):
    """`--body-file` args for a PR body; by default one that states its verification."""
    p = wt.parent / f"{wt.name}-body.md"
    p.write_text(text)
    return ["--body-file", str(p)]


def test_open_pushes_and_creates_pr(repo):
    root, origin = repo
    assert run("start", "widget", cwd=root).returncode == 0
    wt = root / ".claude" / "worktrees" / "feat-widget"
    (wt / "a.txt").write_text("a\n")
    git("add", "a.txt", cwd=wt)
    git("commit", "-q", "-m", "a", cwd=wt)
    r = run("open", *body(wt), cwd=wt, replay={"pr_url": ""})
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip().splitlines()[-1] == "pr-flow: open ok https://github.com/o/r/pull/7"
    assert git("rev-parse", "feat/widget", cwd=origin)  # pushed
    assert any(c[:2] == ["pr", "create"] for c in gh_calls(wt))


def test_open_refuses_branch_with_no_commits(repo):
    root, origin = repo
    assert run("start", "widget", cwd=root).returncode == 0
    wt = root / ".claude" / "worktrees" / "feat-widget"
    r = run("open", cwd=wt, replay={"pr_url": ""})
    assert r.returncode == 2
    assert "no commits ahead of origin/main" in r.stderr
    assert not git("ls-remote", "--heads", str(origin), "feat/widget", cwd=root)  # nothing pushed
    assert not (wt / ".gh-log").exists()  # gh never called


def test_open_reuses_existing_pr(repo):
    root, _ = repo
    assert run("start", "widget", cwd=root).returncode == 0
    wt = root / ".claude" / "worktrees" / "feat-widget"
    (wt / "a.txt").write_text("a\n")
    git("add", "a.txt", cwd=wt)
    git("commit", "-q", "-m", "a", cwd=wt)
    r = run("open", cwd=wt, replay={"pr_url": "https://github.com/o/r/pull/3"})
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip().endswith("pull/3")
    assert not any(c[:2] == ["pr", "create"] for c in gh_calls(wt))


def test_open_refuses_protected_branch(repo):
    root, _ = repo
    r = run("open", cwd=root, replay={})
    assert r.returncode == 2
    assert "protected" in r.stderr


def test_open_creates_new_pr_when_existing_is_closed(repo):
    root, _ = repo
    assert run("start", "widget", cwd=root).returncode == 0
    wt = root / ".claude" / "worktrees" / "feat-widget"
    (wt / "a.txt").write_text("a\n")
    git("add", "a.txt", cwd=wt)
    git("commit", "-q", "-m", "a", cwd=wt)
    r = run("open", *body(wt), cwd=wt, replay={"pr_url": "https://github.com/o/r/pull/3", "pr_state": "CLOSED"})
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip().splitlines()[-1] == "pr-flow: open ok https://github.com/o/r/pull/7"
    assert any(c[:2] == ["pr", "create"] for c in gh_calls(wt))


def test_open_uses_recorded_base(repo):
    root, _ = repo
    git("branch", "dev", cwd=root)
    git("push", "-q", "origin", "dev", cwd=root)
    assert run("start", "x", "--base", "dev", cwd=root).returncode == 0
    wt = root / ".claude" / "worktrees" / "feat-x"
    (wt / "a.txt").write_text("a\n")
    git("add", "a.txt", cwd=wt)
    git("commit", "-q", "-m", "a", cwd=wt)
    r = run("open", *body(wt), cwd=wt, replay={"pr_url": ""})
    assert r.returncode == 0, r.stderr
    create = next(c for c in gh_calls(wt) if c[:2] == ["pr", "create"])
    assert "--base" in create and create[create.index("--base") + 1] == "dev"


def test_open_refuses_merged_pr(repo):
    root, _ = repo
    assert run("start", "widget", cwd=root).returncode == 0
    wt = root / ".claude" / "worktrees" / "feat-widget"
    (wt / "a.txt").write_text("a\n")
    git("add", "a.txt", cwd=wt)
    git("commit", "-q", "-m", "a", cwd=wt)
    r = run("open", cwd=wt, replay={"pr_url": "https://github.com/o/r/pull/3", "pr_state": "MERGED"})
    assert r.returncode == 2
    assert "merged" in r.stderr
    assert not any(c[:2] == ["pr", "create"] for c in gh_calls(wt))


def test_open_from_a_fork_qualifies_head_with_owner(repo):
    root, _ = repo
    assert run("start", "fk", cwd=root).returncode == 0
    wt = root / ".claude" / "worktrees" / "feat-fk"
    (wt / "a.txt").write_text("a\n")
    git("add", "a.txt", cwd=wt)
    git("commit", "-q", "-m", "a", cwd=wt)
    r = run("open", *body(wt), cwd=wt, replay={"pr_url": "", "fork_owner": "me"})
    assert r.returncode == 0, r.stderr
    create = next(c for c in gh_calls(wt) if c[:2] == ["pr", "create"])
    assert create[create.index("--head") + 1] == "me:feat/fk"


def test_open_without_title_passes_fill_and_never_prompts(repo):
    wt = committed_worktree(repo, "titled")
    r = run("open", "--draft", *body(wt), cwd=wt, replay={"pr_url": ""})
    assert r.returncode == 0, r.stderr
    create = next(c for c in gh_calls(wt) if c[:2] == ["pr", "create"])
    assert "--fill" in create and "--draft" in create
    assert "Verified by: pytest -q" in create[create.index("--body") + 1]


def test_open_with_title_and_body_does_not_fill(repo):
    wt = committed_worktree(repo, "titled")
    r = run("open", "--title", "My Title", *body(wt), cwd=wt, replay={"pr_url": ""})
    assert r.returncode == 0, r.stderr
    create = next(c for c in gh_calls(wt) if c[:2] == ["pr", "create"])
    assert create[create.index("--title") + 1] == "My Title" and "--fill" not in create


@pytest.mark.parametrize("args", [[], ["--body-file", "BODY"]])
def test_open_refuses_a_new_pr_whose_body_states_no_verification_before_pushing(repo, args):
    root, origin = repo
    wt = committed_worktree(repo, "unverified")
    args = [body(wt, "Just a change.\n")[1] if a == "BODY" else a for a in args]
    r = run("open", "--title", "t", *args, cwd=wt, replay={"pr_url": ""})
    assert r.returncode == 2
    assert "Verified by:" in r.stderr
    assert not git("ls-remote", "--heads", str(origin), "feat/unverified", cwd=root)


def test_open_reads_a_verified_body_from_stdin(repo):
    wt = committed_worktree(repo, "stdin")
    r = run("open", "--title", "t", "--body-file", "-", cwd=wt, replay={"pr_url": ""}, input="Verified by: make test\n")
    assert r.returncode == 0, r.stderr
    create = next(c for c in gh_calls(wt) if c[:2] == ["pr", "create"])
    assert create[create.index("--body") + 1] == "Verified by: make test\n"


def test_open_refuses_merged_pr_before_pushing(repo):
    root, origin = repo
    assert run("start", "already", cwd=root).returncode == 0
    wt = root / ".claude" / "worktrees" / "feat-already"
    (wt / "a.txt").write_text("a\n")
    git("add", "a.txt", cwd=wt)
    git("commit", "-q", "-m", "a", cwd=wt)
    r = run("open", cwd=wt, replay={"pr_url": "https://github.com/o/r/pull/3", "pr_state": "MERGED"})
    assert r.returncode == 2
    assert "merged" in r.stderr
    # Must NOT have pushed/resurrected the branch on origin.
    assert not git("ls-remote", "--heads", str(origin), "feat/already", cwd=root)


def test_open_refuses_detached_head(repo):
    root, _ = repo
    assert run("start", "det", cwd=root).returncode == 0
    wt = root / ".claude" / "worktrees" / "feat-det"
    git("checkout", "-q", "--detach", cwd=wt)
    r = run("open", cwd=wt, replay={})
    assert r.returncode == 2
    assert "detached" in r.stderr


def committed_worktree(repo, slug):
    root, _ = repo
    assert run("start", slug, cwd=root).returncode == 0
    wt = root / ".claude" / "worktrees" / f"feat-{slug}"
    (wt / "a.txt").write_text("a\n")
    git("add", "a.txt", cwd=wt)
    git("commit", "-q", "-m", "a", cwd=wt)
    return wt


def test_open_from_a_fork_finds_its_open_pr_by_owner_qualified_head(repo):
    wt = committed_worktree(repo, "fk2")
    r = run("open", cwd=wt, replay={"pr_url": "https://github.com/up/r/pull/9", "fork_owner": "me",
                                    "pr_head_label": "me:feat/fk2"})
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip().splitlines()[-1] == "pr-flow: open ok https://github.com/up/r/pull/9"
    assert not any(c[:2] == ["pr", "create"] for c in gh_calls(wt))


def test_open_creates_a_pr_when_the_branch_name_was_merged_before(repo):
    wt = committed_worktree(repo, "again")
    r = run("open", *body(wt), cwd=wt, replay={"pr_url": "https://github.com/o/r/pull/3", "pr_state": "MERGED",
                                               "pr_head": "0" * 40})
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip().splitlines()[-1] == "pr-flow: open ok https://github.com/o/r/pull/7"
