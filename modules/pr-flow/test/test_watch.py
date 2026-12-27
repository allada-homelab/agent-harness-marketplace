import json
import shutil

import pytest
from pr_flow_testlib import from_the_other_side, gh_calls, git, run


def pr(state="OPEN", checks=(), mergeable="MERGEABLE", review="", head="h1", number=7,
       isDraft=None, mergeStateStatus="CLEAN"):
    d = {"state": state, "mergeable": mergeable, "mergeStateStatus": mergeStateStatus, "reviewDecision": review,
         "statusCheckRollup": list(checks), "url": "https://github.com/o/r/pull/7", "headRefOid": head,
         "number": number}
    if isDraft is not None:
        d["isDraft"] = isDraft
    return d


def check(conclusion, status="COMPLETED", url="https://github.com/o/r/actions/runs/123/job/456"):
    return {"__typename": "CheckRun", "name": "ci", "status": status, "conclusion": conclusion, "detailsUrl": url}


def pending(head):
    return pr(checks=[check("", "IN_PROGRESS")], head=head)


def opened(repo):
    root, _ = repo
    assert run("start", "w", cwd=root).returncode == 0
    wt = root / ".claude" / "worktrees" / "feat-w"
    return root, wt


def last(r):
    return r.stdout.strip().splitlines()[-1]


def commit(wt, path):
    """Commit a change to `path` in the worktree (unpushed) and return its sha."""
    (wt / path).parent.mkdir(parents=True, exist_ok=True)
    (wt / path).write_text("x\n")
    git("add", path, cwd=wt)
    git("commit", "-q", "-m", path, cwd=wt)
    return git("rev-parse", "HEAD", cwd=wt)


def test_green(repo):
    _, wt = opened(repo)
    r = run("watch", cwd=wt, replay={"pr_view": [pr(checks=[check("SUCCESS")])]})
    assert r.returncode == 0, r.stderr
    assert last(r) == "pr-flow: watch green https://github.com/o/r/pull/7"


def test_dash_c_runs_in_the_worktree_without_cd(repo):
    root, wt = opened(repo)
    r = run("-C", str(wt), "watch", cwd=root, replay={"pr_view": [pr(checks=[check("SUCCESS")])]})
    assert r.returncode == 0, r.stderr
    assert last(r) == "pr-flow: watch green https://github.com/o/r/pull/7"
    assert (root / ".git" / "pr-flow" / "feat%2Fw.json").exists()  # the worktree's branch, not main


def test_dash_c_missing_dir_refuses(repo):
    root, _ = opened(repo)
    r = run("-C", str(root / "nope"), "watch", cwd=root)
    assert r.returncode == 2
    assert "-C" in r.stderr and "Traceback" not in r.stderr


def test_pending_then_green_polls_until_terminal(repo):
    _, wt = opened(repo)
    r = run("watch", "--interval", "0", cwd=wt,
            replay={"pr_view": [pr(checks=[check("", "IN_PROGRESS")]), pr(mergeable="UNKNOWN"), pr(checks=[check("SUCCESS")])]})
    assert r.returncode == 0, r.stderr
    assert len((wt / ".gh-log").read_text().splitlines()) >= 3


def test_checks_failed_prints_log_and_counts_attempt(repo):
    _, wt = opened(repo)
    r = run("watch", cwd=wt, replay={"pr_view": [pr(checks=[check("FAILURE")])]})
    assert r.returncode == 10
    assert "LOG-FOR-123" in r.stdout
    assert r.stdout.count("LOG-FOR-123") <= 200
    assert last(r) == "pr-flow: watch checks-failed https://github.com/o/r/pull/7"
    state = json.loads((wt.parent.parent.parent / ".git" / "pr-flow" / "feat%2Fw.json").read_text())
    assert state["attempts"] == 1 and state["pr"] == 7


def run_check(conclusion, run_id, status="COMPLETED"):
    return {**check(conclusion, status, url=f"https://github.com/o/r/actions/runs/{run_id}/job/1"),
            "workflowName": "wf"}


def wf_run(run_id, state="success", name="wf", file=None, path=".github/workflows/ci.yml", event="pull_request"):
    """One of the head's workflow runs. `state`: its conclusion if it has ended, else its status."""
    ended = state.upper() in {"SUCCESS", "FAILURE", "CANCELLED", "ACTION_REQUIRED", "STARTUP_FAILURE"}
    return {"id": run_id, "name": name, "path": path, "event": event, "workflow_id": file or name,
            "status": "completed" if ended else state, "conclusion": state if ended else None}


@pytest.mark.parametrize(("rerun_id", "rc", "verdict"), [
    (124, 0, "green"),           # a later run of the job replaced the cancelled one
    (122, 10, "checks-failed"),  # the cancelled run is the latest: a real failure
])
def test_cancelled_run_counts_only_when_not_superseded(repo, rerun_id, rc, verdict):
    _, wt = opened(repo)
    checks = [run_check("CANCELLED", 123), run_check("SUCCESS", rerun_id)]
    r = run("watch", cwd=wt, replay={"pr_view": [pr(checks=checks)],
                                     "runs": [wf_run(123), wf_run(rerun_id)]})
    assert r.returncode == rc, r.stderr
    assert last(r) == f"pr-flow: watch {verdict} https://github.com/o/r/pull/7"


def test_cancelled_run_whose_rerun_is_not_in_the_rollup_yet_keeps_polling(repo):
    # A labeled-event rerun cancels the first run before its own jobs reach the rollup: the
    # cancelled jobs are the only entries, but GitHub already lists the newer run for this head.
    _, wt = opened(repo)
    views = [pr(checks=[run_check("CANCELLED", 123)]),
             pr(checks=[run_check("CANCELLED", 123), run_check("SUCCESS", 124)])]
    r = run("watch", "--interval", "0", cwd=wt,
            replay={"pr_view": views, "runs": [wf_run(123), wf_run(124)]})
    assert r.returncode == 0, r.stderr
    assert "next poll" in r.stderr
    assert last(r) == "pr-flow: watch green https://github.com/o/r/pull/7"


@pytest.mark.parametrize("waiting", ["queued", "pending", "in_progress"])
def test_a_run_whose_jobs_are_not_in_the_rollup_yet_is_ci_still_to_come(repo, waiting):
    # Two workflows and a second push: the short one is done, and the other's new run waits until its
    # predecessor is cancelled, so the rollup does not name a single job of it (seen on a real PR).
    _, wt = opened(repo)
    audit = {**run_check("SUCCESS", 123), "name": "audit", "workflowName": "audit"}
    views = [pr(checks=[audit]), pr(checks=[audit, run_check("FAILURE", 124)])]
    r = run("watch", "--merge", "--interval", "0", cwd=wt,
            replay={"pr_view": views, "runs": [wf_run(123, name="audit"), wf_run(124, waiting)]})
    assert r.returncode == 10, r.stdout + r.stderr
    assert not any(c[:2] == ["pr", "merge"] for c in gh_calls(wt))


AUDIT = {**run_check("SUCCESS", 123), "name": "audit", "workflowName": "audit"}


@pytest.mark.parametrize("state", ["cancelled", "startup_failure"])
def test_a_run_that_ended_without_a_job_is_a_failure(repo, state):
    # Cancelled while it waited for its concurrency group, or a workflow file that GitHub cannot run.
    _, wt = opened(repo)
    r = run("watch", "--merge", "--interval", "0", cwd=wt,
            replay={"pr_view": [pr(checks=[AUDIT])], "runs": [wf_run(123, name="audit"), wf_run(124, state)]})
    assert r.returncode == 10, r.stdout + r.stderr
    assert f"wf ({state}, run 124)" in r.stdout
    assert not any(c[:2] == ["pr", "merge"] for c in gh_calls(wt))


def test_a_run_that_failed_after_the_checks_were_read_is_not_green(repo):
    _, wt = opened(repo)
    views = [pr(checks=[AUDIT]), pr(checks=[AUDIT, run_check("FAILURE", 124)])]
    r = run("watch", "--merge", "--interval", "0", cwd=wt, env={"PR_FLOW_SLEEP": "0.01"},
            replay={"pr_view": views, "runs": [wf_run(123, name="audit"), wf_run(124, "failure")]})
    assert r.returncode == 10, r.stdout + r.stderr
    assert "1 check(s) failed" in r.stdout


def test_a_waiting_run_counts_beside_a_newer_one_of_another_file_with_the_same_name(repo):
    _, wt = opened(repo)
    r = run("watch", "--merge", "--interval", "0", "--timeout", "0", cwd=wt,
            replay={"pr_view": [pr(checks=[run_check("SUCCESS", 124)])],
                    "runs": [wf_run(123, "pending", file="a.yml"), wf_run(124, file="b.yml")]})
    assert r.returncode == 14, r.stdout + r.stderr


def test_a_run_that_waits_for_a_maintainers_approval_is_named_and_is_no_failure(repo):
    _, wt = opened(repo)
    r = run("watch", "--merge", "--interval", "0", "--timeout", "2", cwd=wt,
            replay={"pr_view": [pr(checks=[AUDIT])], "runs": [wf_run(123, name="audit"), wf_run(124, "action_required")]})
    assert r.returncode == 14, r.stdout + r.stderr
    assert "not finished: wf (action_required, run 124)" in r.stdout


def test_a_review_that_github_runs_by_itself_does_not_count(repo):
    _, wt = opened(repo)
    review = wf_run(124, "failure", "Running Copilot Code Review", path="dynamic/agents/copilot-pull-request-reviewer")
    r = run("watch", "--interval", "0", cwd=wt,
            replay={"pr_view": [pr(checks=[AUDIT])], "runs": [wf_run(123, name="audit"), review]})
    assert r.returncode == 0, r.stdout + r.stderr


def build_failed(run_id, event="pull_request"):
    """GitHub could not start an event's workflows: a run without a name or a job."""
    return wf_run(run_id, "startup_failure", "", path="BuildFailed", event=event)


@pytest.mark.parametrize(("runs", "rc"), [
    ([build_failed(123)], 10),                                   # the one listed check is another app's
    ([build_failed(123), wf_run(124)], 0),                       # the real runs came after it
    ([wf_run(122), build_failed(123)], 0),                       # or before it: GitHub leaves one there too
    ([build_failed(123), wf_run(124, event="push")], 10),        # a run for another event does not show it
    ([build_failed(123), build_failed(124, "push"), wf_run(125, event="push")], 10),
    ([wf_run(122), build_failed(123, "push")], 0),               # not the PR's, and stays for good
])
def test_workflows_that_github_could_not_start_are_a_failure_until_they_run(repo, runs, rc):
    _, wt = opened(repo)
    cla = {**check("SUCCESS"), "name": "license/cla"}
    r = run("watch", "--merge", "--interval", "0", cwd=wt,
            replay={"pr_view": [pr(checks=[cla], head=git("rev-parse", "HEAD", cwd=wt))], "runs": runs})
    assert r.returncode == rc, r.stdout + r.stderr
    assert ("BuildFailed (startup_failure, run 123)" in r.stdout) is (rc == 10)


def test_checks_are_not_green_while_the_runs_cannot_be_read(repo):
    _, wt = opened(repo)
    r = run("watch", "--merge", "--interval", "0", "--timeout", "0", "--no-checks-grace", "0", cwd=wt,
            replay={"pr_view": [pr(checks=[AUDIT])], "runs_fail": True})
    assert r.returncode == 14, r.stdout + r.stderr
    assert "could not list workflow runs" in r.stderr


def test_a_run_that_was_seen_waiting_is_not_forgotten_when_the_runs_cannot_be_read(repo):
    _, wt = opened(repo)
    r = run("watch", "--interval", "0", "--timeout", "2", "--no-checks-grace", "0", cwd=wt,
            replay={"pr_view": [pr(checks=[])], "runs": [[wf_run(123, "queued")], None]})
    assert r.returncode == 14, r.stdout + r.stderr
    assert "could not list workflow runs" in r.stderr


def test_a_queued_run_replaced_by_a_newer_one_is_not_waited_for(repo):
    _, wt = opened(repo)
    r = run("watch", "--interval", "0", cwd=wt,
            replay={"pr_view": [pr(checks=[run_check("SUCCESS", 124)])], "runs": [wf_run(123, "queued"), wf_run(124)]})
    assert r.returncode == 0, r.stderr
    assert last(r) == "pr-flow: watch green https://github.com/o/r/pull/7"


def test_a_run_that_waits_for_a_human_gate_is_not_ci_still_to_come(repo):
    _, wt = opened(repo)
    gate = {**run_check("", 124, status="WAITING"), "name": "ownership", "workflowName": "gate"}
    r = run("watch", "--interval", "0", cwd=wt,
            replay={"pr_view": [pr(checks=[run_check("SUCCESS", 123), gate])],
                    "runs": [wf_run(123), wf_run(124, "waiting", "gate")]})
    assert r.returncode == 16, r.stdout + r.stderr


def test_a_queued_run_outlasts_the_grace_of_an_empty_rollup_and_then_merges(repo):
    # A repo with one workflow: nothing is reported while its run waits. That is CI to come, not
    # an unverified green, and once it reports, the merge is as good as any.
    _, wt = opened(repo)
    head = git("rev-parse", "HEAD", cwd=wt)
    r = run("watch", "--merge", "--interval", "0", "--no-checks-grace", "0", cwd=wt,
            replay={"pr_view": [pr(checks=[], head=head), pr(checks=[run_check("SUCCESS", 123)], head=head)],
                    "runs": [[wf_run(123, "queued")], [wf_run(123)]]})
    assert r.returncode == 0, r.stdout + r.stderr
    assert "treating as green" not in r.stdout
    assert any(c[:2] == ["pr", "merge"] for c in gh_calls(wt))


def status(context, state="PENDING"):
    return {"__typename": "StatusContext", "context": context, "state": state, "targetUrl": "https://x"}


@pytest.mark.parametrize(("context", "rc", "verdict"), [
    ("ownership", 16, "ci-green-awaiting-review"),  # only an approval gate is left: hand back, don't wait
    ("UI Review", 16, "ci-green-awaiting-review"),  # Chromatic: pending until someone accepts the changes
    ("ext", 14, "timeout"),                         # any other pending check is CI still running
])
def test_pending_human_gate_returns_awaiting_review_once_ci_is_green(repo, context, rc, verdict):
    _, wt = opened(repo)
    view = pr(checks=[check("SUCCESS"), status(context)])
    r = run("watch", "--timeout", "0", cwd=wt, replay={"pr_view": [view]})
    assert r.returncode == rc, r.stderr
    assert last(r) == f"pr-flow: watch {verdict} https://github.com/o/r/pull/7"
    assert (f"waiting on {context}" in r.stdout) is (rc == 16)


def test_required_review_on_green_ci_is_awaiting_review_and_never_merges(repo):
    _, wt = opened(repo)
    view = pr(checks=[check("SUCCESS")], review="REVIEW_REQUIRED", mergeStateStatus="BLOCKED")
    r = run("watch", "--merge", cwd=wt, replay={"pr_view": [view]})
    assert r.returncode == 16, r.stderr
    assert "waiting on required review" in r.stdout
    assert not any(c[:2] == ["pr", "merge"] for c in gh_calls(wt))


def test_conflict(repo):
    _, wt = opened(repo)
    r = run("watch", cwd=wt, replay={"pr_view": [pr(checks=[check("SUCCESS")], mergeable="CONFLICTING")]})
    assert r.returncode == 11


def test_conflict_message_uses_recorded_base(repo):
    root, _ = repo
    git("branch", "dev", cwd=root)
    git("push", "-q", "origin", "dev", cwd=root)
    assert run("start", "cb", "--base", "dev", cwd=root).returncode == 0
    wt = root / ".claude" / "worktrees" / "feat-cb"
    r = run("watch", cwd=wt, replay={"pr_view": [pr(checks=[check("SUCCESS")], mergeable="CONFLICTING")]})
    assert r.returncode == 11
    assert "merges origin/dev in" in r.stdout


@pytest.mark.parametrize("state, said", [({"mergeable": "CONFLICTING"}, "conflicts with base"),
                                         ({"mergeStateStatus": "BEHIND"}, "head is behind origin/main;")])
def test_a_hint_goes_by_the_branch_the_pr_targets_now(repo, state, said):
    # Started on another PR's branch; that PR merged, so GitHub made this one target main. No stack is left to rebase.
    root, _ = repo
    git("push", "-q", "origin", "main:refs/heads/feat/par", cwd=root)
    assert run("start", "x", "--base", "feat/par", cwd=root).returncode == 0
    r = run("watch", cwd=root / ".claude" / "worktrees" / "feat-x",
            replay={"pr_view": [dict(pr(checks=[check("SUCCESS")], **state), baseRefName="main")]})
    assert said in r.stdout and "sync feat/x (merges origin/main in and pushes)" in r.stdout, r.stdout + r.stderr


def test_review_threads_and_changes_requested(repo):
    _, wt = opened(repo)
    r = run("watch", cwd=wt, replay={"pr_view": [pr(checks=[check("SUCCESS")])], "threads_unresolved": 2})
    assert r.returncode == 12
    assert "2 unresolved" in r.stdout
    r = run("watch", cwd=wt, replay={"pr_view": [pr(checks=[check("SUCCESS")])], "threads_unresolved": 2,
                                     "threads_outdated": 1})
    assert r.returncode == 12
    assert "1 unresolved review thread(s) (1 outdated, not counted)" in r.stdout
    r = run("watch", cwd=wt, replay={"pr_view": [pr(checks=[check("SUCCESS")])], "threads_unresolved": 2,
                                     "threads_outdated": 2})
    assert r.returncode == 0
    r = run("watch", cwd=wt, replay={"pr_view": [pr(checks=[check("SUCCESS")], review="CHANGES_REQUESTED")]})
    assert r.returncode == 12


def test_a_green_draft_waits_on_a_person_and_is_not_a_fix_round(repo):
    _, wt = opened(repo)
    draft = {"pr_view": [pr(checks=[check("SUCCESS")], isDraft=True)]}
    for _ in range(7):  # more than MAX_ATTEMPTS: a fix-class verdict would end attempts-exhausted
        r = run("watch", cwd=wt, replay=draft)
    assert r.returncode == 16 and last(r).startswith("pr-flow: watch ci-green-awaiting-review")
    assert "the draft to be marked ready for review" in r.stdout


def test_a_draft_with_changes_requested_is_still_review_and_says_why(repo):
    _, wt = opened(repo)
    r = run("watch", cwd=wt, replay={"pr_view": [pr(checks=[check("SUCCESS")], isDraft=True,
                                                    review="CHANGES_REQUESTED")]})
    assert r.returncode == 12 and "reviewDecision=CHANGES_REQUESTED" in r.stdout


def test_blocked_merge_state_is_review(repo):
    _, wt = opened(repo)
    r = run("watch", cwd=wt, replay={"pr_view": [pr(checks=[check("SUCCESS")], mergeStateStatus="BLOCKED")]})
    assert r.returncode == 12
    assert "branch protection" in r.stdout


def test_no_checks_polls_within_grace_then_green_when_check_arrives(repo):
    _, wt = opened(repo)
    r = run("watch", "--interval", "1", "--no-checks-grace", "60", cwd=wt,
            replay={"pr_view": [pr(checks=[]), pr(checks=[]), pr(checks=[check("SUCCESS")])]})
    assert r.returncode == 0, r.stderr
    assert last(r) == "pr-flow: watch green https://github.com/o/r/pull/7"
    calls = gh_calls(wt)
    assert sum(1 for c in calls if c[:2] == ["pr", "view"]) >= 3


def test_no_checks_with_zero_grace_is_immediately_green(repo):
    _, wt = opened(repo)
    r = run("watch", "--no-checks-grace", "0", cwd=wt, replay={"pr_view": [pr(checks=[])]})
    assert r.returncode == 0, r.stderr
    assert "no checks reported" in r.stdout
    assert last(r) == "pr-flow: watch green https://github.com/o/r/pull/7"


def test_no_checks_then_failure_surfaces_during_grace(repo):
    _, wt = opened(repo)
    r = run("watch", cwd=wt, replay={"pr_view": [pr(checks=[]), pr(checks=[check("FAILURE")])]})
    assert r.returncode == 10


def test_merge_refuses_on_grace_expired_green(repo):
    _, wt = opened(repo)
    r = run("watch", "--merge", "--no-checks-grace", "0", cwd=wt, replay={"pr_view": [pr(checks=[])]})
    assert r.returncode == 0, r.stderr
    assert "refusing --merge" in r.stdout and "pr-flow watch --merge again" in r.stdout
    calls = gh_calls(wt)
    assert not any(c[:2] == ["pr", "merge"] for c in calls)


def test_closed_and_merged(repo):
    _, wt = opened(repo)
    assert run("watch", cwd=wt, replay={"pr_view": [pr(state="CLOSED")]}).returncode == 13
    r = run("watch", cwd=wt, replay={"pr_view": [pr(state="MERGED")]})
    assert r.returncode == 0 and last(r).startswith("pr-flow: watch merged")


def test_timeout(repo):
    _, wt = opened(repo)
    r = run("watch", "--timeout", "0", cwd=wt, replay={"pr_view": [pr(checks=[check("", "IN_PROGRESS")])]})
    assert r.returncode == 14


def test_attempts_exhausted_on_sixth_fix_verdict_and_reset_on_green(repo):
    _, wt = opened(repo)
    for i in range(5):
        assert run("watch", cwd=wt, replay={"pr_view": [pr(checks=[check("FAILURE")])]}).returncode == 10, i
    r = run("watch", cwd=wt, replay={"pr_view": [pr(checks=[check("FAILURE")])]})
    assert r.returncode == 15
    assert "checks-failed" in r.stdout
    assert run("watch", cwd=wt, replay={"pr_view": [pr(checks=[check("SUCCESS")])]}).returncode == 0
    assert run("watch", cwd=wt, replay={"pr_view": [pr(checks=[check("FAILURE")])]}).returncode == 10


def test_status_context_shape_counts_too(repo):
    _, wt = opened(repo)
    ctx_ok = {"__typename": "StatusContext", "context": "ext", "state": "SUCCESS", "targetUrl": "https://x"}
    ctx_bad = {"__typename": "StatusContext", "context": "ext", "state": "FAILURE", "targetUrl": "https://x"}
    assert run("watch", cwd=wt, replay={"pr_view": [pr(checks=[ctx_ok])]}).returncode == 0
    assert run("watch", cwd=wt, replay={"pr_view": [pr(checks=[ctx_bad])]}).returncode == 10


def test_transient_poll_failures_retry_then_succeed(repo):
    _, wt = opened(repo)
    r = run("watch", cwd=wt,
            replay={"pr_view": [{"__fail__": True}, {"__fail__": True}, pr(checks=[check("SUCCESS")])]})
    assert r.returncode == 0, r.stderr
    assert "poll failed (2 consecutive)" in r.stderr


def test_ten_consecutive_poll_failures_gives_up(repo):
    _, wt = opened(repo)
    r = run("watch", cwd=wt, replay={"pr_view": [{"__fail__": True}]})
    assert r.returncode == 2
    assert "10 polls in a row" in r.stderr


def test_backoff_grows_caps_and_resets_on_head_change(repo):
    _, wt = opened(repo)
    replay = {"pr_view": [pending("h1"), pending("h1"), pending("h1"), pending("h2"),
                           pr(checks=[check("SUCCESS")], head="h2")]}
    r = run("watch", "--interval", "4", "--interval-max", "9", cwd=wt, replay=replay)
    assert r.returncode == 0, r.stderr
    waits = [line.split("next poll in ")[1].rstrip("s") for line in r.stderr.splitlines() if "next poll in" in line]
    assert waits == ["4", "6", "9", "4"]


def test_stale_pr_head_after_push_keeps_polling(repo):
    # Right after `git push`, GitHub's PR object can still report the PREVIOUS head with its
    # already-green checks. watch must wait until headRefOid catches up with what was pushed.
    root, wt = opened(repo)
    (wt / "f").write_text("x\n")
    git("add", "f", cwd=wt)
    git("commit", "-q", "-m", "c", cwd=wt)
    git("push", "-q", "-u", "origin", "feat/w", cwd=wt)
    pushed = git("rev-parse", "HEAD", cwd=wt)
    r = run("watch", "--interval", "0", cwd=wt,
            replay={"pr_view": [pr(checks=[check("SUCCESS")], head="stale"), pr(checks=[check("SUCCESS")], head=pushed)]})
    assert r.returncode == 0, r.stderr
    assert "stale" in r.stderr and pushed[:7] in r.stderr
    calls = gh_calls(wt)
    assert sum(1 for c in calls if c[:2] == ["pr", "view"]) == 2


def test_stale_pr_head_detected_in_single_branch_clone(repo):
    # A clone whose fetch refspec covers only main: `git fetch origin <branch>` writes just
    # FETCH_HEAD, so watch must fetch into the tracking ref itself or it cannot see the push.
    root, wt = opened(repo)
    git("config", "--replace-all", "remote.origin.fetch", "+refs/heads/main:refs/remotes/origin/main", cwd=root)
    (wt / "f").write_text("x\n")
    git("add", "f", cwd=wt)
    git("commit", "-q", "-m", "c", cwd=wt)
    git("push", "-q", "-u", "origin", "feat/w", cwd=wt)
    git("update-ref", "-d", "refs/remotes/origin/feat/w", cwd=wt)
    pushed = git("rev-parse", "HEAD", cwd=wt)
    r = run("watch", "--interval", "0", cwd=wt,
            replay={"pr_view": [pr(checks=[check("SUCCESS")], head="stale"), pr(checks=[check("SUCCESS")], head=pushed)]})
    assert r.returncode == 0, r.stderr
    assert "not checking the PR head" not in r.stderr
    assert "stale" in r.stderr and pushed[:7] in r.stderr


def test_stale_pr_head_but_merged_or_closed_is_still_terminal(repo):
    root, wt = opened(repo)
    (wt / "f").write_text("x\n")
    git("add", "f", cwd=wt)
    git("commit", "-q", "-m", "c", cwd=wt)
    git("push", "-q", "-u", "origin", "feat/w", cwd=wt)
    assert run("watch", cwd=wt, replay={"pr_view": [pr(state="CLOSED", head="stale")]}).returncode == 13


def test_stale_pr_head_past_grace_is_classified_but_merge_refuses(repo):
    root, wt = opened(repo)
    (wt / "f").write_text("x\n")
    git("add", "f", cwd=wt)
    git("commit", "-q", "-m", "c", cwd=wt)
    git("push", "-q", "-u", "origin", "feat/w", cwd=wt)
    r = run("watch", "--merge", "--no-checks-grace", "0", cwd=wt,
            replay={"pr_view": [pr(checks=[check("SUCCESS")], head="stale")]})
    assert r.returncode == 0, r.stderr
    assert "classifying it anyway" in r.stderr
    assert "refusing --merge" in r.stdout
    calls = gh_calls(wt)
    assert not any(c[:2] == ["pr", "merge"] for c in calls)


def test_behind_base_is_green_with_a_warning(repo):
    _, wt = opened(repo)
    r = run("watch", cwd=wt, replay={"pr_view": [pr(checks=[check("SUCCESS")], mergeStateStatus="BEHIND")]})
    assert r.returncode == 0, r.stderr
    assert last(r) == "pr-flow: watch green https://github.com/o/r/pull/7"
    assert "behind origin/main" in r.stdout


@pytest.mark.parametrize("allowed, flag", [
    (["merge", "squash", "rebase"], "--merge"),
    (["squash", "rebase"], "--rebase"),
    (["squash"], "--squash"),
])
def test_merge_uses_a_method_the_repo_allows(repo, allowed, flag):
    root, wt = opened(repo)
    log = root / ".gh-log"
    r = run("watch", "--merge", cwd=wt, env={"FAKE_GH_LOG": str(log)},
            replay={"pr_view": [pr(checks=[check("SUCCESS")])], "merge_methods": allowed})
    assert r.returncode == 0, r.stderr
    assert last(r).startswith("pr-flow: watch merged")
    merges = [c for c in map(json.loads, log.read_text().splitlines()) if c[:2] == ["pr", "merge"]]
    assert len(merges) == 1 and flag in merges[0]


LINEAR, SIGNED = ({"type": f"REQUIRED_{what}", "parameters": None} for what in ("LINEAR_HISTORY", "SIGNATURES"))


def only(*methods):
    return {"type": "PULL_REQUEST", "parameters": {"allowedMergeMethods": list(methods)}}


@pytest.mark.parametrize("base, flag", [
    ({"protection": {"requiresLinearHistory": True, "requiresSignatures": False}}, "--rebase"),
    ({"protection": {"requiresLinearHistory": True, "requiresSignatures": True}}, "--squash"),
    ({"base_rules": [LINEAR]}, "--rebase"), ({"base_rules": [LINEAR, SIGNED]}, "--squash"),
    ({"base_rules": [SIGNED]}, "--merge"),
    ({"base_rules": [{"type": "DELETION", "parameters": None}, only("SQUASH")]}, "--squash"),
    ({"base_rules": [only("MERGE", "SQUASH"), only("SQUASH", "REBASE")]}, "--squash"),
    ({"base_rules": [only("MERGE", "SQUASH", "REBASE")]}, "--merge")])
def test_merge_uses_a_method_the_base_branch_takes(repo, base, flag):
    root, wt = opened(repo)
    r = run("-C", str(wt), "watch", "--merge", cwd=root, replay={"pr_view": [pr(checks=[check("SUCCESS")])], **base})
    assert last(r).startswith("pr-flow: watch merged") and merged_by(root) == [flag], r.stdout + r.stderr


@pytest.mark.parametrize("args", [[], ["--merge"]])
def test_a_base_branch_that_takes_no_method_of_the_repo_is_for_the_user(repo, args):
    _, wt = opened(repo)
    r = run("watch", *args, cwd=wt, replay={"pr_view": [pr(checks=[check("SUCCESS")])], "merge_methods": ["merge"],
                                            "base_rules": [LINEAR]})
    assert r.returncode == 11 and merged_by(wt) == [], r.stdout + r.stderr
    assert "takes none of the merge methods that this repo allows" in r.stdout and "pr-flow sync" not in r.stdout


@pytest.mark.parametrize("args", [[], ["--merge"]])
def test_a_failed_read_of_the_merge_methods_does_not_end_the_watch(repo, args):
    root, wt = opened(repo)
    r = run("-C", str(wt), "watch", *args, cwd=root,
            replay={"pr_view": [pr(checks=[check("SUCCESS")])], "merge_methods_fail": 2})
    assert r.returncode == 0 and r.stderr.count("could not read whether this PR can land") == 2, r.stdout + r.stderr


def test_merge_refuses_when_repo_merge_methods_are_unreadable(repo):
    root, wt = opened(repo)
    log = root / ".gh-log"
    r = run("watch", "--merge", "--timeout", "0", cwd=wt, env={"FAKE_GH_LOG": str(log)},
            replay={"pr_view": [pr(checks=[check("SUCCESS")])], "merge_methods_fail": 1})
    assert r.returncode == 14
    assert not any(c[:2] == ["pr", "merge"] for c in map(json.loads, log.read_text().splitlines()))


def test_sync_hint_of_a_conflict_needs_the_go_where_only_a_rebase_lands(repo):
    # GitHub does not rebase a branch with a conflict that was solved in a merge commit, and nothing else lands here.
    _, wt = opened(repo)
    r = run("watch", cwd=wt, replay={"pr_view": [pr(checks=[check("SUCCESS")], mergeable="CONFLICTING")],
                                     "merge_methods": ["rebase"]})
    assert r.returncode == 11
    assert "sync feat/w --rebase" in r.stdout and "once the user says go" in r.stdout


@pytest.mark.parametrize("allowed", [["merge", "squash", "rebase"], ["squash"], ["squash", "rebase"]])
def test_sync_hint_of_a_conflict_merges_the_base_in_where_that_can_land(repo, allowed):
    _, wt = opened(repo)
    r = run("watch", cwd=wt, replay={"pr_view": [pr(checks=[check("SUCCESS")], mergeable="CONFLICTING")],
                                     "merge_methods": allowed})
    assert r.returncode == 11
    assert "sync feat/w (merges origin/main in" in r.stdout and "--rebase" not in r.stdout


def test_sync_hint_of_a_branch_that_is_only_behind_merges_the_base_in_where_only_a_rebase_lands(repo):
    _, wt = opened(repo)
    r = run("watch", cwd=wt, replay={"pr_view": [pr(checks=[check("SUCCESS")], mergeStateStatus="BEHIND")],
                                     "merge_methods": ["rebase"]})
    assert r.returncode == 0
    assert "sync feat/w (merges origin/main in" in r.stdout and "--rebase" not in r.stdout


def merged_by(wt):
    return [c[3] for c in gh_calls(wt) if c[:2] == ["pr", "merge"]]


@pytest.mark.parametrize("args, state", [
    ([], {}), (["--merge"], {}),
    (["--merge", "--await-approval", "--timeout", "0"], {"review": "REVIEW_REQUIRED", "mergeStateStatus": "BLOCKED"})])
def test_a_branch_that_github_cannot_rebase_is_a_conflict_where_only_a_rebase_lands(repo, args, state):
    _, wt = opened(repo)
    r = run("watch", *args, cwd=wt, replay={"pr_view": [pr(checks=[check("SUCCESS")], **state)],
                                            "merge_methods": ["rebase"], "rebaseable": [False]})
    assert r.returncode == 11 and merged_by(wt) == [], r.stdout + r.stderr
    assert "GitHub refuses to rebase this branch" in r.stdout and "conflicts with base" not in r.stdout


@pytest.mark.parametrize("can, flag", [(True, "--rebase"), (False, "--squash")])
def test_a_branch_that_github_cannot_rebase_lands_squashed_where_the_repo_allows_it(repo, can, flag):
    root, wt = opened(repo)
    r = run("-C", str(wt), "watch", "--merge", cwd=root, env={"FAKE_GH_LOG": str(root / ".gh-log")}, replay={
        "pr_view": [pr(checks=[check("SUCCESS")])], "merge_methods": ["rebase", "squash"], "rebaseable": [can]})
    assert last(r).startswith("pr-flow: watch merged"), r.stdout + r.stderr
    assert merged_by(root) == [flag] and ("one squashed commit" in r.stdout) == (not can)


@pytest.mark.parametrize("answers, timeout, code", [([None, None, True], "60", 0), ([None], "0", 14)])
def test_a_branch_is_not_green_before_github_knows_whether_it_can_rebase_it(repo, answers, timeout, code):
    _, wt = opened(repo)
    r = run("watch", "--timeout", timeout, cwd=wt, replay={
        "pr_view": [pr(checks=[check("SUCCESS")])], "merge_methods": ["rebase"], "rebaseable": answers})
    assert r.returncode == code and r.stderr.count("GitHub has not said yet") == answers.count(None), r.stdout + r.stderr


def test_sync_hint_rebases_a_branch_other_prs_are_stacked_on(repo):
    _, wt = opened(repo)
    r = run("watch", cwd=wt, replay={"pr_view": [pr(checks=[check("SUCCESS")], mergeable="CONFLICTING")],
                                     "stacked": {"feat/w": ["https://github.com/o/r/pull/9"]}})
    assert r.returncode == 11
    assert "sync feat/w --rebase" in r.stdout and "pull/9" in r.stdout


def test_sync_hint_rebases_a_stack_layer_onto_its_parent_branch(repo):
    root, wt = opened(repo)
    git("config", "branch.feat/w.pr-flow-base", "feat/parent", cwd=root)
    r = run("watch", cwd=wt, replay={"pr_view": [pr(checks=[check("SUCCESS")], mergeable="CONFLICTING")]})
    assert r.returncode == 11
    assert "sync feat/w --rebase" in r.stdout and "stacked on feat/parent" in r.stdout


def test_attempts_exhausted_message_counts_rounds_correctly(repo):
    _, wt = opened(repo)
    for _ in range(5):
        assert run("watch", cwd=wt, replay={"pr_view": [pr(checks=[check("FAILURE")])]}).returncode == 10
    r = run("watch", cwd=wt, replay={"pr_view": [pr(checks=[check("FAILURE")])]})
    assert r.returncode == 15
    assert "5 fix rounds" in r.stdout and "sixth" in r.stdout


def test_skipped_and_neutral_checks_count_as_passed(repo):
    # GitHub's own rollup calls "1 skipped, 2 successful" all-passed; a skipped job must not
    # hold watch open or read as a failure (this repo's `tag` job skips on every PR).
    _, wt = opened(repo)
    r = run("watch", cwd=wt, replay={"pr_view": [pr(checks=[check("SUCCESS"), check("SKIPPED"), check("NEUTRAL")])]})
    assert r.returncode == 0, r.stderr
    assert last(r) == "pr-flow: watch green https://github.com/o/r/pull/7"
    calls = gh_calls(wt)
    assert sum(1 for c in calls if c[:2] == ["pr", "view"]) == 1


def test_no_workflow_runs_and_clean_is_verified_green_and_merges(repo):
    # Docs-only PR under paths-filtered workflows: GitHub never schedules a run, the rollup
    # stays empty forever, and the PR is CLEAN within seconds. That is a verified green, not a
    # grace-window guess, so --merge must proceed.
    root, wt = opened(repo)
    r = run("-C", str(wt), "watch", "--merge", "--no-runs-confirm", "0", cwd=root,
            replay={"pr_view": [pr(checks=[], head=git("rev-parse", "HEAD", cwd=wt))], "workflow_runs": 0})
    assert r.returncode == 0, r.stderr
    assert "no CI applies" in r.stdout
    assert "refusing --merge" not in r.stdout
    # The merge went through and watch tore the worktree (and the fake's log) down with it.
    assert last(r).startswith("pr-flow: watch merged")
    assert not wt.exists()


def test_no_runs_is_not_proof_when_a_workflow_runs_on_every_pr(repo):
    # GitHub can dispatch a pull_request run minutes late (or never fire the event). With an
    # unfiltered pull_request workflow in the repo, zero runs is "not started yet": watch must
    # not call it a verified green, and --merge must refuse.
    root, wt = opened(repo)
    wf = wt / ".github" / "workflows"
    wf.mkdir(parents=True)
    (wf / "tests.yml").write_text("name: tests\non:\n  push:\n    branches: [main]\n  pull_request:\njobs: {}\n")
    r = run("watch", "--merge", "--no-runs-confirm", "0", "--no-checks-grace", "0", cwd=wt,
            replay={"pr_view": [pr(checks=[])], "workflow_runs": 0})
    assert r.returncode == 0, r.stderr
    assert "no CI applies" not in r.stdout
    assert "refusing --merge" in r.stdout
    calls = gh_calls(wt)
    assert ".total_count" not in sum(calls, [])  # never asked whether there are no runs at all


def test_paths_filtered_pr_workflow_still_allows_the_no_ci_green(repo):
    # The docs-only case the shortcut exists for: every pull_request workflow is paths-filtered.
    _, wt = opened(repo)
    wf = wt / ".github" / "workflows"
    wf.mkdir(parents=True)
    (wf / "ci.yaml").write_text("on:\n  pull_request:\n    paths:\n      - 'src/**'\njobs: {}\n")
    r = run("watch", "--merge", "--no-runs-confirm", "0", cwd=wt,
            replay={"pr_view": [pr(checks=[], head=commit(wt, "docs/a.md"))], "workflow_runs": 0})
    assert r.returncode == 0, r.stderr
    assert "no CI applies" in r.stdout
    assert last(r).startswith("pr-flow: watch merged")


def test_no_workflow_runs_but_not_clean_falls_back_to_unverified_grace(repo):
    _, wt = opened(repo)
    r = run("watch", "--merge", "--no-runs-confirm", "0", "--no-checks-grace", "0", cwd=wt,
            replay={"pr_view": [pr(checks=[], mergeStateStatus="UNSTABLE")], "workflow_runs": 0})
    assert r.returncode == 0, r.stderr
    assert "no checks reported" in r.stdout and "refusing --merge" in r.stdout
    calls = gh_calls(wt)
    assert ".total_count" not in sum(calls, [])  # never asked whether there are no runs at all


def test_workflow_runs_exist_keeps_polling_until_check_arrives(repo):
    _, wt = opened(repo)
    r = run("watch", "--interval", "0", "--no-runs-confirm", "0", cwd=wt,
            replay={"pr_view": [pr(checks=[]), pr(checks=[]), pr(checks=[check("SUCCESS")])], "workflow_runs": 1})
    assert r.returncode == 0, r.stderr
    assert "no CI applies" not in r.stdout
    assert last(r) == "pr-flow: watch green https://github.com/o/r/pull/7"


def test_runs_lookup_failure_falls_back_to_grace(repo):
    _, wt = opened(repo)
    r = run("watch", "--merge", "--no-runs-confirm", "0", "--no-checks-grace", "0", cwd=wt,
            replay={"pr_view": [pr(checks=[], head=commit(wt, "docs/a.md"))], "runs_fail": True})
    assert r.returncode == 0, r.stderr
    assert "could not list workflow runs" in r.stderr
    assert "refusing --merge" in r.stdout


def test_empty_rollup_caps_poll_interval_instead_of_backing_off(repo):
    _, wt = opened(repo)
    replay = {"pr_view": [pr(checks=[]), pr(checks=[]), pr(checks=[]), pr(checks=[check("SUCCESS")])],
              "workflow_runs": 1}
    r = run("watch", "--interval", "60", "--interval-max", "300", "--no-checks-poll", "15", cwd=wt, replay=replay)
    assert r.returncode == 0, r.stderr
    waits = [line.split("next poll in ")[1].rstrip("s") for line in r.stderr.splitlines() if "next poll in" in line]
    assert waits == ["15", "15", "15"]


@pytest.mark.parametrize(("yaml_body", "expect_unfiltered"), [
    # paths under push does NOT filter pull_request
    ("on:\n  push:\n    paths:\n      - 'src/**'\n  pull_request:\n    branches: [main]\njobs: {}\n", True),
    # commented-out paths under pull_request is stripped -> still unfiltered
    ("on:\n  pull_request:\n    # paths:\n    #   - 'src/**'\n    branches: [main]\njobs: {}\n", True),
    # commented-out pull_request under push is stripped -> NOT unfiltered
    ("on:\n  push:\n    # pull_request\n    branches: [main]\njobs: {}\n", False),
    # inline list and inline scalar forms
    ("on: [push, pull_request]\njobs: {}\n", True),
    ("on: pull_request\njobs: {}\n", True),
    # pull_request_target with paths-ignore is filtered
    ("on:\n  pull_request_target:\n    paths-ignore:\n      - 'docs/**'\njobs: {}\n", False),
])
def test_unfiltered_pr_workflow_parsing_edge_cases(repo, yaml_body, expect_unfiltered):
    _, wt = opened(repo)
    wf = wt / ".github" / "workflows"
    wf.mkdir(parents=True)
    (wf / "ci.yml").write_text(yaml_body)
    r = run("watch", "--merge", "--no-runs-confirm", "0", "--no-checks-grace", "0", cwd=wt,
            replay={"pr_view": [pr(checks=[], head=commit(wt, "docs/a.md"))], "workflow_runs": 0})
    assert r.returncode == 0, r.stderr
    if expect_unfiltered:
        assert "refusing --merge" in r.stdout
    else:
        assert "no CI applies" in r.stdout
        assert last(r).startswith("pr-flow: watch merged")


def test_review_verdict_prints_threads_and_changes_requested_alongside_blocked(repo):
    _, wt = opened(repo)
    r = run("watch", cwd=wt,
            replay={"pr_view": [pr(checks=[check("SUCCESS")], mergeStateStatus="BLOCKED")],
                    "threads_unresolved": 2})
    assert r.returncode == 12
    assert "2 unresolved review thread(s)" in r.stdout
    assert "blocked by branch protection" in r.stdout

    r2 = run("watch", cwd=wt,
             replay={"pr_view": [pr(checks=[check("SUCCESS")], review="CHANGES_REQUESTED",
                                    mergeStateStatus="BLOCKED")]})
    assert r2.returncode == 12
    assert "reviewDecision=CHANGES_REQUESTED" in r2.stdout
    assert "blocked by branch protection" in r2.stdout


def test_grace_expired_resets_when_head_changes(repo):
    root, wt = opened(repo)
    (wt / "f").write_text("x\n")
    git("add", "f", cwd=wt)
    git("commit", "-q", "-m", "c", cwd=wt)
    git("push", "-q", "-u", "origin", "feat/w", cwd=wt)
    pushed = git("rev-parse", "HEAD", cwd=wt)
    # First poll: stale head with pending check + grace=0 sets grace_expired=True while still polling.
    # Second poll: headRefOid catches up to pushed with green checks -> grace_expired resets -> merges!
    views = [pr(checks=[check("", "IN_PROGRESS")], head="stale"),
             pr(checks=[check("SUCCESS")], head=pushed)]
    r = run("watch", "--merge", "--interval", "0", "--no-checks-grace", "0", cwd=wt,
            replay={"pr_view": views})
    assert r.returncode == 0, r.stderr
    assert "refusing --merge" not in r.stdout
    assert last(r).startswith("pr-flow: watch merged")


def test_graphql_errors_and_null_pr_retry_cleanly(repo):
    _, wt = opened(repo)
    gql = [
        {"errors": [{"message": "API rate limit"}]},
        {"data": {"repository": {"pullRequest": None}}},
        {"data": {"repository": {"pullRequest": {
            "reviewThreads": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []}}}}},
    ]
    r = run("watch", "--interval", "0", cwd=wt,
            replay={"pr_view": [pr(checks=[check("SUCCESS")])], "graphql_responses": gql})
    assert r.returncode == 0, r.stderr
    assert "graphql errors" in r.stderr
    assert "missing from graphql response" in r.stderr
    assert last(r) == "pr-flow: watch green https://github.com/o/r/pull/7"


def test_graphql_review_threads_paginates_across_pages(repo):
    _, wt = opened(repo)
    gql = [
        {"data": {"repository": {"pullRequest": {
            "reviewThreads": {
                "pageInfo": {"hasNextPage": True, "endCursor": "cur1"},
                "nodes": [{"isResolved": True, "isOutdated": False}],
            }}}}},
        {"data": {"repository": {"pullRequest": {
            "reviewThreads": {
                "pageInfo": {"hasNextPage": False, "endCursor": None},
                "nodes": [{"isResolved": False, "isOutdated": False}],
            }}}}},
    ]
    r = run("watch", cwd=wt, replay={"pr_view": [pr(checks=[check("SUCCESS")])], "graphql_responses": gql})
    assert r.returncode == 12
    assert "1 unresolved review thread(s)" in r.stdout
    calls = gh_calls(wt)
    # Owner/repo parsed from pr["url"], so gh repo view was never needed!
    assert not any(c[:2] == ["repo", "view"] for c in calls)
    gql_calls = [c for c in calls if c[:2] == ["api", "graphql"]]
    assert len(gql_calls) == 2 and "c=cur1" in gql_calls[1]


def test_stale_head_caps_poll_interval_with_no_checks_poll(repo):
    root, wt = opened(repo)
    (wt / "f").write_text("x\n")
    git("add", "f", cwd=wt)
    git("commit", "-q", "-m", "c", cwd=wt)
    git("push", "-q", "-u", "origin", "feat/w", cwd=wt)
    pushed = git("rev-parse", "HEAD", cwd=wt)
    views = [pr(checks=[check("SUCCESS")], head="stale"),
             pr(checks=[check("SUCCESS")], head="stale"),
             pr(checks=[check("SUCCESS")], head=pushed)]
    r = run("watch", "--interval", "60", "--interval-max", "300", "--no-checks-poll", "12", cwd=wt,
            replay={"pr_view": views})
    assert r.returncode == 0, r.stderr
    waits = [line.split("next poll in ")[1].rstrip("s") for line in r.stderr.splitlines() if "next poll in" in line]
    assert waits == ["12", "12"]


def test_workflow_runs_deferred_until_no_runs_confirm_elapsed(repo):
    _, wt = opened(repo)
    r = run("watch", "--interval", "0", "--no-runs-confirm", "999", cwd=wt,
            replay={"pr_view": [pr(checks=[]), pr(checks=[check("SUCCESS")])], "workflow_runs": 0})
    assert r.returncode == 0, r.stderr
    calls = gh_calls(wt)
    assert ".total_count" not in sum(calls, [])  # never asked whether there are no runs at all


def test_attempts_exhausted_uses_dynamic_round_count_past_six(repo):
    _, wt = opened(repo)
    for _ in range(6):
        run("watch", cwd=wt, replay={"pr_view": [pr(checks=[check("FAILURE")])]})
    r = run("watch", cwd=wt, replay={"pr_view": [pr(checks=[check("FAILURE")])]})
    assert r.returncode == 15
    assert "6 fix rounds" in r.stdout and "seventh" in r.stdout


def test_merged_verdict_keeps_a_worktree_with_commits_the_pr_lacks(repo):
    _, wt = opened(repo)
    merged_head = git("rev-parse", "HEAD", cwd=wt)
    (wt / "followup.txt").write_text("not pushed\n")
    git("add", "followup.txt", cwd=wt)
    git("commit", "-q", "-m", "follow-up", cwd=wt)
    r = run("watch", cwd=wt, replay={"pr_view": [pr(state="MERGED", head=merged_head)]})
    assert r.returncode == 0 and last(r).startswith("pr-flow: watch merged")
    assert "local commits the merged PR does not hold" in r.stderr
    assert (wt / "followup.txt").exists()


def test_head_still_stale_past_the_grace_window_backs_off_again(repo):
    root, wt = opened(repo)
    (wt / "f").write_text("x\n")
    git("add", "f", cwd=wt)
    git("commit", "-q", "-m", "c", cwd=wt)
    git("push", "-q", "-u", "origin", "feat/w", cwd=wt)
    views = [pending("stale"), pending("stale"), pr(checks=[check("SUCCESS")], head="stale")]
    r = run("watch", "--interval", "60", "--interval-max", "300", "--no-checks-poll", "12",
            "--no-checks-grace", "0", cwd=wt, replay={"pr_view": views})
    assert r.returncode == 0, r.stderr
    waits = [line.split("next poll in ")[1].rstrip("s") for line in r.stderr.splitlines() if "next poll in" in line]
    assert waits == ["60", "90"]


def test_dirty_merge_state_is_a_conflict_even_before_mergeable_catches_up(repo):
    _, wt = opened(repo)
    r = run("watch", cwd=wt, replay={"pr_view": [pr(checks=[check("SUCCESS")], mergeStateStatus="DIRTY")]})
    assert r.returncode == 11, r.stderr


def test_unknown_mergeability_is_repolled_a_bounded_number_of_times_and_never_merges(repo):
    _, wt = opened(repo)
    r = run("watch", "--merge", "--interval", "0", cwd=wt,
            replay={"pr_view": [pr(checks=[check("SUCCESS")], mergeable="UNKNOWN", mergeStateStatus="UNKNOWN")]})
    assert r.returncode == 14, r.stderr
    assert "mergeability UNKNOWN after 10 polls" in r.stdout
    assert sum(1 for c in gh_calls(wt) if c[:2] == ["pr", "view"]) == 10
    assert not any(c[:2] == ["pr", "merge"] for c in gh_calls(wt))


def test_a_required_check_not_reported_yet_is_not_green(repo):
    _, wt = opened(repo)
    r = run("watch", "--merge", "--timeout", "0", cwd=wt,
            replay={"pr_view": [pr(checks=[check("SUCCESS")])], "ruleset_checks": ["build"]})
    assert r.returncode == 14, r.stderr
    assert not any(c[:2] == ["pr", "merge"] for c in gh_calls(wt))


def test_a_required_check_counts_once_it_reports(repo):
    _, wt = opened(repo)
    r = run("watch", cwd=wt, replay={"pr_view": [pr(checks=[check("SUCCESS")])], "required_checks": ["ci"]})
    assert r.returncode == 0, r.stderr


def test_zero_runs_is_not_no_ci_when_the_base_requires_a_check(repo):
    _, wt = opened(repo)
    r = run("watch", "--merge", "--timeout", "0", "--no-runs-confirm", "0", "--no-checks-grace", "0", cwd=wt,
            replay={"pr_view": [pr(checks=[])], "workflow_runs": 0, "required_checks": ["build"]})
    assert r.returncode == 14, r.stderr
    assert "no CI applies" not in r.stdout
    assert not any(c[:2] == ["pr", "merge"] for c in gh_calls(wt))


def test_zero_runs_is_not_no_ci_when_required_checks_are_unreadable(repo):
    _, wt = opened(repo)
    r = run("watch", "--merge", "--no-runs-confirm", "0", "--no-checks-grace", "0", cwd=wt,
            replay={"pr_view": [pr(checks=[])], "workflow_runs": 0, "required_fail": True})
    assert "no CI applies" not in r.stdout and "refusing --merge" in r.stdout


@pytest.mark.parametrize("yaml_body", [
    "on: push\njobs: {}\n",                                                  # push CI posts checks on the head too
    "on:\n  pull_request:\n    paths:\n      - '**/*.md'\njobs: {}\n",       # a paths filter the change matches
    "on:\n  push:\n    branches: ['feat/**']\njobs: {}\n",                  # a push filter the branch matches
])
def test_zero_runs_is_not_no_ci_when_a_workflow_runs_on_this_head(repo, yaml_body):
    # A run that has not registered yet looks exactly like no CI; a merge once landed 36s after a push.
    _, wt = opened(repo)
    wf = wt / ".github" / "workflows"
    wf.mkdir(parents=True)
    (wf / "ci.yml").write_text(yaml_body)
    r = run("watch", "--merge", "--no-runs-confirm", "0", "--no-checks-grace", "0", cwd=wt,
            replay={"pr_view": [pr(checks=[], head=commit(wt, "README.md"))], "workflow_runs": 0})
    assert r.returncode == 0, r.stderr
    assert "no CI applies" not in r.stdout and "refusing --merge" in r.stdout


@pytest.mark.parametrize("older, newer", [
    ("https://github.com/o/r/actions/runs/123/job/1", "https://github.com/o/r/actions/runs/124/job/9"),  # new run
    ("https://github.com/o/r/actions/runs/123/job/1", "https://github.com/o/r/actions/runs/123/job/2"),  # re-run job
])
def test_a_failed_run_superseded_by_a_newer_run_is_not_a_failure(repo, older, newer):
    _, wt = opened(repo)
    checks = [{**check("FAILURE", url=older), "workflowName": "wf"}, {**check("SUCCESS", url=newer), "workflowName": "wf"}]
    r = run("watch", cwd=wt, replay={"pr_view": [pr(checks=checks)]})
    assert r.returncode == 0, r.stderr
    assert last(r) == "pr-flow: watch green https://github.com/o/r/pull/7"


def test_draft_mode_reports_green_ci_as_awaiting_review_and_never_green(repo):
    _, wt = opened(repo)
    r = run("watch", "--draft", cwd=wt, replay={"pr_view": [pr(checks=[check("SUCCESS")], isDraft=True,
                                                                mergeStateStatus="DRAFT")]})
    assert r.returncode == 16, r.stderr
    assert "the draft to be marked ready for review" in r.stdout
    assert last(r) == "pr-flow: watch ci-green-awaiting-review https://github.com/o/r/pull/7"


def test_draft_mode_still_reports_failed_ci(repo):
    _, wt = opened(repo)
    r = run("watch", "--draft", cwd=wt, replay={"pr_view": [pr(checks=[check("FAILURE")], isDraft=True)]})
    assert r.returncode == 10, r.stderr


def test_draft_mode_cannot_be_combined_with_merge(repo):
    _, wt = opened(repo)
    assert run("watch", "--draft", "--merge", cwd=wt).returncode == 2


@pytest.mark.parametrize("ref", ["7", "https://github.com/o/r/pull/7"])
def test_watch_takes_a_pr_number_or_url_from_the_main_checkout(repo, ref):
    root, wt = opened(repo)
    r = run("watch", ref, cwd=root, replay={"pr_view": [{**pr(checks=[check("SUCCESS")]), "headRefName": "feat/w"}]})
    assert r.returncode == 0, r.stderr
    assert last(r) == "pr-flow: watch green https://github.com/o/r/pull/7"
    assert [c for c in gh_calls(root) if c[:2] == ["pr", "view"]][0][2] == ref
    assert (root / ".git" / "pr-flow" / "feat%2Fw.json").exists()  # state keyed by the PR's branch


def test_watch_by_number_tears_down_the_prs_worktree_after_merge(repo):
    root, wt = opened(repo)
    head = git("rev-parse", "HEAD", cwd=wt)
    r = run("watch", "7", "--merge", cwd=root,
            replay={"pr_view": [{**pr(checks=[check("SUCCESS")], head=head), "headRefName": "feat/w"}]})
    assert r.returncode == 0, r.stderr
    assert last(r).startswith("pr-flow: watch merged")
    assert not wt.exists()


def test_merge_by_url_from_another_repos_checkout_merges_that_url(repo):
    # Watching a PR by URL from a different repo's checkout: a bare-number `gh pr merge` would
    # resolve the number in the cwd's repo, find its own merged PR and exit 0 without merging.
    root, wt = opened(repo)
    url = "https://github.com/o/r/pull/7"
    r = run("watch", url, "--merge", cwd=root,
            replay={"pr_view": [{**pr(checks=[check("SUCCESS")], head=git("rev-parse", "HEAD", cwd=wt)),
                                 "headRefName": "feat/w"}], "cwd_pr_merged": True})
    assert r.returncode == 0, r.stderr
    assert last(r).startswith("pr-flow: watch merged")
    calls = gh_calls(root)
    assert [c[2] for c in calls if c[:2] == ["pr", "merge"]] == [url]
    assert [{"o=o", "r=r"} <= set(c) for c in calls if any("mergeCommitAllowed" in a for a in c)] == [True]


def test_merge_from_outside_with_dash_c_tears_the_worktree_down(repo):
    root, wt = opened(repo)
    r = run("-C", str(wt), "watch", "--merge", cwd=root,
            replay={"pr_view": [pr(checks=[check("SUCCESS")], head=git("rev-parse", "HEAD", cwd=wt))]})
    assert r.returncode == 0, r.stderr
    assert not wt.exists()


def test_merged_while_the_callers_shell_is_in_the_worktree_keeps_it_and_names_the_teardown(repo):
    root, wt = opened(repo)
    (wt / "sub").mkdir()
    r = run("-C", str(wt), "watch", cwd=wt / "sub",
            replay={"pr_view": [pr(state="MERGED", head=git("rev-parse", "HEAD", cwd=wt))]})
    assert r.returncode == 0 and last(r).startswith("pr-flow: watch merged")
    assert wt.exists()
    assert f"cd {root} && pr-flow teardown feat/w" in r.stderr


def test_merge_marks_a_draft_ready_then_merges(repo):
    root, wt = opened(repo)
    head = git("rev-parse", "HEAD", cwd=wt)
    r = run("-C", str(wt), "watch", "--merge", cwd=root,
            replay={"pr_view": [pr(checks=[check("SUCCESS")], head=head, isDraft=True)]})
    assert r.returncode == 0, r.stderr
    assert ["pr", "ready", "https://github.com/o/r/pull/7"] in gh_calls(root)
    assert last(r).startswith("pr-flow: watch merged")


def test_merge_if_only_leaves_a_draft_with_paths_outside_the_prefix_as_draft(repo):
    root, wt = opened(repo)
    head = commit(wt, "code.py")
    git("push", "-q", "-u", "origin", "feat/w", cwd=wt)
    r = run("-C", str(wt), "watch", "--merge-if-only", ".wiki/", cwd=root,
            replay={"pr_view": [pr(checks=[check("SUCCESS")], head=head, isDraft=True)]})
    assert r.returncode == 16, r.stderr
    assert not any(c[:2] == ["pr", "ready"] for c in gh_calls(root))
    assert "gh pr ready https://github.com/o/r/pull/7" in r.stdout


def test_rulesets_the_plan_cannot_have_count_as_no_required_checks(repo):
    # A private repo on GitHub Free answers the rulesets endpoint with a 403; it has no rulesets.
    _, wt = opened(repo)
    r = run("watch", "--merge", "--no-runs-confirm", "0", cwd=wt,
            replay={"pr_view": [pr(checks=[], head=git("rev-parse", "HEAD", cwd=wt))], "workflow_runs": 0,
                    "rules_plan_403": True})
    assert "could not read the checks" not in r.stderr
    assert "no CI applies" in r.stdout


def test_watch_on_main_without_a_pr_names_the_worktree_commands(repo):
    root, wt = opened(repo)
    r = run("watch", cwd=root)
    assert r.returncode == 2
    assert f"pr-flow -C {wt} watch" in r.stderr


@pytest.mark.parametrize("verb", ["watch", "open"])
def test_on_main_only_worktrees_that_this_side_can_reach_get_a_command(repo, verb):
    root, wt = opened(repo)
    here = from_the_other_side(root)
    for name in ("v", "deleted"):
        assert run("start", name, cwd=here).returncode == 0
    v = here / ".claude" / "worktrees" / "feat-v"
    shutil.rmtree(v.with_name("feat-deleted"))
    r = run(verb, cwd=here)
    assert r.returncode == 2 and [line.split(f" {verb}")[0] for line in r.stderr.splitlines()[1:-1]] == [f"pr-flow -C {v}"], r.stderr
    assert "out of reach here" in r.stderr and r.stderr.endswith(": feat/w)\n"), r.stderr
    shutil.rmtree(v)
    r = run(verb, cwd=here)
    assert "pr-flow -C" not in r.stderr and "no worktree yet" not in r.stderr and r.stderr.endswith(": feat/w)\n"), r.stderr


@pytest.mark.parametrize("on", ["feat/w", "a detached HEAD"])
def test_in_a_worktree_of_the_other_side_the_refusal_names_the_dev_container(repo, on):
    root, wt = opened(repo)
    if on != "feat/w":
        git("switch", "-q", "--detach", cwd=wt)
    (wt / "sub").mkdir()
    here = from_the_other_side(root)
    folder = here / wt.relative_to(root)
    r = run("-C", str(folder / "sub"), "watch", cwd=here)
    assert r.returncode == 2 and f"{on} is checked out in {folder}, but git lists that worktree as {wt}, " in r.stderr, r.stderr
    assert "dev container" in r.stderr and f"worktree repair {folder}, " in r.stderr and "not in a git checkout" not in r.stderr, r.stderr
    git("worktree", "prune", cwd=here)   # without git's record there is nothing to say about it
    r = run("-C", str(folder), "watch", cwd=here)
    assert r.returncode == 2 and "is not in a git checkout" in r.stderr and "Traceback" not in r.stderr, r.stderr


def test_outside_a_git_checkout_the_refusal_names_dash_c(repo, tmp_path):
    r = run("watch", cwd=tmp_path)
    assert r.returncode == 2
    assert "pass -C <repo or worktree path>" in r.stderr and "Traceback" not in r.stderr


def test_merge_if_only_counts_the_path_a_file_was_moved_from(repo):
    root, wt = opened(repo)
    (wt / ".wiki").mkdir()
    git("mv", "README.md", ".wiki/readme.md", cwd=wt)
    git("commit", "-q", "-m", "move", cwd=wt)
    git("push", "-q", "-u", "origin", "feat/w", cwd=wt)
    r = run("-C", str(wt), "watch", "--merge-if-only", ".wiki/", cwd=root,
            replay={"pr_view": [pr(checks=[check("SUCCESS")], head=git("rev-parse", "HEAD", cwd=wt))]})
    assert "1 path(s) outside .wiki/ (e.g. README.md)" in r.stdout, r.stdout + r.stderr
    assert not any(c[:2] == ["pr", "merge"] for c in gh_calls(root))


def test_merge_if_only_diffs_against_the_base_the_pr_targets_now(repo):
    # Started on feat/a, then retargeted to main: a merge would land feat/a's commits as well.
    root, _ = repo
    assert run("start", "a", cwd=root).returncode == 0
    a = root / ".claude" / "worktrees" / "feat-a"
    commit(a, "code.py")
    git("push", "-q", "-u", "origin", "feat/a", cwd=a)
    assert run("start", "w", "--base", "feat/a", cwd=root).returncode == 0
    wt = root / ".claude" / "worktrees" / "feat-w"
    head = commit(wt, ".wiki/note.md")
    git("push", "-q", "-u", "origin", "feat/w", cwd=wt)
    r = run("-C", str(wt), "watch", "--merge-if-only", ".wiki/", cwd=root,
            replay={"pr_view": [dict(pr(checks=[check("SUCCESS")], head=head), baseRefName="main")]})
    assert "1 path(s) outside .wiki/ (e.g. code.py)" in r.stdout, r.stdout + r.stderr
    assert not any(c[:2] == ["pr", "merge"] for c in gh_calls(root))


def review_required(checks=(), head="h1"):
    return pr(checks=checks, review="REVIEW_REQUIRED", mergeStateStatus="BLOCKED", head=head)


def test_required_review_with_no_checks_yet_waits_for_ci_before_calling_it_green(repo):
    _, wt = opened(repo)
    r = run("watch", cwd=wt, replay={"pr_view": [review_required(), review_required([check("FAILURE")])]})
    assert last(r).startswith("pr-flow: watch checks-failed"), r.stdout + r.stderr
    assert "CI is green" not in r.stdout


def test_required_review_with_no_checks_past_the_grace_window_is_awaiting_review(repo):
    _, wt = opened(repo)
    r = run("watch", "--merge", "--no-checks-grace", "0", cwd=wt, replay={"pr_view": [review_required()]})
    assert r.returncode == 16, r.stdout + r.stderr
    assert "no checks reported for this head" in r.stdout and "waiting on required review" in r.stdout
    assert not any(c[:2] == ["pr", "merge"] for c in gh_calls(wt))


def test_required_review_on_a_repo_without_ci_is_awaiting_review_after_the_runs_check(repo):
    _, wt = opened(repo)
    r = run("watch", "--no-runs-confirm", "0", cwd=wt,
            replay={"pr_view": [review_required(head=commit(wt, "docs/a.md"))], "workflow_runs": 0,
                    "rules_plan_403": True})
    assert r.returncode == 16, r.stdout + r.stderr
    assert "no CI applies" in r.stdout and "waiting on required review" in r.stdout


def test_watch_carries_on_from_the_main_checkout_when_its_worktree_is_removed(repo):
    root, wt = opened(repo)
    going = pr(checks=[check("", "IN_PROGRESS")])
    r = run("-C", str(wt), "watch", cwd=root,
            replay={"pr_view": [going, {"__fail__": True, "__rmtree__": str(wt)}, going, pr(checks=[check("SUCCESS")])]})
    assert r.returncode == 0, r.stdout + r.stderr
    assert last(r) == "pr-flow: watch green https://github.com/o/r/pull/7"
    assert f"{wt} was removed; watching https://github.com/o/r/pull/7 from {root}" in r.stderr


def test_a_worktree_removed_in_the_middle_of_a_poll_ends_the_watch_with_a_message(repo):
    root, wt = opened(repo)
    r = run("-C", str(wt), "watch", cwd=root,
            replay={"pr_view": [dict(pr(checks=[check("", "IN_PROGRESS")]), __rmtree__=str(wt))]})
    assert r.returncode == 2
    assert "was removed while pr-flow ran in it" in r.stderr and "Traceback" not in r.stderr


def test_watch_on_a_branch_without_a_pr_stops_after_three_polls(repo):
    _, wt = opened(repo)
    r = run("watch", cwd=wt,
            replay={"pr_view": [{"__fail__": 'no pull requests found for branch "feat/w"'}]})
    assert r.returncode == 2
    assert "feat/w has no PR" in r.stderr and "pr-flow open" in r.stderr
    assert len(gh_calls(wt)) == 3


def test_graphql_owner_and_repo_are_sent_as_strings(repo):
    # gh turns a `-F` value that looks like a number or boolean into one, and the query wants strings
    # (a repo named 2048, an owner named true).
    _, wt = opened(repo)
    r = run("watch", cwd=wt, replay={"pr_view": [pr(checks=[check("SUCCESS")])]})
    assert r.returncode == 0, r.stderr
    call = next(c for c in gh_calls(wt) if c[:2] == ["api", "graphql"])
    assert call[call.index("o=o") - 1] == "-f" and call[call.index("r=r") - 1] == "-f"
    assert call[call.index("n=7") - 1] == "-F"


def test_green_names_the_merge_command_to_use_on_the_users_go(repo):
    _, wt = opened(repo)
    r = run("watch", cwd=wt, replay={"pr_view": [pr(checks=[check("SUCCESS")])]})
    assert r.returncode == 0 and last(r).startswith("pr-flow: watch green")
    assert "pr-flow watch --merge" in r.stdout and "gh pr merge" in r.stdout


@pytest.mark.parametrize(("yaml_body", "changed"), [
    ("on:\n  pull_request:\n    paths:\n    - 'src/**'\n", "src/a.py"),          # a list at its key's indent
    ("on:\n- push\n- pull_request\n", "README.md"),                            # the same, at the top level
    ("on:\n  pull_request:\n    paths: ['db/[0-9]*.sql']\n", "db/5_add.sql"),     # a [...] range
    ("on:\n  pull_request:\n    paths: ['c\\+\\+/**']\n", "c++/main.cpp"),   # an escaped special character
    ("on:\n  push:\n    branches: [main]\n    paths: &p ['src/**']\n  pull_request:\n    paths: *p\n",
     "src/a.py"),                                                                    # an anchor and its alias
    ("on:\n  pull_request:\n    paths: [\n      'src/**'\n    ]\n", "src/a.py"),  # a list over several lines
    ("on: [\n  push,\n  pull_request\n]\n", "README.md"),
    ("on:\n  push:\n    paths: ['src/**']\n", "docs/x.md"),                       # a push diff can be wider than the PR's
    ("on:\n  pull_request_review:\n    types: [submitted]\n", "README.md"),        # CI that starts on approval
    ("on:\n  pull_request:\n    paths: |\n      src/**\n", "src/a.py"),            # a block scalar
    ("on:\n  pull_request:\n    paths: !!seq ['src/**']\n", "src/a.py"),           # a tag
    ("x: &t\n  pull_request: {}\non:\n  <<: *t\n", "src/a.py"),                     # a merge key
    ("on:\n  pull_request:\n    paths: ['src/**', '!src/a[']\n", "src/a.py"),     # a pattern that cannot compile
])
def test_zero_runs_is_not_no_ci_for_a_trigger_form_github_runs(repo, yaml_body, changed):
    _, wt = opened(repo)
    wf = wt / ".github" / "workflows"
    wf.mkdir(parents=True)
    (wf / "ci.yml").write_text(yaml_body + "jobs: {}\n")
    r = run("watch", "--merge", "--no-runs-confirm", "0", "--no-checks-grace", "0", cwd=wt,
            replay={"pr_view": [pr(checks=[], head=commit(wt, changed))], "workflow_runs": 0})
    assert r.returncode == 0, r.stderr
    assert "no CI applies" not in r.stdout and "refusing --merge" in r.stdout


def test_zero_runs_is_not_no_ci_when_the_base_gained_a_workflow_after_the_branch(repo):
    # pull_request runs the workflow in the PR's merge commit, so a base-only workflow runs too.
    root, wt = opened(repo)
    wf = root / ".github" / "workflows"
    wf.mkdir(parents=True)
    (wf / "ci.yml").write_text("on: pull_request\njobs: {}\n")
    git("add", ".github", cwd=root)
    git("commit", "-q", "-m", "ci", cwd=root)
    git("push", "-q", "origin", "main", cwd=root)
    r = run("watch", "--merge", "--no-runs-confirm", "0", "--no-checks-grace", "0", cwd=wt,
            replay={"pr_view": [pr(checks=[], head=commit(wt, "docs/a.md"))], "workflow_runs": 0})
    assert r.returncode == 0, r.stderr
    assert "no CI applies" not in r.stdout and "refusing --merge" in r.stdout


def test_a_list_at_its_keys_indent_still_allows_the_no_ci_green_for_a_docs_change(repo):
    _, wt = opened(repo)
    wf = wt / ".github" / "workflows"
    wf.mkdir(parents=True)
    (wf / "ci.yml").write_text("on:\n  pull_request:\n    paths:\n    - 'src/**'\njobs: {}\n")
    r = run("watch", "--merge", "--no-runs-confirm", "0", cwd=wt,
            replay={"pr_view": [pr(checks=[], head=commit(wt, "docs/a.md"))], "workflow_runs": 0})
    assert r.returncode == 0, r.stderr
    assert "no CI applies" in r.stdout and last(r).startswith("pr-flow: watch merged")



def job(name, conclusion, run=1, id=11, workflow="ci", status="COMPLETED"):
    return {"__typename": "CheckRun", "name": name, "workflowName": workflow, "status": status, "conclusion": conclusion,
            "detailsUrl": f"https://github.com/o/r/actions/runs/{run}/job/{id}"}


LIMIT = "2026-12-09T23:03:50Z ##[error]API rate limit exceeded for installation. If you reach out to GitHub Support"
OUTAGE = "x ##[error]fatal: unable to access 'https://github.com/o/r/': The requested URL returned error: 503"


def reruns(wt):
    return [c[2] for c in gh_calls(wt) if c[:2] == ["run", "rerun"]]


def test_a_failure_waits_for_the_other_checks_and_names_them_all(repo):
    _, wt = opened(repo)
    r = run("watch", cwd=wt, env={"PR_FLOW_SLEEP": "0.005"}, replay={"pr_view": [
        pr(checks=[job("a", "FAILURE"), job("b", "", id=12, status="IN_PROGRESS")]),
        pr(checks=[job("a", "FAILURE"), job("b", "FAILURE", id=12)])]})
    assert r.returncode == 10 and "2 check(s) failed: a, b" in r.stdout, r.stdout


def test_a_failure_does_not_wait_past_the_settle_time(repo):
    _, wt = opened(repo)
    r = run("watch", cwd=wt, replay={"pr_view": [pr(checks=[job("a", "FAILURE"), job("b", "", id=12, status="QUEUED")])]})
    assert r.returncode == 10 and "1 still running, which may fail too: b" in r.stdout


def test_a_failure_that_the_base_has_too_is_named(repo):
    _, wt = opened(repo)
    ran = lambda name, conclusion: {"name": name, "conclusion": conclusion,
                                    "checkSuite": {"workflowRun": {"workflow": {"name": "ci"}}}}
    r = run("watch", cwd=wt, replay={
        "pr_view": [pr(checks=[job("a", "FAILURE"), job("b", "FAILURE", id=12)])],
        "base_checks": [[ran("a", ""), ran("b", "SUCCESS")], [ran("a", "SKIPPED")], [ran("a", "FAILURE"), ran("b", "FAILURE")]]})
    assert "a also fails on main" in r.stdout and "b also fails" not in r.stdout


@pytest.mark.parametrize("log", [LIMIT, OUTAGE, OUTAGE + "\nx ##[error]The process '/usr/bin/git' failed with exit code 128"])
def test_a_github_failure_is_rerun_once_and_then_watched(repo, log):
    _, wt = opened(repo)
    old = pr(checks=[job("a", "FAILURE")])
    r = run("watch", cwd=wt, replay={"pr_view": [old, old, pr(checks=[job("a", "SUCCESS", id=21)])], "job_logs": {"11": log},
                                     "gh_old": log == OUTAGE})
    assert r.returncode == 0 and "reran a once" in r.stdout, r.stdout + r.stderr
    assert reruns(wt) == ["1"]


def test_a_github_failure_that_comes_back_after_its_rerun_is_reported(repo):
    _, wt = opened(repo)
    replay = {"pr_view": [pr(checks=[job("a", "FAILURE")]), pr(checks=[job("a", "FAILURE", id=21)])],
              "job_logs": {"11": LIMIT, "21": LIMIT}}
    r = run("watch", cwd=wt, replay=replay)
    assert r.returncode == 10 and "a failed on a GitHub limit, not on the change" in r.stdout
    (wt / ".gh-log").unlink()
    assert run("watch", cwd=wt, replay=replay).returncode == 10   # nor by the next watch
    assert reruns(wt) == []


@pytest.mark.parametrize("log", [
    "x ##[error]Process completed with exit code 1.",
    "FAILED test_limits.py - API rate limit exceeded for installation\nx ##[error]Process completed with exit code 1.",
    LIMIT + "\nx ##[error]Unhandled error: TypeError",
    "x ##[error]Process completed with exit code 1.\n" + LIMIT, LIMIT + "\nx ##[error]Process completed with exit code 1.",
    "x ##[error]AssertionError: expected 'ok' got 'API rate limit exceeded for user'", "x ##[error]The operation was canceled.", ""])
def test_a_failure_that_may_be_the_changes_is_never_rerun(repo, log):
    _, wt = opened(repo)
    r = run("watch", cwd=wt, replay={"pr_view": [pr(checks=[job("a", "FAILURE")])], "job_logs": {"11": log}})
    assert r.returncode == 10 and reruns(wt) == []


def test_a_github_failure_beside_a_real_one_is_not_rerun(repo):
    _, wt = opened(repo)
    r = run("watch", cwd=wt, replay={"pr_view": [pr(checks=[job("a", "FAILURE"), job("b", "FAILURE", id=12)])], "job_logs": {"11": LIMIT}})
    assert r.returncode == 10 and reruns(wt) == [] and "gh run rerun 1 --failed" in r.stdout


def test_a_run_is_rerun_only_once_it_has_ended(repo):
    _, wt = opened(repo)
    r = run("watch", cwd=wt, replay={"job_logs": {"11": LIMIT}, "pr_view": [
        pr(checks=[job("a", "FAILURE"), job("b", "", id=12, status="IN_PROGRESS")]),
        pr(checks=[job("a", "FAILURE"), job("b", "SUCCESS", id=12)]), pr(checks=[job("a", "SUCCESS", id=21)])]})
    calls = gh_calls(wt)
    assert r.returncode == 0 and sum(c[:2] == ["pr", "view"] for c in calls[:next(i for i, c in enumerate(calls) if c[:2] == ["run", "rerun"])]) == 2


def test_a_failed_approval_check_alone_is_a_failure_and_no_crash(repo):
    _, wt = opened(repo)
    r = run("watch", cwd=wt, replay={"pr_view": [pr(checks=[status("UI Tests", "FAILURE")])]})
    assert r.returncode == 10 and "1 check(s) failed: UI Tests" in r.stdout, r.stderr


def test_merge_tries_again_when_another_pr_merged_first(repo):
    _, wt = opened(repo)
    view = [pr(checks=[check("SUCCESS")])]
    r = run("watch", "--merge", cwd=wt, replay={"pr_view": view, "merge_races": 2})
    assert r.returncode == 0 and "watch merged" in last(r), r.stderr
    r = run("watch", "--merge", cwd=wt, replay={"pr_view": view, "merge_races": 3})
    assert r.returncode == 2 and "Base branch was modified" in r.stderr


def test_a_refused_rerun_does_not_make_the_next_watch_rerun_the_others_again(repo):
    _, wt = opened(repo)
    replay = {"pr_view": [pr(checks=[job("a", "FAILURE"), job("b", "FAILURE", run=2, id=12)])],
              "job_logs": {"11": LIMIT, "12": LIMIT}, "rerun_refused": ["1", "2"]}
    assert "could not rerun" in run("watch", cwd=wt, replay=replay).stderr
    assert run("watch", cwd=wt, replay=replay).returncode == 10
    assert len(reruns(wt)) == 1


@pytest.mark.parametrize("log", ["", LIMIT])
def test_a_known_failure_at_the_deadline_is_not_a_timeout(repo, log):
    _, wt = opened(repo)
    view = pr(checks=[job("a", "FAILURE"), job("b", "", id=12, status="IN_PROGRESS")])
    r = run("watch", "--timeout", "0.5", "--interval", "0.1", cwd=wt, env={"PR_FLOW_SLEEP": "0.0001" if log else "1"},
            replay={"pr_view": [view], "job_logs": {"11": log}})
    assert r.returncode == 10 and "check(s) failed: a" in r.stdout, r.stdout + r.stderr


def test_a_job_skipped_behind_a_rerun_one_is_not_a_pass_until_the_run_ends(repo):
    _, wt = opened(repo)
    old = [job("a", "FAILURE"), job("b", "SKIPPED", id=12)]
    early, end = [job("a", "SUCCESS", id=21), old[1]], [job("a", "SUCCESS", id=21), job("b", "FAILURE", id=22)]
    r = run("watch", "--merge", cwd=wt, replay={"job_logs": {"11": LIMIT, "22": ""}, "run_busy": 1, "pr_view": [
        pr(checks=old), pr(checks=early), pr(checks=early), pr(checks=end)]})
    assert r.returncode == 10 and "1 check(s) failed: b" in r.stdout, r.stdout + r.stderr


NO_CI = dict(workflow_runs=0, required_checks=[])


@pytest.mark.parametrize("review", ["", "REVIEW_REQUIRED"])
@pytest.mark.parametrize("ci", [True, False])
def test_await_approval_merges_only_after_a_person_approves(repo, review, ci):
    _, wt = opened(repo)
    head = commit(wt, "docs/a.md")
    kw = dict(checks=[check("SUCCESS")] if ci else [], head=head)
    waits = pr(review=review, mergeStateStatus="BLOCKED" if review else "CLEAN", **kw)
    r = run("watch", "--merge", "--await-approval", "--no-runs-confirm", "0", cwd=wt, replay={
        "pr_view": [waits, waits, waits, waits, pr(review=review and "APPROVED", **kw)], **({} if ci else NO_CI),
        "approvals": [[["APPROVED", "User", head]]] if review else
                     [[], [["APPROVED", "Bot", head]], [["APPROVED", "User", "older"]], [["APPROVED", "User", head]]]})
    assert r.returncode == 0 and "watch merged" in last(r), r.stdout + r.stderr
    before = gh_calls(wt)
    before = before[:next(i for i, c in enumerate(before) if c[:2] == ["pr", "merge"])]
    assert sum(any("latestOpinionatedReviews" in a for a in c) for c in before) == (1 if review else 4)
    assert r.stderr.count("then merging") == 1


def test_await_approval_leaves_an_older_approval_to_a_repo_that_requires_reviews(repo):
    _, wt = opened(repo)
    r = run("watch", "--merge", "--await-approval", cwd=wt, replay={
        "pr_view": [pr(checks=[check("SUCCESS")], review="APPROVED")], "approvals": [[["APPROVED", "User", "older"]]]})
    assert r.returncode == 0 and "watch merged" in last(r), r.stdout + r.stderr


@pytest.mark.parametrize("view, replay", [(pr(checks=[check("SUCCESS")]), {}), (pr(), NO_CI)])
def test_await_approval_never_merges_unapproved(repo, view, replay):
    _, wt = opened(repo)
    head = commit(wt, "docs/a.md")
    r = run("watch", "--merge", "--await-approval", "--no-runs-confirm", "0", "--timeout", "1", cwd=wt,
            replay={"pr_view": [dict(view, headRefOid=head)], **replay})
    assert r.returncode == 16 and not any(c[:2] == ["pr", "merge"] for c in gh_calls(wt)), r.stdout + r.stderr


def test_a_failure_that_was_rerun_to_green_is_not_reported_when_nobody_approves(repo, tmp_path):
    # It must read the PR twice before the timeout, also on a slow computer: so a wait counts in full, but takes no time.
    # One below a second is real: subprocess has those, in a loop, while a command that closed its output has yet to end.
    (tmp_path / "sitecustomize.py").write_text("import time\nreal, sleep, waited = time.time, time.sleep, []\n"
                                               "time.time = lambda: real() + sum(waited)\n"
                                               "time.sleep = lambda s: waited.append(s) if s >= 1 else sleep(s)\n")
    _, wt = opened(repo)
    running = dict(check("", "IN_PROGRESS"), name="other")
    r = run("watch", "--merge", "--await-approval", "--timeout", "200", cwd=wt, env={"PR_FLOW_SLEEP": "1", "PYTHONPATH": str(tmp_path)}, replay={
        "pr_view": [pr(checks=[check("FAILURE"), running]), pr(checks=[check("SUCCESS")])]})
    assert r.returncode == 16, r.stdout + r.stderr


def test_await_approval_gives_up_as_awaiting_review_and_does_not_merge(repo):
    _, wt = opened(repo)
    r = run("watch", "--merge", "--await-approval", "--timeout", "0.3", cwd=wt, replay={
        "pr_view": [pr(checks=[check("SUCCESS")])], "approvals": [[["CHANGES_REQUESTED", "User"]]]})
    assert r.returncode == 16 and "waiting on an approval" in r.stdout, r.stdout
    assert not any(c[:2] == ["pr", "merge"] for c in gh_calls(wt))


def test_await_approval_still_ends_on_a_failed_check(repo):
    _, wt = opened(repo)
    r = run("watch", "--merge", "--await-approval", cwd=wt, replay={
        "pr_view": [pr(checks=[check("SUCCESS")]), pr(checks=[check("FAILURE")], head="h2")]})
    assert r.returncode == 10


def test_await_approval_needs_a_merge_flag(repo):
    _, wt = opened(repo)
    r = run("watch", "--await-approval", cwd=wt, replay={"pr_view": [pr(checks=[check("SUCCESS")])]})
    assert r.returncode == 2 and "--merge" in r.stderr


def test_awaiting_review_under_merge_names_the_flag_that_waits(repo):
    _, wt = opened(repo)
    view = pr(checks=[check("SUCCESS")], review="REVIEW_REQUIRED", mergeStateStatus="BLOCKED")
    assert "--await-approval" in run("watch", "--merge", cwd=wt, replay={"pr_view": [view]}).stdout
    assert "--await-approval" not in run("watch", cwd=wt, replay={"pr_view": [view]}).stdout
