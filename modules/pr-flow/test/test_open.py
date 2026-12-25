import subprocess

import pytest
from pr_flow_testlib import gh_calls, git, run
from test_sync import layer, on_main, sync


def body(wt, text="Why.\n\nVerified by: pytest -q (12 passed)\nLive: n/a — no runtime path\n"):
    """`--body-file` args for a PR body; by default one that states its verification and live run."""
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


def pr_of(n, base, head, state="MERGED", commit="c" * 40, before=()):
    """PR n as GitHub shows it in the list of a branch: `commit` is what its merge became, `before` its heads before a force-push."""
    return {"url": f"https://github.com/o/r/pull/{n}", "state": state, "baseRefName": base, "headRefOid": head, "isCrossRepository": False,
            "mergeCommit": {"oid": commit} if state == "MERGED" else None,
            "timelineItems": {"nodes": [{"beforeCommit": {"oid": c}} for c in before]}}


@pytest.fixture
def base_gone(repo):
    """(root, the last commit of feat/a, one that is not in it): feat/b, without a PR, was started on feat/a, which is gone from origin."""
    root, origin = repo
    git("push", "-q", "origin", "main:refs/heads/release/1.2", cwd=root)
    layer(root, "a", a="a\n")
    layer(root, "b", "feat/a", b="b\n")
    head = git("rev-parse", "feat/a", cwd=root)
    git("update-ref", "-d", "refs/heads/feat/a", cwd=origin)
    return root, head, git("rev-parse", "main", cwd=root)


def open_b(root, prs_of, **replay):
    """(the result of `open` on feat/b, the base of the PR it made)"""
    wt = root / ".claude" / "worktrees" / "feat-b"
    r = run("open", *body(wt), cwd=wt, replay={"pr_url": "", "prs_of": prs_of, **replay})
    return r, next((c[c.index("--base") + 1] for c in gh_calls(wt) if c[:2] == ["pr", "create"]), None)


@pytest.mark.parametrize("prs, base", [
    (lambda a, other: {"feat/a": [pr_of(1, "main", a)]}, "main"),
    (lambda a, other: {"feat/a": [pr_of(1, "release/1.2", a)]}, "release/1.2"),
    (lambda a, other: {"feat/a": [pr_of(1, "release/1.2", other), pr_of(2, "main", a), pr_of(3, "release/1.2", other)]}, "main"),   # the name was used again
    (lambda a, other: {"feat/a": [pr_of(1, "main", other, before=[a])]}, "main"),   # rebased before it merged
    (lambda a, other: {"feat/a": [pr_of(1, "dev", a, commit="d" * 40)], "dev": [pr_of(2, "release/1.2", "d" * 40)]}, "release/1.2")],
    ids=["default", "release", "name used again", "rebased first", "two merges"])
def test_open_goes_where_the_pr_of_a_base_that_is_gone_merged(base_gone, prs, base):
    root, *commits = base_gone
    r, took = open_b(root, prs(*commits))
    assert r.returncode == 0 and took == base and f"feat/a is gone from origin; the base of feat/b is now {base}" in r.stderr, r.stderr


@pytest.mark.parametrize("prs, says", [
    (lambda a, other: {}, "may have been thrown away"),
    (lambda a, other: {"feat/a": [pr_of(1, "main", a, state="CLOSED")]}, "may have been thrown away"),
    (lambda a, other: {"feat/a": [pr_of(1, "main", other)]}, "may have been thrown away"),   # another branch of that name
    (lambda a, other: {"feat/a": [pr_of(1, "main", a), pr_of(2, "release/1.2", a)]}, "pull/1 merged into main and https://github.com/o/r/pull/2 merged into"),
    (lambda a, other: None, "GitHub could not be asked")], ids=["no PR", "closed PR", "name used before", "two branches", "GitHub fails"])
def test_open_stops_when_nothing_says_where_a_base_that_is_gone_went(base_gone, prs, says):
    root, *commits = base_gone
    r, took = open_b(root, prs(*commits))
    assert r.returncode == 2 and not took and says in r.stderr, r.stderr
    subprocess.run(r.stderr.split("run this again: ")[1].replace("<branch>", "release/1.2").split(), check=True)
    r, took = open_b(root, None)
    assert r.returncode == 0 and took == "release/1.2", r.stderr


def test_open_knows_where_a_base_went_after_sync_took_its_commits_out(base_gone):
    # A squash merge: `sync --rebase` drops feat/a's own commit, so nothing in feat/b shows any more what it stood on.
    root, a, _ = base_gone
    on_main(root, "a", "a\n")
    prs = {"feat/a": [pr_of(1, "main", a)]}
    r = sync(root, "feat/b", "--rebase", prs_of=prs, merged_heads=[a])
    assert r.returncode == 0 and git("log", "--format=%s", "origin/main..feat/b", cwd=root) == "b: b", r.stdout + r.stderr
    r, took = open_b(root, prs)
    assert r.returncode == 0 and took == "main", r.stderr


def test_open_updates_a_pr_by_the_base_that_it_has_now(base_gone):
    root, a, _ = base_gone
    prs = [pr_of(3, "main", a, state="OPEN"), pr_of(4, "release/1.2", a, state="OPEN")]
    r, took = open_b(root, {"feat/b": prs}, pr_url="https://github.com/o/r/pull/4")
    assert r.returncode == 0 and not took and "now release/1.2, which https://github.com/o/r/pull/4 targets" in r.stderr, r.stderr


def test_open_does_not_take_a_base_it_cannot_ask_for_as_gone(base_gone, tmp_path):
    git("remote", "set-url", "origin", str(tmp_path / "nowhere"), cwd=base_gone[0])
    r = run("open", "--body-file", "/dev/null", cwd=base_gone[0] / ".claude" / "worktrees" / "feat-b")
    assert r.returncode == 2 and "could not read origin/feat/a" in r.stderr, r.stderr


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
    r = run("open", "--title", "t", "--body-file", "-", cwd=wt, replay={"pr_url": ""}, input="Verified by: make test\nLive: NOT run — no host\n")
    assert r.returncode == 0, r.stderr
    create = next(c for c in gh_calls(wt) if c[:2] == ["pr", "create"])
    assert create[create.index("--body") + 1] == "Verified by: make test\nLive: NOT run — no host\n"


def test_open_accepts_a_multiline_verified_by_section(repo):
    # `Verified by:` on its own line, with the evidence on the following lines, is a
    # valid way to state verification; the guard must not reject it (it previously only
    # matched content on the same line as `Verified by:`).
    wt = committed_worktree(repo, "verified-multiline")
    body_text = ("Why.\n\n"
                 "Verified by:\n"
                 "- pytest -q (12 passed)\n"
                 "- ansible --check (0 changes)\n"
                 "Live:\n"
                 "- curl /health on the deployed stack -> 200\n")
    r = run("open", "--title", "t", *body(wt, body_text), cwd=wt, replay={"pr_url": ""})
    assert r.returncode == 0, r.stderr
    create = next(c for c in gh_calls(wt) if c[:2] == ["pr", "create"])
    assert "Verified by:" in create[create.index("--body") + 1]


def test_open_refuses_a_new_pr_whose_body_has_no_live_line_before_pushing(repo):
    root, origin = repo
    wt = committed_worktree(repo, "nolive")
    r = run("open", "--title", "t", *body(wt, "Why.\n\nVerified by: pytest -q (12 passed)\n"), cwd=wt,
            replay={"pr_url": ""})
    assert r.returncode == 2
    assert "`Live:` line" in r.stderr and "Live: NOT run" in r.stderr and "Live: n/a" in r.stderr
    assert not git("ls-remote", "--heads", str(origin), "feat/nolive", cwd=root)


@pytest.mark.parametrize("live", ["Live: curl /v1/chat with a 72k prompt -> coherent reply",
                                  "Live: NOT run — needs the GPU host", "**Live:** n/a — docs only"])
def test_open_accepts_a_live_line_naming_the_run_or_why_not(repo, live):
    wt = committed_worktree(repo, "live")
    r = run("open", "--title", "t", *body(wt, f"Why.\n\nVerified by: pytest -q\n{live}\n"), cwd=wt,
            replay={"pr_url": ""})
    assert r.returncode == 0, r.stderr


def test_open_refuses_an_empty_live_line(repo):
    wt = committed_worktree(repo, "emptylive")
    r = run("open", "--title", "t", *body(wt, "Verified by: pytest -q\nLive:\n"), cwd=wt, replay={"pr_url": ""})
    assert r.returncode == 2 and "`Live:` line" in r.stderr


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


def big_worktree(repo, slug, path="big.py", lines=51, trailer=None):
    """A worktree whose one commit adds `lines` lines at `path`, optionally with a `Simplified:` trailer."""
    root, _ = repo
    assert run("start", slug, cwd=root).returncode == 0
    wt = root / ".claude" / "worktrees" / f"feat-{slug}"
    (wt / path).parent.mkdir(parents=True, exist_ok=True)
    (wt / path).write_text("".join(f"x{i}\n" for i in range(lines)))
    git("add", path, cwd=wt)
    git("commit", "-q", "-m", "big", *(["--trailer", f"Simplified: {trailer}"] if trailer else []), cwd=wt)
    return wt


def test_open_refuses_a_big_non_test_diff_without_simplified_trailer_before_pushing(repo):
    root, origin = repo
    wt = big_worktree(repo, "big")
    r = run("open", *body(wt), cwd=wt, replay={"pr_url": ""})
    assert r.returncode == 2
    assert "51 lines" in r.stderr and "Simplified:" in r.stderr and "--simplify-skipped" in r.stderr
    assert not git("ls-remote", "--heads", str(origin), "feat/big", cwd=root)


def test_open_allows_a_diff_at_the_threshold(repo):
    wt = big_worktree(repo, "fifty", lines=50)
    assert run("open", *body(wt), cwd=wt, replay={"pr_url": ""}).returncode == 0


@pytest.mark.parametrize("path", ["tests/a.py", "pkg/test/a.py", "src/__tests__/a.js", "test_a.py", "a_test.go",
                                  "a.spec.ts", "a.test.mjs"])
def test_open_does_not_count_test_files(repo, path):
    wt = big_worktree(repo, "tests", path=path)
    r = run("open", *body(wt), cwd=wt, replay={"pr_url": ""})
    assert r.returncode == 0, r.stderr


def test_open_accepts_a_big_diff_whose_head_has_a_simplified_trailer(repo):
    wt = big_worktree(repo, "simplified", trailer="cut the unused helper")
    r = run("open", *body(wt), cwd=wt, replay={"pr_url": ""})
    assert r.returncode == 0, r.stderr


def add(wt, path, text, *commit_args):
    (wt / path).parent.mkdir(parents=True, exist_ok=True)
    (wt / path).write_text(text)
    git("add", "-A", cwd=wt)
    git("commit", "-q", "-m", path, *commit_args, cwd=wt)


def lines(n, word="y"):
    return "".join(f"{word}{i}\n" for i in range(n))


@pytest.mark.parametrize("n, rc", [(50, 0), (51, 2)])
def test_open_counts_only_the_code_after_the_last_simplified_commit(repo, n, rc):
    wt = big_worktree(repo, "after", lines=300, trailer="cut x")
    add(wt, "more.py", lines(n))
    r = run("open", *body(wt), cwd=wt, replay={"pr_url": ""})
    assert r.returncode == rc and (rc == 0 or "51 lines" in r.stderr), r.stderr


def test_open_does_not_count_a_base_merged_in_after_the_simplified_commit(repo):
    root, _ = repo
    wt = big_worktree(repo, "synced", trailer="cut x")
    add(root, "base.py", lines(200))
    git("push", "-q", "origin", "main", cwd=root)
    git("fetch", "-q", "origin", cwd=wt)
    git("merge", "-q", "--no-ff", "--no-edit", "origin/main", cwd=wt)
    assert run("open", *body(wt), cwd=wt, replay={"pr_url": ""}).returncode == 0


@pytest.mark.parametrize("path", ["uv.lock", "web/package-lock.json", "pnpm-lock.yaml", "go.sum", "src/Card.stories.tsx"])
def test_open_does_not_count_lockfiles_and_stories(repo, path):
    wt = big_worktree(repo, "generated", path=path)
    r = run("open", *body(wt), cwd=wt, replay={"pr_url": ""})
    assert r.returncode == 0, r.stderr


def test_open_does_not_count_moved_code_but_counts_what_changed_in_it(repo):
    root, _ = repo
    add(root, "old.py", lines(200))
    git("push", "-q", "origin", "main", cwd=root)
    wt = big_worktree(repo, "moved", path="new.py", lines=0)
    (wt / "old.py").unlink()
    add(wt, "new.py", "class A:\n" + "".join(f"    y{i}\n" for i in range(200)))
    assert run("open", *body(wt), cwd=wt, replay={"pr_url": ""}).returncode == 0
    add(wt, "new.py", lines(200, "z"))
    r = run("open", *body(wt), cwd=wt, replay={"pr_url": ""})
    assert r.returncode == 2 and "400 lines" in r.stderr, r.stderr


def test_open_names_everything_missing_at_once_with_a_body_to_fill_in(repo):
    root, origin = repo
    wt = big_worktree(repo, "gaps")
    r = run("open", cwd=wt, replay={"pr_url": ""})
    assert r.returncode == 2
    for part in ("51 lines", "`Verified by:` line", "`Live:` line", "\nVerified by: <each command"):
        assert part in r.stderr
    assert not git("ls-remote", "--heads", str(origin), "feat/gaps", cwd=root)


def test_open_simplify_skipped_without_a_body_still_records_the_reason(repo):
    git("config", "pr-flow.strictOpen", "false", cwd=repo[0])
    wt = big_worktree(repo, "why")
    r = run("open", "--title", "T", "--simplify-skipped", "generated", cwd=wt, replay={"pr_url": ""})
    create = next(c for c in gh_calls(wt) if c[:2] == ["pr", "create"])
    assert r.returncode == 0 and create[create.index("--body") + 1] == "Simplify skipped: generated\n"


@pytest.mark.parametrize("setting", [None, "false"])
def test_open_asks_for_no_evidence_or_simplify_pass_unless_the_setting_is_on(repo, setting):
    root, _ = repo
    git("config", "--unset", "pr-flow.strictOpen", cwd=root)
    if setting:
        git("config", "pr-flow.strictOpen", setting, cwd=root)
    wt = big_worktree(repo, "lax")
    r = run("open", cwd=wt, replay={"pr_url": ""}, env={"GIT_CONFIG_GLOBAL": "/dev/null"})
    assert r.returncode == 0, r.stderr
    assert "--fill" in next(c for c in gh_calls(wt) if c[:2] == ["pr", "create"])


def test_open_retries_when_github_fails_to_create_the_pr(repo):
    wt = committed_worktree(repo, "outage")
    r = run("open", *body(wt), cwd=wt, replay={"pr_url": "", "create_errors": ["HTTP 502: Bad Gateway", "HTTP 500: x"]})
    assert r.returncode == 0 and r.stdout.strip().endswith("pull/7"), r.stderr
    r = run("open", *body(wt), cwd=wt, replay={"pr_url": "", "create_errors": ["HTTP 500: x"] * 9})
    assert r.returncode == 2 and "The branch is pushed" in r.stderr


def test_open_finds_the_pr_a_failed_create_made_all_the_same(repo):
    wt = committed_worktree(repo, "made")
    r = run("open", *body(wt), cwd=wt, replay={"pr_url": "", "create_errors": ["HTTP 504: x"], "create_made": True})
    assert r.returncode == 0 and r.stdout.strip().endswith("pull/8"), r.stderr
    assert sum(c[:2] == ["pr", "create"] for c in gh_calls(wt)) == 1


def test_open_does_not_retry_a_refusal_whose_body_mentions_a_500(repo):
    wt = committed_worktree(repo, "refused")
    text = "Fixes the HTTP 500.\n\nVerified by: x (ok)\nLive: n/a — docs\n"
    r = run("open", *body(wt, text), cwd=wt, replay={"pr_url": "", "create_errors": ["No commits between main and x"]})
    assert r.returncode == 2 and sum(c[:2] == ["pr", "create"] for c in gh_calls(wt)) == 1


def test_open_simplify_skipped_puts_the_reason_in_the_new_pr_body(repo):
    wt = big_worktree(repo, "skipped")
    r = run("open", "--simplify-skipped", "generated fixtures", *body(wt), cwd=wt, replay={"pr_url": ""})
    assert r.returncode == 0, r.stderr
    assert "simplify skipped: generated fixtures" in r.stdout
    create = next(c for c in gh_calls(wt) if c[:2] == ["pr", "create"])
    assert create[create.index("--body") + 1].endswith("\n\nSimplify skipped: generated fixtures\n")


def test_open_simplify_skipped_with_an_empty_reason_still_refuses(repo):
    wt = big_worktree(repo, "empty")
    assert run("open", "--simplify-skipped", "", *body(wt), cwd=wt, replay={"pr_url": ""}).returncode == 2


def test_open_warns_when_a_task_pr_also_changes_the_wiki(repo):
    root, _ = repo
    assert run("start", "mix", cwd=root).returncode == 0
    wt = root / ".claude" / "worktrees" / "feat-mix"
    (wt / ".wiki").mkdir()
    (wt / ".wiki" / "a.md").write_text("a\n")
    (wt / "code.py").write_text("x\n")
    git("add", ".", cwd=wt)
    git("commit", "-q", "-m", "mix", cwd=wt)
    r = run("open", *body(wt), cwd=wt, replay={"pr_url": ""})
    assert r.returncode == 0, r.stderr
    assert "1 .wiki/ file(s) beside other work" in r.stderr


@pytest.mark.parametrize("path", ["docs/guide.md", "README.md", ".wiki/note.md", ".wiki/img/layout.svg"])
def test_open_does_not_count_prose_toward_the_simplify_gate(repo, path):
    wt = big_worktree(repo, "prose", path=path)
    r = run("open", *body(wt), cwd=wt, replay={"pr_url": ""})
    assert r.returncode == 0, r.stderr


def test_open_still_counts_code_beside_prose(repo):
    wt = big_worktree(repo, "mixed", path="docs/guide.md")
    (wt / "big.py").write_text("".join(f"x{i}\n" for i in range(51)))
    git("add", "big.py", cwd=wt)
    git("commit", "-q", "-m", "code", cwd=wt)
    r = run("open", *body(wt), cwd=wt, replay={"pr_url": ""})
    assert r.returncode == 2 and "51 lines" in r.stderr


@pytest.mark.parametrize("text", [
    "## Why\n\nx\n\n## Verified by\n\npytest -q (12 passed)\n\n## Live\n\nn/a — docs only\n",
    "### Verified by:\n- pytest -q (12 passed)\n### Live\n- curl /healthz -> 200\n",
])
def test_open_accepts_verified_by_and_live_as_headings(repo, text):
    wt = committed_worktree(repo, "heading")
    r = run("open", *body(wt, text), cwd=wt, replay={"pr_url": ""})
    assert r.returncode == 0, r.stderr


@pytest.mark.parametrize(("text", "missing"), [
    ("## Verified by\n\n## Live\n\nn/a — docs only\n", "Verified by:"),
    ("## Verified by\n\npytest -q (12 passed)\n\n## Live\n", "Live:"),
    ("## Verification\n\npytest -q (12 passed)\n\n## Live\n\nn/a\n", "Verified by:"),
])
def test_open_refuses_a_heading_with_nothing_under_it(repo, text, missing):
    wt = committed_worktree(repo, "emptyheading")
    r = run("open", *body(wt, text), cwd=wt, replay={"pr_url": ""})
    assert r.returncode == 2 and f"`{missing}` line" in r.stderr


@pytest.fixture
def listed(repo, tmp_path):
    """A worktree with one commit, and a runner whose machine lists `Acme Corp` and `zebra-api` as private."""
    root, origin = repo
    assert run("start", "widget", cwd=root).returncode == 0
    wt = root / ".claude" / "worktrees" / "feat-widget"
    words = tmp_path / "config" / "pr-flow" / "private-words"
    words.parent.mkdir(parents=True)
    words.write_text("# names that stay private\n\nAcme Corp\nzebra-api  # a repo\n")

    def commit(name="a.txt", content="a\n", message="a"):
        (wt / name).parent.mkdir(parents=True, exist_ok=True)
        (wt / name).write_bytes(content.encode() if isinstance(content, str) else content)
        git("add", name, cwd=wt)
        git("commit", "-q", "-m", message, cwd=wt)

    def open_(*args, **replay):
        r = run("open", *(args or body(wt)), cwd=wt, replay={"pr_url": "", **replay},
                env={"XDG_CONFIG_HOME": str(tmp_path / "config")})
        r.pushed = bool(git("ls-remote", "--heads", str(origin), "feat/widget", cwd=root))
        return r

    return wt, commit, open_


@pytest.mark.parametrize("change, place", [
    ({"content": "see ACME corp\n"}, "a.txt"),
    ({"name": ".wiki/x.md", "content": "from zebra-api#12\n"}, ".wiki/x.md"),
    ({"name": "zebra-api/x.txt"}, "zebra-api/x.txt"),
    ({"message": "copy from zebra-api"}, "a commit message"),
])
def test_open_refuses_a_listed_name_in_a_commit(listed, change, place):
    _, commit, open_ = listed
    commit(**change)
    r = open_()
    assert r.returncode == 2 and not r.pushed
    assert "private-words" in r.stderr and "line " in r.stderr
    if "zebra" not in place:
        assert place in r.stderr
        assert "zebra" not in r.stderr.lower() and "acme" not in r.stderr.lower()  # names the list line only


def test_open_refuses_a_listed_name_a_later_commit_removed(listed):
    _, commit, open_ = listed
    commit(content="zebra-api\n")
    commit(content="gone\n", message="b")
    r = open_()
    assert r.returncode == 2 and not r.pushed


@pytest.mark.parametrize("args", [
    lambda wt: body(wt, "From Acme Corp.\n\nVerified by: x (1 passed)\nLive: n/a — docs\n"),
    lambda wt: ["--title", "Port zebra-api", *body(wt)],
])
def test_open_refuses_a_listed_name_in_the_pr_text(listed, args):
    wt, commit, open_ = listed
    commit()
    r = open_(*args(wt))
    assert r.returncode == 2 and not r.pushed
    assert "the PR title or body" in r.stderr


def test_open_checks_a_branch_that_already_has_a_pr(listed):
    _, commit, open_ = listed
    commit(content="zebra-api\n")
    r = open_(pr_url="https://github.com/o/r/pull/3")
    assert r.returncode == 2 and not r.pushed


def test_open_treats_unknown_visibility_as_public(listed):
    _, commit, open_ = listed
    commit(content="zebra-api\n")
    assert open_(visibility_fail=True).returncode == 2


@pytest.mark.parametrize("content, replay", [
    ("zebra-api\n", {"visibility": "PRIVATE"}),
    ("zebra-apis and acme corporation\n", {}),  # whole names only
    (b"caf\xe9\n", {}),  # not UTF-8
])
def test_open_passes_when_nothing_private_would_go_public(listed, content, replay):
    _, commit, open_ = listed
    commit(content=content)
    r = open_(**replay)
    assert r.returncode == 0 and r.pushed, r.stderr


def test_open_lets_a_commit_remove_a_listed_name(listed):
    wt, commit, open_ = listed
    commit(content="zebra-api\n")
    git("push", "-q", "origin", "HEAD:main", cwd=wt)
    git("fetch", "-q", "origin", "+refs/heads/main:refs/remotes/origin/main", cwd=wt)
    commit(content="gone\n", message="b")
    r = open_()
    assert r.returncode == 0, r.stderr


OPEN_PR = {"pr_url": "https://github.com/o/r/pull/3"}


def edits(wt):
    return [c[3:] for c in gh_calls(wt) if c[:2] == ["pr", "edit"]]


def test_open_updates_the_body_and_title_of_an_open_pr(repo):
    wt = committed_worktree(repo, "upd")
    text = "New.\n\nVerified by: x (ok)\nLive: n/a — docs\n"
    r = run("open", "--title", "T", *body(wt, text), cwd=wt, replay=OPEN_PR)
    assert r.returncode == 0 and "updated the PR's title and body" in r.stdout, r.stderr
    assert edits(wt) == [["--title", "T", "--body", text]]


def test_open_without_a_body_leaves_an_open_prs_text_alone(repo):
    wt = committed_worktree(repo, "leave")
    r = run("open", cwd=wt, replay={**OPEN_PR, "live_body": "theirs"})
    assert r.returncode == 0 and edits(wt) == []


def test_open_holds_the_new_body_of_an_open_pr_to_the_same_checks(repo):
    wt = committed_worktree(repo, "same")
    r = run("open", *body(wt, "Only words.\n"), cwd=wt, replay=OPEN_PR)
    assert r.returncode == 2 and "PR not updated" in r.stderr and "`Live:` line" in r.stderr and edits(wt) == []


def test_open_does_not_overwrite_a_body_somebody_edited_until_it_was_shown(repo):
    wt = committed_worktree(repo, "edited")
    r = run("open", *body(wt), cwd=wt, replay={**OPEN_PR, "live_body": "With a video"})
    assert r.returncode == 2 and edits(wt) == []
    saved = r.stderr.split("saved in ")[1].split(": put")[0]
    assert open(saved).read() == "With a video"
    r = run("open", *body(wt), cwd=wt, replay={**OPEN_PR, "live_body": "With a video, edited again"})
    assert r.returncode == 2 and edits(wt) == []
    r = run("open", *body(wt), cwd=wt, replay={**OPEN_PR, "live_body": "With a video, edited again\r\n"})
    assert r.returncode == 0 and len(edits(wt)) == 1, r.stderr


def test_open_replaces_the_body_it_wrote_itself_without_asking(repo):
    wt = committed_worktree(repo, "own")
    text = "One.\n\nVerified by: x (ok)\nLive: n/a — docs\n"
    assert run("open", *body(wt, text), cwd=wt, replay={"pr_url": ""}).returncode == 0
    r = run("open", *body(wt, text.replace("One", "Two")), cwd=wt,
            replay={"pr_url": "https://github.com/o/r/pull/7", "live_body": text.replace("\n", "\r\n")})
    assert r.returncode == 0 and len(edits(wt)) == 1, r.stderr


def test_open_knows_the_body_that_fill_took_from_the_commits(repo):
    wt = committed_worktree(repo, "fill")
    git("config", "pr-flow.strictOpen", "false", cwd=wt)
    made = {"live_body": "From the commit."}
    assert run("open", cwd=wt, replay={"pr_url": "", **made}).returncode == 0
    r = run("open", *body(wt), cwd=wt, replay={"pr_url": "https://github.com/o/r/pull/7", **made})
    assert r.returncode == 0 and len(edits(wt)) == 1, r.stderr


def test_open_refuses_an_empty_body_for_an_open_pr(repo):
    wt = committed_worktree(repo, "empty")
    git("config", "pr-flow.strictOpen", "false", cwd=wt)
    r = run("open", "--body-file", "/dev/null", cwd=wt, replay=OPEN_PR)
    assert r.returncode == 2 and "is empty" in r.stderr and edits(wt) == []
