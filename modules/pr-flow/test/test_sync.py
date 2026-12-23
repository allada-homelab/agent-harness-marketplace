import shutil
import subprocess

import pytest
from pr_flow_testlib import git, run

URL = "https://github.com/o/r/pull/"


def commit(wt, name, text, message=None):
    (wt / name).parent.mkdir(exist_ok=True)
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


def resolve(wt, said, name):
    """Run the rebase that `sync` named for this worktree and resolve its conflict in file `name`."""
    p = subprocess.run(said.split(f"{wt}: ")[1].split(", resolve")[0].split(), cwd=wt, capture_output=True, text=True)
    assert p.returncode, "the named command must stop at the same conflict"
    (wt / name).write_text("both\n")
    git("add", name, cwd=wt)
    git("-c", "core.editor=true", "rebase", "--continue", cwd=wt)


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
    resolve(wts["b"], r.stdout, "b")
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


def merge_with_an_edit(wt):
    git("fetch", "-q", "origin", cwd=wt)
    git("merge", "-q", "--no-ff", "--no-commit", "origin/main", cwd=wt)
    commit(wt, "only-in-the-merge", "x\n", "merge main")
    git("push", "-q", "origin", "feat/w", cwd=wt)


@pytest.mark.parametrize("whole_conflicts", [False, True])
def test_sync_stops_when_a_rebase_would_lose_what_a_merge_commit_holds(repo, whole_conflicts):
    root, origin = repo
    on_main(root, "v", "one\n")
    wt = layer(root, "w", v="two\n")
    commit(wt, "v", "three\n")
    on_main(root, "news", "news\n")
    merge_with_an_edit(wt)
    on_main(root, *(("v", "two\n") if whole_conflicts else ("more", "more\n")))   # main took the first commit as its own
    old = tip(origin, "feat/w")
    r = sync(root, "w", "--rebase", open_prs=[row(1, "feat/w")])
    assert r.returncode == 11 and "would lose a change" in r.stdout and tip(origin, "feat/w") == old
    sha = r.stdout.split("git show --remerge-diff ")[1].split(")")[0]
    assert "only-in-the-merge" in git("show", "--remerge-diff", sha, cwd=wt)


def test_sync_never_guesses_about_commits_that_left_the_branch_below(repo):
    # A PR split in two: a2 moves from feat/a up into feat/b. A commit amended out of feat/a looks the same.
    root, origin = repo
    a = layer(root, "a", a1="a1\n", a2="a2\n")
    b = layer(root, "b", "feat/a", b1="b1\n")
    git("reset", "-q", "--hard", "HEAD~1", cwd=a)
    git("push", "-q", "--force-with-lease", "origin", "feat/a", cwd=a)
    on_main(root, "news", "news\n")
    old, prs = tip(origin, "feat/b"), [row(1, "feat/a"), row(2, "feat/b", "feat/a")]
    r = sync(root, "a", "--rebase", open_prs=prs)
    assert r.returncode == 11 and "a2: a2" in r.stdout and tip(origin, "feat/b") == old
    keep, drop = (part.split(" keeps")[0].split(" leaves")[0].split() for part in r.stdout.split(f"{b}: ")[1].split(", ")[:2])
    git(*drop[1:], cwd=b)
    assert subjects(root, "feat/a..feat/b") == ["b1: b1"]
    git("reset", "-q", "--hard", old, cwd=b)
    git(*keep[1:], cwd=b)
    r = sync(root, "a", "--rebase", open_prs=prs)
    assert r.returncode == 0, r.stderr + r.stdout
    assert subjects(origin, "feat/a..feat/b") == ["a2: a2", "b1: b1"]


def test_sync_leaves_a_long_lived_branch_alone(repo):
    root, origin = repo
    git("push", "-q", "origin", "main:dev", cwd=root)
    layer(root, "a", a="a\n")
    on_main(root, "news", "news\n")
    old = tip(origin, "dev")
    r = sync(root, "a", "--rebase", open_prs=[row(1, "feat/a"), row(2, "dev", "feat/a")])
    assert r.returncode == 0 and tip(origin, "dev") == old and f"left alone: {URL}2" in r.stderr, r.stderr


def test_sync_treats_a_conflict_without_a_named_file_as_a_conflict(repo):
    root, origin = repo
    (root / "dir").mkdir()
    for n in "1234":
        (root / "dir" / n).write_text(f"{n}\n" * 20)
    git("add", "dir", cwd=root)
    git("commit", "-q", "-m", "dir", cwd=root)
    git("push", "-q", "origin", "main", cwd=root)
    layer(root, "w", **{"dir/new": "new\n"})
    for to, names in ("x", "12"), ("y", "34"):
        (root / to).mkdir()
        for n in names:
            git("mv", f"dir/{n}", f"{to}/{n}", cwd=root)
    git("commit", "-q", "-m", "split", cwd=root)
    git("push", "-q", "origin", "main", cwd=root)
    old = tip(origin, "feat/w")
    for args in [], ["--rebase"]:
        assert sync(root, "w", *args, open_prs=[row(1, "feat/w")]).returncode == 11
    assert tip(origin, "feat/w") == old


@pytest.mark.parametrize("case", ["main checkout", "untracked", "rebase", "folder gone"])
def test_sync_checks_every_worktree_before_it_pushes(repo, case):
    root, origin = repo
    a, b = layer(root, "a", a="a\n"), layer(root, "b", "feat/a", b="b\n")
    on_main(root, "news", "news\n")
    if case == "main checkout":
        assert run("teardown", "b", "--discard", cwd=root).returncode == 0
        git("checkout", "-q", "-b", "feat/b", "origin/feat/b", cwd=root)
        (root / "b").write_text("not committed\n")
    elif case == "untracked":
        (b / "news").write_text("mine\n")
    elif case == "rebase":
        subprocess.run(["git", "-c", "sequence.editor=sed -i.bak s/^pick/edit/", "rebase", "-q", "-i", "HEAD~1"], cwd=b,
                       capture_output=True, check=True)
    else:
        shutil.rmtree(b)
    old = tip(origin, "feat/a"), tip(origin, "feat/b")
    r = sync(root, "a", "--rebase", open_prs=[row(1, "feat/a"), row(2, "feat/b", "feat/a")])
    assert r.returncode == 2 and "nothing was changed" in r.stderr, r.stderr + r.stdout
    assert (tip(origin, "feat/a"), tip(origin, "feat/b")) == old and git("rev-parse", "HEAD", cwd=a) == old[0]


def test_sync_keeps_a_commit_made_while_it_pushes(repo):
    root, origin = repo
    layer(root, "a", a="a\n")
    b = layer(root, "b", "feat/a", b="b\n")
    on_main(root, "news", "news\n")
    hook = root / ".git" / "hooks" / "pre-push"
    hook.write_text(f"#!/bin/sh\nunset $(git rev-parse --local-env-vars)\ncd {b} && echo x > fresh && git add fresh && git commit -qm fresh\n")
    hook.chmod(0o755)
    prs = [row(1, "feat/a"), row(2, "feat/b", "feat/a")]
    r = sync(root, "a", "--rebase", open_prs=prs)
    assert r.returncode == 2 and "feat/b (it moved to" in r.stderr and (b / "fresh").exists(), r.stderr
    hook.unlink()
    git(*r.stderr.split(f"{b}: git ")[1].split(), cwd=b)
    assert subjects(root, "origin/feat/b..feat/b") == ["fresh"]
    assert sync(root, "a", "--rebase", open_prs=prs).returncode == 0
    assert subjects(origin, "feat/a..feat/b") == ["b: b", "fresh"]


def flaky_git(tmp_path):
    """A git whose first `ls-remote` fails, as with a dropped connection."""
    path, failed = tmp_path / "git-flaky", tmp_path / "failed"
    path.write_text(f'#!/bin/sh\nif [ "$1" = ls-remote ] && [ ! -e {failed} ]; then touch {failed}; exit 128; fi\nexec git "$@"\n')
    path.chmod(0o755)
    return {"PR_FLOW_GIT": str(path)}


def test_sync_changes_nothing_when_origin_cannot_be_read(stack, tmp_path):
    root, origin, wts, prs = stack
    old = tip(origin, "feat/b"), git("rev-parse", "HEAD", cwd=wts["a"])
    r = run("sync", "a", "--rebase", cwd=root, env=flaky_git(tmp_path), replay={"open_prs": prs})
    assert r.returncode == 2 and "nothing was changed" in r.stderr
    assert (tip(origin, "feat/b"), git("rev-parse", "HEAD", cwd=wts["a"])) == old


@pytest.mark.parametrize("args, rc", [([], 2), (["--rebase"], 0)])
def test_sync_of_commits_that_were_never_pushed_needs_the_go_and_keeps_a_backup(repo, args, rc):
    root, _ = repo
    a = layer(root, "a", a="a\n")
    assert run("start", "b", "--base", "feat/a", cwd=root).returncode == 0
    b = root / ".claude" / "worktrees" / "feat-b"
    old = commit(b, "b", "b\n")
    commit(a, "a", "a2\n")
    git("push", "-q", "origin", "feat/a", cwd=a)
    r = sync(root, "b", *args, open_prs=[row(1, "feat/a")])
    assert r.returncode == rc, r.stderr
    assert (git("rev-parse", "HEAD", cwd=b) == old) == (rc == 2)
    assert [line.split()[1] for line in backups(root)] == ([] if rc else [old]) and ("nothing to push" in r.stdout) == (rc == 0)


def test_sync_leaves_out_a_merged_prs_commits_when_it_got_more_after_the_branch_was_made(repo):
    root, origin = repo
    a = layer(root, "a", a="a\n", dropped="x\n")
    layer(root, "b", "feat/a", b="b\n")
    git("rm", "-q", "dropped", cwd=a)
    git("commit", "-q", "-m", "review: drop it", cwd=a)
    head = git("rev-parse", "HEAD", cwd=a)
    git("merge", "-q", "--squash", "feat/a", cwd=root)
    git("commit", "-q", "-m", "a, squashed", cwd=root)
    git("push", "-q", "origin", "main", cwd=root)
    r = sync(root, "b", "--rebase", open_prs=[row(2, "feat/b")], merged_heads=["0" * 40, head])
    assert r.returncode == 0 and "left out" in r.stdout and "dropped: x" in r.stdout, r.stderr + r.stdout
    assert subjects(origin, "main..feat/b") == ["b: b"]


def test_sync_names_steps_that_work_when_the_local_branch_is_behind(repo, tmp_path):
    root, origin = repo
    wt = layer(root, "w", v="mine\n")
    other = tmp_path / "other"
    subprocess.run(["git", "clone", "-q", "-b", "feat/w", str(origin), str(other)], check=True)
    git("config", "user.email", "o@example.com", cwd=other)
    git("config", "user.name", "o", cwd=other)
    commit(other, "theirs", "theirs\n")
    git("push", "-q", "origin", "feat/w", cwd=other)
    on_main(root, "v", "main\n")
    prs = [row(1, "feat/w")]
    r = sync(root, "w", "--rebase", open_prs=prs)
    assert r.returncode == 11
    first, rest = r.stdout.split(f"{wt}: ")[1].split(", ", 1)
    git(*first.split()[1:], cwd=wt)
    resolve(wt, f"{wt}: {rest}", "v")
    r = sync(root, "w", "--rebase", open_prs=prs)
    assert r.returncode == 0, r.stderr
    assert subjects(origin, "main..feat/w") == ["v: mine", "theirs: theirs"]


@pytest.mark.parametrize("branch", ["main", "nope"])
def test_sync_refuses_a_branch_that_is_not_a_prs(repo, branch):
    root, _ = repo
    assert sync(root, branch, open_prs=[]).returncode == 2


def test_sync_takes_a_commit_amended_below_as_replaced(repo):
    root, origin = repo
    a = layer(root, "a", a1="a1\n", a2="a2\n")
    layer(root, "b", "feat/a", b1="b1\n")
    (a / "a2").write_text("a2, better\n")
    git("commit", "-q", "-a", "--amend", "--no-edit", cwd=a)
    git("push", "-q", "--force-with-lease", "origin", "feat/a", cwd=a)
    r = sync(root, "a", "--rebase", open_prs=[row(1, "feat/a"), row(2, "feat/b", "feat/a")])
    assert r.returncode == 0, r.stderr + r.stdout
    assert subjects(origin, "feat/a..feat/b") == ["b1: b1"] and git("show", "feat/b:a2", cwd=origin) == "a2, better"


def test_sync_goes_on_with_every_pr_on_the_same_parent_after_a_conflict(repo):
    root, origin = repo
    on_main(root, "f", "1\n2\n3\n4\n5\n")
    layer(root, "a", f="1\n2\n3\n4\nfive\n")
    b = layer(root, "b", "feat/a", v="mine\n")
    layer(root, "c", "feat/a", c="c\n")
    on_main(root, "f", "1\ntwo\n3\n4\n5\n")   # so that the rebase changes the patch of a's commit
    on_main(root, "v", "main\n")
    prs = [row(1, "feat/a"), row(2, "feat/b", "feat/a"), row(3, "feat/c", "feat/a")]
    r = sync(root, "a", "--rebase", open_prs=prs)
    assert r.returncode == 11 and "sync feat/a --rebase" in r.stdout, r.stdout + r.stderr
    resolve(b, r.stdout, "v")
    r = sync(root, "a", "--rebase", open_prs=prs)
    assert r.returncode == 0, r.stdout + r.stderr
    assert subjects(origin, "feat/a..feat/b") == ["v: mine"] and subjects(origin, "feat/a..feat/c") == ["c: c"]


def test_sync_asks_about_a_merged_pr_that_was_reverted(repo):
    root, origin = repo
    layer(root, "a", a1="a1\n", a2="a2\n")
    head = tip(origin, "feat/a")
    git("merge", "-q", "--squash", "feat/a", cwd=root)
    git("commit", "-q", "-m", "a, squashed", cwd=root)
    git("revert", "--no-edit", "HEAD", cwd=root)
    git("push", "-q", "origin", "main", cwd=root)
    b = layer(root, "b", "feat/a", fix="fix\n")
    old = tip(origin, "feat/b")
    r = sync(root, "b", "--rebase", open_prs=[row(2, "feat/b")], merged_heads=[head])
    assert r.returncode == 11 and "as after a revert" in r.stdout and "a1: a1; " in r.stdout and tip(origin, "feat/b") == old
    git(*r.stdout.split(f"{b}: git ")[1].split(" keeps")[0].split(), cwd=b)
    assert sync(root, "b", "--rebase", open_prs=[row(2, "feat/b")], merged_heads=[head]).returncode == 0
    assert subjects(origin, "main..feat/b") == ["a1: a1", "a2: a2", "fix: fix"]


def test_sync_of_a_repo_whose_base_moved_a_submodule(repo, tmp_path):
    root, origin = repo
    lib, ids = tmp_path / "lib", ("-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "protocol.file.allow=always")
    subprocess.run(["git", "init", "-q", str(lib)], check=True)
    git(*ids, "commit", "-q", "--allow-empty", "-m", "one", cwd=lib)
    git(*ids, "submodule", "add", "-q", str(lib), "lib", cwd=root)
    git("commit", "-q", "-m", "add lib", cwd=root)
    git("push", "-q", "origin", "main", cwd=root)
    wt = layer(root, "w", w="w\n")
    git(*ids, "submodule", "update", "-q", "--init", cwd=wt)
    git(*ids, "commit", "-q", "--allow-empty", "-m", "two", cwd=lib)
    git(*ids, "pull", "-q", cwd=root / "lib")
    git("commit", "-q", "-a", "-m", "move lib", cwd=root)
    git("push", "-q", "origin", "main", cwd=root)
    r = sync(root, "w", open_prs=[row(1, "feat/w")])
    assert r.returncode == 0 and f"git -C {wt} submodule update" in r.stdout, r.stderr
    on_main(root, "news", "news\n")
    assert sync(root, "w", open_prs=[row(1, "feat/w")]).returncode == 0   # the submodule itself was not updated in between
    assert git("rev-parse", "feat/w:lib", cwd=origin) == git("rev-parse", "main:lib", cwd=origin)
