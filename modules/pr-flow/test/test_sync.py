import shutil
import subprocess

import pytest
from pr_flow_testlib import from_the_other_side, gh_calls, git, run
from test_watch import only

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


def view(origin, slug):
    """PR 1 as GitHub shows it: feat/<slug> at its newest commit, checks green."""
    ci = {"__typename": "CheckRun", "name": "ci", "status": "COMPLETED", "conclusion": "SUCCESS"}
    return {"state": "OPEN", "mergeable": "MERGEABLE", "mergeStateStatus": "CLEAN", "reviewDecision": "", "number": 1,
            "url": f"{URL}1", "headRefOid": tip(origin, f"feat/{slug}"), "headRefName": f"feat/{slug}",
            "baseRefName": "main", "statusCheckRollup": [ci]}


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


@pytest.mark.parametrize("methods", [["merge", "squash", "rebase"], ["squash", "rebase"], ["rebase"]])
def test_sync_merges_the_base_in_and_pushes_without_a_rewrite(repo, methods):
    root, origin = repo
    wt = layer(root, "w", w="w\n")
    old = tip(origin, "feat/w")
    on_main(root, "news", "news\n")
    r = sync(root, "w", open_prs=[row(1, "feat/w")], merge_methods=methods)
    assert r.returncode == 0, r.stderr
    new = tip(origin, "feat/w")
    assert git("rev-parse", f"{new}^1", f"{new}^2", cwd=root).split() == [old, tip(origin, "main")]
    assert git("rev-parse", "HEAD", cwd=wt) == new and (wt / "news").exists() and not git("status", "--porcelain", cwd=wt)
    assert backups(root) == []
    assert "already up to date" in sync(root, "w", open_prs=[row(1, "feat/w")]).stdout


def solved_in_a_merge(root):
    """feat/w, up to date with main; its merge commit holds the solution of a conflict in the file `same`."""
    wt = layer(root, "w", same="mine\n", w="w\n")
    on_main(root, "same", "theirs\n")
    subprocess.run(["git", "merge", "-q", "main"], cwd=wt, capture_output=True)
    commit(wt, "same", "both\n", "merge main")
    git("push", "-q", "origin", "feat/w", cwd=wt)
    return wt


def conflicts(root):
    layer(root, "w", same="mine\n")
    on_main(root, "same", "theirs\n")


def solved_before(root):
    solved_in_a_merge(root)
    on_main(root, "news", "news\n")


def edited_in_a_merge(root):
    wt = layer(root, "w", w="w\n")
    on_main(root, "more", "more\n")
    merge_with_an_edit(wt)
    on_main(root, "news", "news\n")


def conflicts_in_one_commit(root):
    """The branch took back what conflicts with main, so that a merge is clean, but not a rebase of each commit."""
    on_main(root, "same", "old\n")
    wt = layer(root, "w", same="mine\n", w="w\n")
    commit(wt, "same", "old\n")
    git("push", "-q", "origin", "feat/w", cwd=wt)
    on_main(root, "same", "theirs\n")


@pytest.mark.parametrize("branch", [conflicts, solved_before, edited_in_a_merge, conflicts_in_one_commit])
def test_sync_asks_for_a_rebase_where_only_that_lands_and_github_would_refuse_it_after_a_merge(repo, branch):
    root, origin = repo
    branch(root)
    old = tip(origin, "feat/w")
    r = sync(root, "w", open_prs=[row(1, "feat/w")], merge_methods=["rebase"])
    assert r.returncode == 11 and tip(origin, "feat/w") == old, r.stdout + r.stderr
    assert "by rebase only" in r.stdout and "once the user says go" in r.stdout and "git rebase --onto" in r.stdout


def test_sync_asks_for_a_rebase_where_the_base_branch_takes_nothing_else(repo):
    root, origin = repo
    solved_before(root)
    old = tip(origin, "feat/w")
    r = sync(root, "w", open_prs=[row(1, "feat/w")], base_rules=[only("REBASE")])
    assert r.returncode == 11 and tip(origin, "feat/w") == old and "once the user says go" in r.stdout, r.stdout + r.stderr


@pytest.mark.parametrize("branch", [solved_before, conflicts_in_one_commit])
def test_sync_merges_the_base_in_where_the_branch_can_land_squashed(repo, branch):
    root, origin = repo
    branch(root)
    old = tip(origin, "feat/w")
    r = sync(root, "w", open_prs=[row(1, "feat/w")], merge_methods=["rebase", "squash"])
    assert r.returncode == 0, r.stdout + r.stderr
    assert git("rev-parse", "feat/w^1", "feat/w^2", cwd=origin).split() == [old, tip(origin, "main")]


def test_sync_asks_when_a_commit_of_a_merged_pr_would_land_by_rebase_again(stack):
    # main has the change of feat/a as another commit. Whether GitHub then lands an empty copy of it is not known.
    root, origin, _, prs = stack
    git("cherry-pick", "origin/feat/a", cwd=root)
    git("push", "-q", "origin", "main", cwd=root)
    old = tip(origin, "feat/b")
    alone = [row(2, "feat/b")]
    r = sync(root, "b", open_prs=alone, merge_methods=["rebase"])
    assert r.returncode == 2 and "sync feat/b --rebase" in r.stderr and tip(origin, "feat/b") == old, r.stdout + r.stderr
    assert sync(root, "b", "--rebase", open_prs=alone, merge_methods=["rebase"]).returncode == 0
    assert subjects(origin, "main..feat/b") == ["b: b"]


def test_sync_merges_the_base_into_a_branch_with_an_empty_commit(repo):
    # Such as one that only starts CI again: GitHub leaves it out of a rebase merge.
    root, origin = repo
    wt = layer(root, "w", w="w\n")
    git("commit", "-q", "--allow-empty", "-m", "again", cwd=wt)
    on_main(root, "news", "news\n")
    assert sync(root, "w", open_prs=[row(1, "feat/w")], merge_methods=["rebase"]).returncode == 0
    assert git("merge-base", "--is-ancestor", "main", "feat/w", cwd=origin) == ""


def test_sync_with_rebase_takes_out_a_merge_commit_that_keeps_the_branch_from_landing(repo):
    root, origin = repo
    wt = solved_in_a_merge(root)
    ask = {"open_prs": [row(1, "feat/w")], "merge_methods": ["rebase"]}
    r = sync(root, "w", "--rebase", **ask)
    assert r.returncode == 11 and "same" in r.stdout, r.stdout + r.stderr
    resolve(wt, r.stdout, "same")
    assert sync(root, "w", "--rebase", **ask).returncode == 0
    assert subjects(origin, "main..feat/w") == ["same: mine", "w: w"] and git("show", "feat/w:same", cwd=origin) == "both"


def test_a_yes_for_a_commit_holds_after_sync_where_only_a_rebase_lands(repo):
    root, origin = repo
    layer(root, "w", w="w\n")
    agreed = tip(origin, "feat/w")
    on_main(root, "news", "news\n")
    assert sync(root, "w", open_prs=[row(1, "feat/w")], merge_methods=["rebase"]).returncode == 0
    head = tip(origin, "feat/w")
    r = run("watch", "1", "--merge", "--head", agreed, cwd=root,
            replay={"pr_view": [view(origin, "w")], "merge_methods": ["rebase"]})
    assert "pr-flow: watch merged" in r.stdout, r.stdout + r.stderr
    merge = next(c for c in gh_calls(root) if c[:2] == ["pr", "merge"])
    assert head != agreed and merge[3:] == ["--rebase", "--match-head-commit", head]


def land(root, slug):
    """As a rebase merge does: main gets a copy of the branch's one commit."""
    git("cherry-pick", f"origin/feat/{slug}", cwd=root)
    git("push", "-q", "origin", "main", cwd=root)


def land_and_revert(root, slug):
    land(root, slug)
    git("revert", "--no-edit", "HEAD", cwd=root)
    git("push", "-q", "origin", "main", cwd=root)


@pytest.mark.parametrize("methods", [["rebase"], ["rebase", "squash"]])
@pytest.mark.parametrize("before, code, says", [
    (land, 2, "it holds commits of a merged PR"), (land_and_revert, 11, "as after a revert")])
def test_sync_asks_before_the_commits_of_a_merged_pr_could_land_again_by_rebase(stack, methods, before, code, says):
    root, origin, _, _ = stack
    before(root, "a")
    old = tip(origin, "feat/b")
    r = sync(root, "b", open_prs=[row(2, "feat/b")], merge_methods=methods, merged_heads=[tip(origin, "feat/a")])
    assert r.returncode == code and says in r.stdout + r.stderr and tip(origin, "feat/b") == old, r.stdout + r.stderr


@pytest.mark.parametrize("methods", [["merge", "squash", "rebase"], ["squash"]])
def test_sync_merges_the_base_in_over_the_commits_of_a_merged_pr_where_none_can_land_alone(stack, methods):
    root, origin, _, _ = stack
    land(root, "a")
    r = sync(root, "b", open_prs=[row(2, "feat/b")], merge_methods=methods, merged_heads=[tip(origin, "feat/a")])
    assert r.returncode == 0 and subjects(origin, "main..feat/b")[:2] == ["a: a", "b: b"], r.stdout + r.stderr


@pytest.mark.parametrize("merges, code", [(98, 0), (99, 2)])   # and one commit of its own, and sync's merge
def test_sync_asks_when_its_merge_commit_would_make_a_branch_too_long_for_a_rebase_merge(repo, merges, code):
    root, origin = repo
    wt = layer(root, "w", w="w\n")
    subprocess.run(["sh", "-ec", f"for n in $(seq {merges}); do git reset -q --soft "
                    "$(git commit-tree HEAD^{tree} -p HEAD -p main -m merge); done"], cwd=wt, check=True)
    git("push", "-q", "origin", "feat/w", cwd=wt)
    on_main(root, "news", "news\n")
    r = sync(root, "w", open_prs=[row(1, "feat/w")], merge_methods=["rebase"])
    assert r.returncode == code, r.stdout + r.stderr


def test_sync_merges_the_base_in_where_a_rebase_would_leave_too_many_commits_as_well(repo):
    root, origin = repo
    wt = layer(root, "w", w="w\n")
    subprocess.run(["sh", "-ec", "for n in $(seq 100); do echo $n > w; git commit -qam $n; done"], cwd=wt, check=True)
    git("push", "-q", "origin", "feat/w", cwd=wt)
    on_main(root, "news", "news\n")
    assert sync(root, "w", open_prs=[row(1, "feat/w")], merge_methods=["rebase"]).returncode == 0
    assert git("merge-base", "--is-ancestor", "main", "feat/w", cwd=origin) == ""


def test_sync_does_not_name_a_rebase_for_a_branch_with_nothing_of_its_own(repo):
    root, _ = repo
    layer(root, "w", w="w\n")
    on_main(root, "news", "news\n")
    land(root, "w")
    r = sync(root, "w", open_prs=[row(1, "feat/w")], merge_methods=["rebase"])
    assert r.returncode == 11 and "nothing of its own is left" in r.stdout and "rebase" not in r.stdout, r.stdout


@pytest.mark.parametrize("branch, helps", [(solved_in_a_merge, True), (lambda root: layer(root, "w", w="w\n"), False)])
def test_watch_names_a_rebase_only_where_it_makes_the_branch_land(repo, branch, helps):
    # The second branch is one plain commit, so that only a rule of the base branch can be what GitHub refuses it for.
    root, origin = repo
    branch(root)
    r = run("watch", "1", cwd=root,
            replay={"pr_view": [view(origin, "w")], "merge_methods": ["rebase"], "rebaseable": [False]})
    assert r.returncode == 11 and "GitHub" in r.stdout, r.stdout + r.stderr
    assert ("sync feat/w --rebase" in r.stdout) == helps and ("report it and stop" in r.stdout) == (not helps)


def test_sync_signs_what_it_pushes_and_nothing_that_it_only_tries(repo, tmp_path):
    root, _ = repo
    layer(root, "w", w="w\n", x="x\n")
    on_main(root, "news", "news\n")
    signer, log = tmp_path / "gpg", tmp_path / "signed"
    signer.write_text(f'#!/bin/sh\ncat >/dev/null\necho x >> {log}\necho "[GNUPG:] SIG_CREATED " >&2\necho signature\n')
    signer.chmod(0o755)
    git("config", "gpg.program", str(signer), cwd=root)
    git("config", "commit.gpgsign", "true", cwd=root)
    r = sync(root, "w", open_prs=[row(1, "feat/w")], merge_methods=["rebase"])
    assert r.returncode == 0 and log.read_text().splitlines() == ["x"], r.stderr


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


@pytest.mark.parametrize("into", ["main", "feat/a"])
def test_sync_goes_where_the_pr_of_a_base_that_is_gone_merged(repo, into):
    # feat/c, without a PR, was started on feat/b, whose PR has merged since: into main, or into feat/a, which is still open.
    root, origin = repo
    a = layer(root, "a", a="a\n")
    layer(root, "b", "feat/a", b="b\n")
    layer(root, "c", "feat/b", c="c\n")
    head = tip(origin, "feat/b")
    on_main(root, "news", "news\n")
    wt = root if into == "main" else a
    git("merge", "-q", "--no-ff", "-m", "merge b", "feat/b", cwd=wt)
    git("push", "-q", "origin", into, cwd=wt)
    git("push", "-q", "origin", "--delete", "feat/b", cwd=root)
    pr = {"url": f"{URL}2", "state": "MERGED", "baseRefName": into, "headRefOid": head, "isCrossRepository": False,
          "mergeCommit": {"oid": tip(origin, into)}, "timelineItems": {"nodes": []}}
    r = sync(root, "c", *(["--rebase"] if into != "main" else []), prs_of={"feat/b": [pr]})
    assert r.returncode == 0, r.stderr
    assert git("merge-base", into, "feat/c", cwd=origin) == tip(origin, into)
    assert ("news" in git("ls-tree", "--name-only", "feat/c", cwd=origin).split()) == (into == "main")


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


@pytest.mark.parametrize("case, rc", [("behind", 2), ("not pushed", 2), ("conflict", 11), ("no access", 2)])
def test_sync_leaves_a_worktree_of_the_other_side_of_a_dev_container(repo, case, rc):
    root, origin = repo
    wt = layer(root, "w", news="mine\n")
    if case == "not pushed":
        commit(wt, "more", "more\n")
    else:
        on_main(root, "news" if case == "conflict" else "other", "news\n")
    old = tip(origin, "feat/w"), git("rev-parse", "HEAD", cwd=wt)
    here = from_the_other_side(root)
    if case == "no access":
        root.mkdir(mode=0)
    r = sync(here, "w", open_prs=[row(1, "feat/w")])
    if case == "no access":
        root.rmdir()
    said = r.stderr + r.stdout
    assert r.returncode == rc and "dev container" in said and "gone from here" not in said and "removed" not in said, said
    assert (tip(origin, "feat/w"), git("rev-parse", "feat/w", cwd=here)) == old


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
