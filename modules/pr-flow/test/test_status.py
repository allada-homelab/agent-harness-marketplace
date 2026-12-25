import pytest
from pr_flow_testlib import gh_calls, git, run
from test_watch import check, job, last, only, opened, pr, run_check, status, wf_run


def url(n):
    return f"https://github.com/o/r/pull/{n}"


def view(n, head, base="main", fork=False, **kw):
    kw.setdefault("checks", [check("SUCCESS")])
    return dict(pr(number=n, **kw), url=url(n), headRefName=head, baseRefName=base, title=f"title {n}", isCrossRepository=fork)


def replay(*views, refs=(), **kw):
    by = {v["url"]: v for v in views}
    return dict({"by_url": {**by, **{r: by[u] for r, u in refs}}, "open_prs": [
        {k: v[k] for k in ("url", "headRefName", "baseRefName", "isCrossRepository")}
        for v in views if v["state"] == "OPEN"]}, **kw)


def test_status_names_everything_that_blocks_not_only_the_first(repo):
    _, wt = opened(repo)
    v = view(7, "feat/w", isDraft=True, mergeable="CONFLICTING", review="CHANGES_REQUESTED",
             checks=[job("a", "FAILURE"), job("b", "", id=12, status="IN_PROGRESS"), status("UI Tests")])
    r = run("status", cwd=wt, replay=replay(v, refs=[("", url(7))], threads_unresolved=2, required_checks=["must"]))
    assert r.returncode == 0, r.stderr
    for part in ("title 7", "still a draft", "1 check(s) failed: a", "1 check(s) running: b", "not reported yet: must",
                 "conflicts with main", "2 unresolved review thread(s)", "asked for changes", "waits on a person: UI Tests"):
        assert part in r.stdout, part
    assert last(r) == "pr-flow: status ok 0 of 1 ready to merge; listed in merge order"


def test_status_of_a_ready_pr(repo):
    _, wt = opened(repo)
    r = run("status", "7", cwd=wt, replay=replay(view(7, "feat/w"), refs=[("7", url(7))]))
    assert "  ready to merge\n" in r.stdout and "1 of 1 ready" in last(r)


@pytest.mark.parametrize("says, github", [
    ("GitHub cannot rebase this branch: ", {"merge_methods": ["rebase"], "rebaseable": [False]}),
    ("GitHub cannot rebase this branch: ", {"base_rules": [only("REBASE")], "rebaseable": [False]}),
    ("GitHub has not said yet whether it can rebase", {"merge_methods": ["rebase"], "rebaseable": [None]}),
    ("takes none of the merge methods that this repo allows", {"merge_methods": ["merge"], "protection": {"requiresLinearHistory": True}}),
    ("could not read whether this PR can land", {"merge_methods_fail": 1})])
def test_status_is_not_ready_where_the_way_the_repo_merges_does_not_land_it(repo, says, github):
    _, wt = opened(repo)
    r = run("status", "7", cwd=wt, replay=replay(view(7, "feat/w"), refs=[("7", url(7))], **github))
    assert says in r.stdout and r.stdout.count("\n  - ") == 1 and "0 of 1 ready" in last(r), r.stdout + r.stderr


@pytest.mark.parametrize("methods, can", [(["rebase"], True), (["rebase", "squash"], False), (["merge", "rebase"], False)])
def test_status_is_ready_where_one_way_lands_it(repo, methods, can):
    _, wt = opened(repo)
    r = run("status", "7", cwd=wt, replay=replay(view(7, "feat/w"), refs=[("7", url(7))], merge_methods=methods, rebaseable=[can]))
    assert "  ready to merge\n" in r.stdout, r.stdout + r.stderr


def test_status_names_a_conflict_once(repo):
    _, wt = opened(repo)
    v = view(7, "feat/w", mergeable="CONFLICTING", mergeStateStatus="DIRTY")
    r = run("status", "7", cwd=wt, replay=replay(v, refs=[("7", url(7))], merge_methods=["rebase"], rebaseable=[False]))
    assert "conflicts with main" in r.stdout and r.stdout.count("\n  - ") == 1, r.stdout + r.stderr


def test_status_of_a_pr_behind_a_base_that_requires_up_to_date_branches(repo):
    _, wt = opened(repo)
    r = run("status", "7", cwd=wt, replay=replay(view(7, "feat/w", mergeStateStatus="BEHIND"), refs=[("7", url(7))]))
    assert "only up-to-date branches" in r.stdout and "0 of 1 ready" in last(r)


def test_status_brings_in_the_whole_stack_in_merge_order(repo):
    _, wt = opened(repo)
    views = [view(9, "a"), view(3, "c", "b"), view(5, "b", "a"), view(4, "other")]
    r = run("status", "5", cwd=wt, replay=replay(*views, refs=[("5", url(5))]))
    listed = [line.split()[0] for line in r.stdout.splitlines() if line.startswith("https")]
    assert listed == [url(9), url(5), url(3)], r.stdout + r.stderr
    assert f"merge {url(9)} first" in r.stdout and f"merge {url(5)} first" in r.stdout and "1 of 3 ready" in last(r)


@pytest.mark.parametrize("other", [
    view(6, "main", fork=True),               # a fork's PR from its own `main`
    view(6, "feat/x", "feat/x", fork=True),   # a fork's branch named like the base it goes into
    view(6, "main", "production"),            # a release PR
    view(6, "develop", "main")])
@pytest.mark.parametrize("asked", [["5"], ["5", "6"]])
def test_status_takes_neither_a_fork_nor_a_release_pr_for_a_stack(repo, other, asked):
    _, wt = opened(repo)
    mine = view(5, "a", "develop" if other["headRefName"] == "develop" else other["headRefName"])
    r = run("status", *asked, cwd=wt, replay=replay(mine, other, refs=[("5", url(5)), ("6", url(6))]))
    assert "first" not in r.stdout and f"{len(asked)} of {len(asked)} ready" in last(r), r.stdout + r.stderr


def test_status_on_main_lists_my_open_prs(repo):
    root, _ = opened(repo)
    r = run("status", cwd=root, replay=replay(view(5, "a"), view(6, "b"), my_prs=[url(6), url(5)]))
    assert r.returncode == 0 and "2 of 2 ready" in last(r), r.stderr
    assert "no open PR" in run("status", cwd=root, replay={}).stdout


def test_status_of_a_merged_pr(repo):
    root, _ = opened(repo)
    r = run("status", "5", cwd=root, replay=replay(view(5, "a", state="MERGED"), refs=[("5", url(5))]))
    assert "  merged" in r.stdout and "0 of 1 ready" in last(r), r.stderr


def test_status_counts_a_cancelled_run_that_a_newer_one_replaced_as_running(repo):
    root, _ = opened(repo)
    v = view(5, "a", checks=[job("a", "CANCELLED", run=1)])
    kw = dict(refs=[("5", url(5))])
    assert "running: a" in run("status", "5", cwd=root, replay=replay(v, **kw, runs=[wf_run(2, name="ci")])).stdout
    assert "failed: a" in run("status", "5", cwd=root, replay=replay(v, **kw, runs=[wf_run(1, name="ci")])).stdout


def test_status_is_not_ready_while_a_workflow_is_queued(repo):
    _, wt = opened(repo)
    v = view(7, "feat/w", checks=[run_check("SUCCESS", 1)])
    r = run("status", "7", cwd=wt, replay=replay(v, refs=[("7", url(7))], runs=[wf_run(1), wf_run(2, "queued", "tests")]))
    assert "workflow run(s) not finished: tests (queued, run 2)" in r.stdout and "0 of 1 ready" in last(r), r.stdout + r.stderr



def test_status_names_a_run_that_ended_without_a_job(repo):
    _, wt = opened(repo)
    v = view(7, "feat/w", checks=[run_check("SUCCESS", 1)])
    r = run("status", "7", cwd=wt, replay=replay(v, refs=[("7", url(7))], runs=[wf_run(1), wf_run(2, "cancelled", "tests")]))
    assert "workflow run(s) ended without passing: tests (cancelled, run 2)" in r.stdout and "0 of 1 ready" in last(r), r.stdout + r.stderr


def thread(id, resolved=False, outdated=False, body="fix this", total=1):
    return {"id": id, "isResolved": resolved, "isOutdated": outdated, "path": "a.py", "line": 3,
            "comments": {"totalCount": total, "nodes": [{"url": f"{url(7)}#{id}", "body": body, "author": None}]}}


def threads(*nodes):
    return {"pr_view": [pr()], "graphql_responses": [{"data": {"repository": {"pullRequest": {
        "reviewThreads": {"pageInfo": {"hasNextPage": False}, "nodes": list(nodes)}}}}}]}


def sent(wt):
    return [c for c in gh_calls(wt) if any("mutation" in a for a in c)]


def test_threads_lists_the_unresolved_ones(repo):
    _, wt = opened(repo)
    r = run("threads", cwd=wt, replay=threads(thread("T1", body="x" * 2100, total=4), thread("T2", resolved=True), thread("T3", outdated=True)))
    assert r.returncode == 0, r.stderr
    assert "--- T1  a.py:3\n" in r.stdout and "100 more characters" in r.stdout and "3 more replies" in r.stdout
    assert "T2" not in r.stdout and "T3  a.py:3  (outdated" in r.stdout and last(r).startswith("pr-flow: threads ok 2 unresolved")
    assert sent(wt) == []


def test_threads_replies_and_resolves(repo, tmp_path):
    _, wt = opened(repo)
    (tmp_path / "r.md").write_text("@file is fixed in abc")
    r = run("threads", "7", "--reply", "T1", "--body-file", str(tmp_path / "r.md"), "--resolve", "T1", "--resolve", "T3", "--resolve", "T1", cwd=wt,
            replay=threads(thread("T1"), thread("T3"), thread("T4")))
    assert r.returncode == 0 and "1 unresolved" in last(r), r.stderr
    calls = sent(wt)
    assert "b=@file is fixed in abc" in calls[0] and [c[-1] for c in calls[1:]] == ["t=T1", "t=T3"]


@pytest.mark.parametrize("args, said", [
    (["--resolve", "T1", "--resolve", "OTHER"], "OTHER"), (["--resolve", "T2"], "T2"), (["--reply", "T1"], "go together"),
    (["--reply", "T1", "--body-file", "/dev/null"], "empty")])
def test_threads_sends_nothing_when_any_part_is_wrong(repo, args, said):
    _, wt = opened(repo)
    r = run("threads", *args, cwd=wt, replay=threads(thread("T1"), thread("T2", resolved=True)))
    assert r.returncode == 2 and said in r.stderr and sent(wt) == []
