"""`watch` waits for `gh event listen`. In these tests the PR changes only when the listener's script says so and the
polling interval is longer than the watch, so a verdict in time came from the event."""
import json
import os
import signal
import subprocess
import sys
import time

import pytest
from pr_flow_testlib import SCRIPT, gh_calls, git, popen, run
from test_teardown import alive
from test_watch import LIMIT, check, commit, job, last, opened, pr, status

ATTACHED = "Listening for events.\nChanges made before this point are not reported; read the current state now."
EVENT = json.dumps({"type": "com.github.pull_request.check_suite.status.changed.v1", "data": {"conclusion": "failure"}})
RUNNING, GREEN = pr(checks=[check("", "IN_PROGRESS")]), pr(checks=[check("SUCCESS")])
SLOW = ("--interval", "1000", "--interval-max", "1000", "--timeout", "15")
SCALE = {"PR_FLOW_SLEEP": "0.1"}   # the pause after an event is 0.3 s; the longest wait (15 s left) is 1.5 s


def watch(wt, events, *args, views=(RUNNING,), env=SCALE, **replay):
    return run("watch", *args, cwd=wt, env=env, events=events, replay={"pr_view": list(views), **replay})


def reads(wt):
    return sum(c[:2] == ["pr", "view"] for c in gh_calls(wt))


def waits(r):
    return [line.split("next poll in ")[1].split("s")[0] for line in r.stderr.splitlines() if "next poll in" in line]


def listener(wt):
    """(pid, argv, cwd) of the listener, once it has done its script."""
    path = wt / ".gh-events.pid"
    while not path.exists():
        time.sleep(0.02)
    return json.loads(path.read_text())


def test_an_event_ends_the_watch_and_never_is_the_verdict(repo):
    _, wt = opened(repo)
    # EVENT says "failure"; the PR says it passed, and only the PR counts.
    r = watch(wt, [ATTACHED, {"reads": 2}, {"view": GREEN}, EVENT], *SLOW)
    assert r.returncode == 0 and last(r).startswith("pr-flow: watch green"), r.stdout + r.stderr
    assert waits(r) == ["1000", "180"] and reads(wt) == 3


def test_what_happened_before_the_listener_attached_is_read(repo):
    _, wt = opened(repo)
    r = watch(wt, [{"view": GREEN}, ATTACHED], *SLOW)
    assert r.returncode == 0 and reads(wt) == 2, r.stdout + r.stderr


def test_what_happened_during_a_reconnect_is_read(repo):
    _, wt = opened(repo)
    r = watch(wt, [ATTACHED, {"reads": 2}, "Event stream closed, reconnecting.", {"reads": 3}, {"view": GREEN}, ATTACHED], *SLOW)
    assert r.returncode == 0 and reads(wt) == 4, r.stdout + r.stderr


def test_an_event_that_changes_nothing_keeps_waiting(repo):
    _, wt = opened(repo)
    r = watch(wt, [ATTACHED, {"reads": 2}, EVENT, {"reads": 3}, {"view": GREEN}, EVENT], *SLOW)
    assert r.returncode == 0 and waits(r) == ["1000", "180", "180"], r.stdout + r.stderr


def test_a_lost_event_costs_one_quiet_time(repo):
    _, wt = opened(repo)
    r = watch(wt, [ATTACHED, {"reads": 2}, {"view": GREEN}], "--interval", "1000", env={"PR_FLOW_SLEEP": "0.005"})
    assert r.returncode == 0 and waits(r)[-1] == "180", r.stdout + r.stderr


def test_without_events_it_polls_as_before_and_says_so_once(repo):
    # An older gh; a full account, GitHub Enterprise and a rejected token end the listener in the same way.
    _, wt = opened(repo)
    r = watch(wt, ['unknown command "event" for "gh"\n\nUsage:  gh <command> <subcommand> [flags]', 1],
              "--interval", "4", "--interval-max", "9", views=[RUNNING] * 4 + [GREEN])
    assert r.returncode == 0 and waits(r) == ["4", "6", "9", "9"], r.stdout + r.stderr
    assert r.stderr.count("no events from GitHub") == r.stderr.count('(unknown command "event"') == 1, r.stderr
    assert "when GitHub reports" not in r.stderr


def test_a_listener_that_dies_later_falls_back_to_polling(repo):
    _, wt = opened(repo)
    r = watch(wt, [ATTACHED, {"reads": 2}, "HTTP 401: Bad credentials", 1], "--interval", "20", "--interval-max", "30",
              views=[RUNNING] * 3 + [GREEN])
    assert r.returncode == 0 and waits(r) == ["20", "180", "30"], r.stdout + r.stderr
    assert r.stderr.count("no events from GitHub") == r.stderr.count("(HTTP 401") == 1, r.stderr


@pytest.mark.parametrize("view", [{"__fail__": "HTTP 502"}, pr(checks=[check("SUCCESS")], mergeable="UNKNOWN")])
def test_events_do_not_use_up_the_limits_that_count_reads(repo, view):
    # Ten failed reads, or ten UNKNOWN ones, end the watch; in an outage the listener speaks up again and again.
    _, wt = opened(repo)
    began = time.time()
    r = watch(wt, [ATTACHED, {"reads": 2}, EVENT, {"reads": 3}, EVENT, {"reads": 4}, ATTACHED, {"reads": 5}, EVENT],
              "--interval", "5", "--interval-max", "9", "--no-checks-poll", "9", views=[RUNNING, RUNNING] + [view] * 3 + [GREEN])
    assert r.returncode == 0 and waits(r) == ["5", "180", "9", "9", "9"], r.stdout + r.stderr
    assert time.time() - began > 2.7, "an event cut a counted wait short"


def test_a_listener_that_is_not_attached_changes_nothing(repo):
    _, wt = opened(repo)
    began = time.time()
    r = watch(wt, ["Could not create the subscription, retrying: HTTP 503", {"reads": 2}, "Could not create the subscription, retrying: HTTP 503"],
              "--interval", "8", "--interval-max", "9", views=[RUNNING] * 3 + [GREEN])
    assert r.returncode == 0 and waits(r) == ["8", "9", "9"], r.stdout + r.stderr
    assert "when GitHub reports" not in r.stderr and time.time() - began > 2.6


def test_a_lost_stream_is_polled_until_it_attaches_again(repo):
    _, wt = opened(repo)
    began = time.time()
    r = watch(wt, [ATTACHED, {"reads": 2}, "Event stream failed, reconnecting: unexpected EOF", {"reads": 4}, ATTACHED, {"reads": 5}, {"view": GREEN}, EVENT],
              "--interval", "5", "--interval-max", "9")
    assert r.returncode == 0 and waits(r) == ["5", "180", "9", "9", "180"], r.stdout + r.stderr
    assert time.time() - began < 18, "the loss did not end the quiet wait"


@pytest.mark.parametrize("view", [
    pr(checks=[check("SUCCESS"), status("ext", "PENDING")]),                 # a commit status sends no event
    pr(checks=[dict(check("", "IN_PROGRESS"), workflowName="CodeQL")]),      # nor does GitHub's default CodeQL setup
    pr(checks=[check("SUCCESS")], mergeable="UNKNOWN"),                      # nor does its answer on mergeability
    pr(checks=[job("a", "FAILURE"), job("b", "", id=12, status="IN_PROGRESS")]),   # the hold on a failure ends by the clock
    {"__fail__": "HTTP 502"}])                                               # a read that failed told nothing
def test_what_sends_no_event_is_polled_at_the_usual_pace(repo, view):
    _, wt = opened(repo)
    r = watch(wt, [ATTACHED], "--interval", "5", "--interval-max", "9", "--no-checks-poll", "9",
              views=[RUNNING, view, view, GREEN], job_logs={"11": ""})
    assert r.returncode == 0 and waits(r) == ["5", "8", "9"], r.stdout + r.stderr


def test_a_head_that_lags_the_push_is_polled(repo):
    _, wt = opened(repo)
    pushed = commit(wt, "f")
    git("push", "-q", "-u", "origin", "feat/w", cwd=wt)
    old, new = pr(checks=[check("", "IN_PROGRESS")], head="stale"), pr(checks=[check("SUCCESS")], head=pushed)
    r = watch(wt, [ATTACHED], "--interval", "5", "--no-checks-poll", "9", views=[old, old, new])
    assert r.returncode == 0 and waits(r) == ["5", "8"], r.stdout + r.stderr


def test_the_event_of_one_workflow_is_not_green_while_another_waits_for_its_first_job(repo):
    # The long workflow waits for its concurrency group, so the PR lists no check of it when the short one ends.
    _, wt = opened(repo)
    short = {"id": 123, "name": "short", "path": ".github/workflows/short.yml", "event": "pull_request", "workflow_id": 1,
             "status": "completed", "conclusion": "success"}
    waiting = {**short, "id": 124, "name": "long", "path": ".github/workflows/long.yml", "workflow_id": 2,
               "status": "pending", "conclusion": None}
    both = pr(checks=[check("SUCCESS"), check("SUCCESS", url="https://github.com/o/r/actions/runs/124/job/9")])
    r = watch(wt, [ATTACHED, {"reads": 2}, {"view": GREEN}, EVENT, {"reads": 4}, {"view": both}],
              "--merge", "--interval", "20", "--interval-max", "20",
              runs=[[short, waiting], [short, waiting], [short, {**waiting, "status": "completed", "conclusion": "success"}]])
    calls = [c[:2] for c in gh_calls(wt)]
    assert "watch merged" in last(r) and waits(r) == ["20", "180", "20", "20"], r.stdout + r.stderr
    assert calls[:calls.index(["pr", "merge"])].count(["pr", "view"]) == 5


def test_a_rerun_is_polled_until_its_result_is_read(repo):
    # The read that sees the rerun end still shows it as queued, so the next read must not wait for an event.
    _, wt = opened(repo)
    r = watch(wt, [ATTACHED], "--interval", "0.1", env={"PR_FLOW_SLEEP": "0.001"}, job_logs={"11": LIMIT}, run_busy=1,
              views=[RUNNING, RUNNING] + [pr(checks=[job("a", "FAILURE")])] * 40 + [pr(checks=[job("a", "SUCCESS", id=21)])])
    assert "reran a once" in r.stdout and waits(r)[-1] != "180", r.stdout + r.stderr


def test_a_required_check_that_has_not_reported_is_polled(repo):
    _, wt = opened(repo)
    r = watch(wt, [ATTACHED], "--interval", "5", "--interval-max", "9", required_checks=["ci", "late"],
              views=[GREEN, GREEN, pr(checks=[check("SUCCESS"), status("late", "SUCCESS")])])
    assert r.returncode == 0 and waits(r) == ["5", "8"], r.stdout + r.stderr


def test_an_approval_ends_the_wait_for_it(repo):
    _, wt = opened(repo)
    approved = dict(GREEN, reviewDecision="APPROVED")
    waiting = dict(GREEN, reviewDecision="REVIEW_REQUIRED", mergeStateStatus="BLOCKED")
    r = watch(wt, [ATTACHED, {"reads": 2}, {"view": approved}, EVENT], "--merge", "--await-approval", "--timeout", "15",
              views=[waiting], approvals=[[["APPROVED", "User"]]])
    assert waits(r) == ["300", "300"] and "watch merged" in last(r), r.stdout + r.stderr


@pytest.mark.parametrize("args", [(), ("--merge", "--await-approval")])
def test_only_a_wait_for_an_approval_listens_to_reviews(repo, args):
    _, wt = opened(repo)
    p = popen("watch", *args, cwd=wt, env=SCALE, events=[ATTACHED], replay={"pr_view": [RUNNING]})
    _, argv, cwd = listener(wt)
    p.terminate()
    p.communicate()
    assert ("review.submitted" in argv[argv.index("--event") + 1]) == bool(args)
    assert argv[argv.index("--resource") + 1] == RUNNING["url"] and cwd == str(repo[0].resolve())   # not the worktree


TYPES = [f"com.github.pull_request.{t}.v1" for t in ("check_suite.status.changed", "head.changed", "merge_conflict", "state.changed")]
REVIEWS = "com.github.pull_request.review.submitted.v1"
# Two of this PR, as an earlier `--await-approval` asks for one more type, two that others made for it, and one of another PR.
SUBSCRIPTIONS = {"plain": [RUNNING["url"], *TYPES], "reviews": [RUNNING["url"], REVIEWS, *TYPES], "users": [RUNNING["url"], REVIEWS],
                 "tools": [RUNNING["url"], *TYPES, REVIEWS, "com.github.pull_request.comment.created.v1"], "other": [RUNNING["url"] + "1", *TYPES]}


@pytest.mark.parametrize("views, args, left", [
    ([GREEN], ("--merge",), ["users", "tools", "other"]),
    ([pr(state="CLOSED")], (), ["users", "tools", "other"]),
    ([GREEN], (), list(SUBSCRIPTIONS))])   # its next watch uses the same one
def test_a_pr_that_is_over_gives_its_subscriptions_back(repo, views, args, left):
    _, wt = opened(repo)
    r = watch(wt, [ATTACHED], *args, views=views, subscriptions=SUBSCRIPTIONS)
    assert list(json.loads((wt / ".gh-replay.json").read_text())["subscriptions"]) == left, r.stdout + r.stderr


def test_a_stop_while_subscriptions_are_given_back_loses_no_word_of_the_merge(repo):
    _, wt = opened(repo)
    slow = wt / ".gh-slow"
    p = popen("watch", "--merge", cwd=wt, env=SCALE, events=[ATTACHED], replay={"pr_view": [GREEN], "slow_list": str(slow)})
    while not slow.exists() and p.poll() is None:
        time.sleep(0.02)
    p.send_signal(signal.SIGTERM)
    out, err = p.communicate(timeout=60)
    assert p.returncode == -signal.SIGTERM and out.startswith(f"merged {GREEN['url']}\n"), out + err
    assert out.splitlines()[-1] == f"pr-flow: watch merged {GREEN['url']}"


def test_a_verdict_on_the_first_read_starts_no_listener(repo):
    _, wt = opened(repo)
    assert watch(wt, [ATTACHED], views=[GREEN]).returncode == 0
    assert not (wt / ".gh-events.pid").exists()


@pytest.mark.parametrize("end", ["verdict", "timeout", "error", signal.SIGTERM, signal.SIGHUP, signal.SIGINT])
def test_the_listener_never_outlives_the_watch(repo, end):
    _, wt = opened(repo)
    p = popen("watch", "--timeout", "3" if end == "timeout" else "60", "--interval", "1", "--interval-max", "1", cwd=wt, env=SCALE, events=[ATTACHED],
              replay={"pr_view": [RUNNING]})
    pid = listener(wt)[0]
    assert alive(pid)
    if isinstance(end, signal.Signals):
        p.send_signal(end)
    elif end != "timeout":
        (wt / ".gh-events.view").write_text(json.dumps(GREEN if end == "verdict" else {"__fail__": "HTTP 502"}))
    out, err = p.communicate(timeout=60)
    late = time.monotonic() + 5
    while alive(pid) and time.monotonic() < late:   # a killed one is there until the system has cleared it away
        time.sleep(0.01)
    assert not alive(pid), out + err
    want = {"verdict": 0, "timeout": 14, "error": 2}
    assert p.returncode == (want[end] if end in want else -end), out + err


IN_A_DEL = """import runpy, signal, sys
class Gone:
    def __del__(self): signal.raise_signal(int(sys.argv[2]))
with runpy.run_path(sys.argv[1])["Events"](reviews=False): Gone()
print("it goes on")"""


@pytest.mark.parametrize("end", [signal.SIGTERM, signal.SIGHUP, signal.SIGINT])
def test_a_signal_ends_the_watch_also_where_python_drops_an_exception(end):
    r = subprocess.run([sys.executable, "-c", IN_A_DEL, str(SCRIPT), str(int(end))], capture_output=True, text=True, timeout=30)
    assert (r.returncode, r.stdout) == (-end, ""), r.stderr


def test_a_killed_watch_leaves_a_listener_with_an_end(repo):
    _, wt = opened(repo)
    p = popen("watch", "--timeout", "40", cwd=wt, env=SCALE, events=[ATTACHED], replay={"pr_view": [RUNNING]})
    pid, argv, _ = listener(wt)
    p.kill()
    p.communicate()
    os.kill(pid, signal.SIGKILL)
    assert 0 < int(argv[argv.index("--timeout") + 1]) <= 41


def test_a_nohup_watch_still_ignores_the_hangup(repo):
    _, wt = opened(repo)
    old = signal.signal(signal.SIGHUP, signal.SIG_IGN)
    try:
        p = popen("watch", "--timeout", "60", cwd=wt, env=SCALE, events=[ATTACHED], replay={"pr_view": [RUNNING]})
    finally:
        signal.signal(signal.SIGHUP, old)
    listener(wt)
    p.send_signal(signal.SIGHUP)
    with pytest.raises(subprocess.TimeoutExpired):
        p.wait(timeout=1)
    p.terminate()
    p.communicate()
