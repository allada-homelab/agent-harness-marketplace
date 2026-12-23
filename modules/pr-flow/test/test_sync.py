import subprocess

import pytest
from pr_flow_testlib import git, run

URL = "https://github.com/o/r/pull/"


def commit(wt, name, text, message=None):
    (wt / name).write_text(text)
    git("add", name, cwd=wt)
    git("commit", "-q", "-m", message or f"{name}: {text.strip()[:20]}", cwd=wt)
    return git("rev-parse", "HEAD", cwd=wt)


def layer(root, slug, base="main", **files):
    """A pushed branch feat/<slug> on `base`, in its worktree, with one commit per file."""
    r = run("start", slug, "--base", base, cwd=root)
    assert r.returncode == 0, r.stderr
    wt = root / ".claude" / "worktrees" / f"feat-{slug}"
    for name, text in files.items():
        commit(wt, name, text)
    git("push", "-q", "-u", "origin", f"feat/{slug}", cwd=wt)
    return wt


def on_main(root, name, text):
    commit(root, name, text)
    git("push", "-q", "origin", "main", cwd=root)


def row(n, head, base="main", author="me", fork=False):
    return {"number": n, "url": f"{URL}{n}", "headRefName": head, "baseRefName": base, "isCrossRepository": fork,
            "author": {"login": author}}


def tip(origin, branch):
    return git("rev-parse", f"refs/heads/{branch}", cwd=origin)


def subjects(root, span):
    return git("log", "--reverse", "--format=%s", span, cwd=root).splitlines()


def backups(root):
    return git("for-each-ref", "--format=%(refname) %(objectname)", "refs/pr-flow-backup", cwd=root).splitlines()


def sync(root, *args, **replay):
    return run("sync", *args, cwd=root, replay=replay)


@pytest.fixture
def stack(repo):
    """a <- b <- c, one commit each, and a main that moved on."""
    root, origin = repo
    wts = {"a": layer(root, "a", a="a\n"), "b": layer(root, "b", "feat/a", b="b\n"), "c": layer(root, "c", "feat/b", c="c\n")}
    on_main(root, "news", "news\n")
    return root, origin, wts, [row(1, "feat/a"), row(2, "feat/b", "feat/a"), row(3, "feat/c", "feat/b")]


def test_sync_merges_the_base_in_and_pushes_without_a_rewrite(repo):
    root, origin = repo
    wt = layer(root, "w", w="w\n")
    old = tip(origin, "feat/w")
    on_main(root, "news", "news\n")
    r = sync(root, "w", open_prs=[row(1, "feat/w")])
    assert r.returncode == 0, r.stderr
    new = tip(origin, "feat/w")
    assert git("rev-parse", f"{new}^1", f"{new}^2", cwd=root).split() == [old, tip(origin, "main")]
    assert git("rev-parse", "HEAD", cwd=wt) == new and (wt / "news").exists() and not git("status", "--porcelain", cwd=wt)
    assert backups(root) == []
    assert "already up to date" in sync(root, "w", open_prs=[row(1, "feat/w")]).stdout


@pytest.mark.parametrize("args", [[], ["--rebase"]])
def test_sync_changes_nothing_at_a_conflict_and_names_the_files(repo, args):
    root, origin = repo
    wt = layer(root, "w", same="mine\n")
    on_main(root, "same", "theirs\n")
    old = tip(origin, "feat/w")
    r = sync(root, "w", *args, open_prs=[row(1, "feat/w")])
    assert r.returncode == 11, r.stderr
    assert "same" in r.stdout and str(wt) in r.stdout and ("git rebase --onto" if args else "git merge origin/main") in r.stdout
    assert tip(origin, "feat/w") == old == git("rev-parse", "HEAD", cwd=wt) and not git("status", "--porcelain", cwd=wt)


def test_sync_of_a_stack_needs_the_go_and_changes_nothing_without_it(stack):
    root, origin, _, prs = stack
    before = [tip(origin, f"feat/{b}") for b in "abc"]
    r = sync(root, "a", open_prs=prs, stacked={"feat/a": [f"{URL}2"]})
    assert r.returncode == 2 and "sync feat/a --rebase" in r.stderr and f"{URL}3" in r.stderr
    assert [tip(origin, f"feat/{b}") for b in "abc"] == before and backups(root) == []


def test_sync_rebases_the_whole_stack_and_keeps_the_old_commits(stack):
    root, origin, wts, prs = stack
    git("config", "user.name", "somebody else", cwd=root)
    before = {b: tip(origin, f"feat/{b}") for b in "abc"}
    r = sync(root, "a", "--rebase", open_prs=prs)
    assert r.returncode == 0, r.stderr
    assert subjects(origin, "main..feat/c") == ["a: a", "b: b", "c: c"]
    assert subjects(origin, "feat/a..feat/b") == ["b: b"]
    for b, wt in wts.items():
        assert git("rev-parse", "HEAD", cwd=wt) == tip(origin, f"feat/{b}") != before[b]
        assert not git("status", "--porcelain", cwd=wt)
    assert git("log", "-1", "--format=%an %cn", "feat/c", cwd=origin) == "t somebody else"
    assert sorted(line.split()[1] for line in backups(root)) == sorted(before.values())


def test_sync_stops_at_the_first_conflict_and_goes_on_after_it_is_resolved(stack):
    root, origin, wts, prs = stack
    on_main(root, "b", "main has its own b\n")
    old_b, old_c = tip(origin, "feat/b"), tip(origin, "feat/c")
    r = sync(root, "a", "--rebase", open_prs=prs)
    assert r.returncode == 11, r.stderr
    assert git("merge-base", "--is-ancestor", "main", "feat/a", cwd=origin) == ""
    assert (tip(origin, "feat/b"), tip(origin, "feat/c")) == (old_b, old_c)
    assert f"{URL}2: " in r.stdout and f"not reached: {URL}3" in r.stdout
    by_hand = r.stdout.split(f"{wts['b']}: ")[1].split(", resolve")[0].split()
    p = subprocess.run(by_hand, cwd=wts["b"], capture_output=True, text=True)
    assert p.returncode, "the named command must stop at the same conflict"
    (wts["b"] / "b").write_text("both\n")
    git("add", "b", cwd=wts["b"])
    git("-c", "core.editor=true", "rebase", "--continue", cwd=wts["b"])
    r = sync(root, "b", "--rebase", open_prs=prs)
    assert r.returncode == 0, r.stderr + r.stdout
    assert subjects(origin, "main..feat/c") == ["a: a", "b: b", "c: c"]
    assert git("show", "feat/c:b", cwd=origin) == "both"


def test_sync_leaves_out_the_commits_of_a_squash_merged_pr_below(stack):
    root, origin, wts, prs = stack
    commit(wts["a"], "a", "a, second version\n")
    git("push", "-q", "origin", "feat/a", cwd=wts["a"])
    assert sync(root, "b", "--rebase", open_prs=prs).returncode == 0
    head = tip(origin, "feat/a")
    git("merge", "-q", "--squash", "feat/a", cwd=root)
    git("commit", "-q", "-m", "a, squashed", cwd=root)
    on_main(root, "a", "changed again on main\n")
    git("push", "-q", "origin", "--delete", "feat/a", cwd=root)
    r = sync(root, "b", "--rebase", open_prs=[row(2, "feat/b"), prs[2]], merged_heads=[head])
    assert r.returncode == 0, r.stderr + r.stdout
    assert subjects(origin, "main..feat/c") == ["b: b", "c: c"]


@pytest.mark.parametrize("other", [{"author": "them"}, {"fork": True}])
def test_sync_leaves_a_pr_that_is_not_the_users_alone(stack, other):
    root, origin, _, prs = stack
    old = tip(origin, "feat/b"), tip(origin, "feat/c")
    r = sync(root, "a", "--rebase", open_prs=[prs[0], row(2, "feat/b", "feat/a", **other), prs[2]])
    assert r.returncode == 0, r.stderr
    assert (tip(origin, "feat/b"), tip(origin, "feat/c")) == old and f"left alone: {URL}2" in r.stderr


def test_sync_takes_what_somebody_pushed_and_refuses_when_both_sides_have_work(repo, tmp_path):
    root, origin = repo
    wt = layer(root, "w", w="w\n")
    other = tmp_path / "other"
    subprocess.run(["git", "clone", "-q", "-b", "feat/w", str(origin), str(other)], check=True)
    git("config", "user.email", "o@example.com", cwd=other)
    git("config", "user.name", "o", cwd=other)
    commit(other, "theirs", "theirs\n")
    git("push", "-q", "origin", "feat/w", cwd=other)
    on_main(root, "news", "news\n")
    assert sync(root, "w", open_prs=[row(1, "feat/w")]).returncode == 0
    assert (wt / "theirs").exists() and (wt / "news").exists()
    git("pull", "-q", "--ff-only", cwd=other)
    commit(other, "theirs", "more\n")
    git("push", "-q", "origin", "feat/w", cwd=other)
    commit(wt, "mine", "mine\n")
    old = tip(origin, "feat/w")
    for args in [], ["--rebase"]:
        r = sync(root, "w", *args, open_prs=[row(1, "feat/w")])
        assert r.returncode == 2 and "each have commits the other lacks" in r.stderr
    assert tip(origin, "feat/w") == old


def test_sync_refuses_to_move_a_branch_under_uncommitted_changes(repo):
    root, origin = repo
    wt = layer(root, "w", w="w\n")
    on_main(root, "news", "news\n")
    old = tip(origin, "feat/w")
    (wt / "w").write_text("not committed\n")
    r = sync(root, "w", open_prs=[row(1, "feat/w")])
    assert r.returncode == 2 and "uncommitted changes" in r.stderr
    assert tip(origin, "feat/w") == old and (wt / "w").read_text() == "not committed\n"


def test_sync_stops_when_a_rebase_would_lose_what_a_merge_commit_holds(repo):
    root, origin = repo
    wt = layer(root, "w", w="w\n")
    on_main(root, "news", "news\n")
    git("fetch", "-q", "origin", cwd=wt)
    git("merge", "-q", "--no-ff", "--no-commit", "origin/main", cwd=wt)
    (wt / "only-in-the-merge").write_text("x\n")
    git("add", "only-in-the-merge", cwd=wt)
    git("commit", "-q", "-m", "merge main", cwd=wt)
    git("push", "-q", "origin", "feat/w", cwd=wt)
    on_main(root, "more", "more\n")
    old = tip(origin, "feat/w")
    r = sync(root, "w", "--rebase", open_prs=[row(1, "feat/w")])
    assert r.returncode == 11 and "would lose a change" in r.stdout and tip(origin, "feat/w") == old


@pytest.mark.parametrize("branch", ["main", "nope"])
def test_sync_refuses_a_branch_that_is_not_a_prs(repo, branch):
    root, _ = repo
    assert sync(root, branch, open_prs=[]).returncode == 2
