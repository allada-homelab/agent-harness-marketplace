"""The part `github-actions`, run as the core runs it: its live check asks `gh`, here a small GitHub of our own with the
runs of a test. The answers have the form in which GitHub gave them on 2026-12-25."""
import json
import os
import subprocess
import sys
import tomllib
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

PART = Path(__file__).resolve().parent.parent / "parts" / "github-actions"
TOML = tomllib.loads((PART / "part.toml").read_text())
STEP = "Prove the new version is running"
SETTINGS = {"step": STEP}
DEPLOY = ".github/workflows/deploy.yml"
JOBS = f"jobs:\n  deploy:\n    steps:\n      - name: {STEP}\n"
FILTERED = f"on:\n  push:\n    paths: ['!docs/**']\n{JOBS}"
FILES = {DEPLOY: FILTERED, ".github/workflows/ci.yml": "on: push\n", ".github/workflows/old": None}   # a folder
A, B, C = "a" * 40, "b" * 40, "c" * 40   # the commits that PRs 1, 2 and 3 brought to the default branch, in this order
MERGED = {A: 1798100000, B: 1798100600, C: 1798101200}
NUMBER = {A: 1, B: 2, C: 3}
GH = """#!{python}
import json, re, sys
from pathlib import Path
here, where = Path(__file__).parent, sys.argv[2]
given = dict(arg.split("=", 1) for flag, arg in zip(sys.argv, sys.argv[1:]) if flag == "-f")
with open(here / "asked.jsonl", "a") as f: f.write(json.dumps(where) + "\\n")
github = json.loads((here / "github.json").read_text())
if github["fails"]: sys.exit(github["fails"])
def answer(it): print(json.dumps(it)); sys.exit()
if where == "graphql" and "owner" in given:
    its = github["notes_files" if given["name"] == "notes" else "files"]
    if its is None: sys.exit("gh: Could not resolve to a Repository with the name 'octocat/notes'.")
    files = [{"path": path, "object": {"text": text} if text else {}} for path, text in its.items()]
    answer({"data": {"repository": {"defaultBranchRef": {"name": github["branch"]},
                                    "object": {"entries": files} if files else None}}})
if where == "graphql":
    line = github["line"]
    has = line[:line.index(re.search(r'oid:"(\\w+)"', given["query"])[1]) + 1]
    asks = re.findall(r'c(\\w+):history\\(first:100,since:"([^"]+)",until:"([^"]+)"', given["query"])
    answer({"data": {"repository": {"object": {
        f"c{sha}": {"nodes": [{"oid": one} for one in has if since <= github["dates"][one] <= until]}
        for sha, since, until in asks}}}})
if given and "GET" not in sys.argv: sys.exit("gh sends a POST when it is given fields")
repo, rest = re.fullmatch(r"repos/([^/]+/[^/]+)/actions/([^?]+).*", where).groups()
runs = [run for run in github["runs"] if run["repo"] == repo]
if job := re.fullmatch(r"runs/(\\d+)/jobs", rest):
    answer({"jobs": next(run["jobs"] for run in runs if run["id"] == int(job[1]))})
if re.fullmatch(r"workflows/[^/]+", rest): answer({"state": github["state"]})
if file := re.fullmatch(r"workflows/([^/]+)/runs", rest):
    runs = [run for run in runs if run["path"].endswith("/" + file[1])]
since = re.fullmatch(">=(.*)", given.get("created", ">="))[1]
runs = [run for run in runs if given["branch"] == run["head_branch"] and run["created_at"] >= since
        and all(given.get(name, run[name]) == run[name] for name in ("event", "head_sha"))]
answer({"workflow_runs": sorted(runs, key=lambda run: run["created_at"], reverse=True)[:int(given["per_page"])]})
"""


def iso(t):
    return datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def link(number):
    return f"https://github.com/octocat/hello/actions/runs/{number}"


def run(number, sha, ended="success", steps=("success",), status="completed", **its):
    """A run of the deploy, started three seconds after `sha` was merged. `steps`: how the step ended in each of its
    jobs, None in one that never came to it."""
    build = {"name": "Build", "conclusion": "success"}
    jobs = [{"steps": [build, {"name": STEP, "conclusion": end}] if end else [build]} for end in steps]
    return {"id": number, "run_attempt": 1, "head_sha": sha, "head_branch": "main", "event": "push", "path": DEPLOY,
            "status": status, "conclusion": ended if status == "completed" else None, "html_url": link(number),
            "created_at": iso(MERGED[sha] + 3), "repo": "octocat/hello", "jobs": jobs, **its}


def cancelled(number, sha):
    return run(number, sha, "cancelled", steps=())   # one that waited for its turn has no jobs


@pytest.fixture
def github(tmp_path):
    """`look(run(…), …, merged=[A])`: {number: (state, say)} of these PRs, and of those of another repo in `notes`.
    `error(…)`: the error in its place. `keep`: what a look keeps, which the next one is told. `asked()`: what
    GitHub was asked since the last time."""
    (tmp_path / "gh").write_text(GH.replace("{python}", sys.executable))
    (tmp_path / "gh").chmod(0o755)
    keep = {}

    def says(*runs, merged=(A,), notes=(), settings=SETTINGS, path=tmp_path, now=1798127000, **more):
        prs = [*(("octocat/hello", sha) for sha in merged), *(("octocat/notes", sha) for sha in notes)]
        (tmp_path / "github.json").write_text(json.dumps({
            "runs": runs, "files": FILES, "notes_files": FILES, "branch": "main", "line": [A, B, C], "fails": "",
            "state": "active", "dates": {sha: iso(at) for sha, at in MERGED.items()}, **more}))
        ask = {"contract": 1, "now": now, "settings": settings, "keep": keep, "answers": [], "merged": [
            {"pr": f"https://github.com/{repo}/pull/{NUMBER[sha]}", "sha": sha, "at": MERGED[sha], "files": []}
            for repo, sha in prs]}
        ran = subprocess.run([sys.executable, "live.py"], cwd=PART, input=json.dumps(ask), capture_output=True,
                             text=True, env={"PATH": str(path)}, check=True)
        return json.loads(ran.stdout)

    def look(*runs, **more):
        said = says(*runs, **more)
        keep.clear()
        keep.update(said["keep"])
        return {int(one["pr"].rpartition("/")[2]): (one["state"], one["say"]) for one in said["live"]}

    def asked():
        lines = (tmp_path / "asked.jsonl").read_text().splitlines() if (tmp_path / "asked.jsonl").exists() else []
        (tmp_path / "asked.jsonl").unlink(missing_ok=True)
        return [json.loads(line).replace("repos/octocat/hello/actions/", "") for line in lines]
    return SimpleNamespace(look=look, error=lambda *runs, **more: says(*runs, **more)["error"], keep=keep, asked=asked,
                           path=tmp_path)


def states(said):
    return {number: state for number, (state, _) in said.items()}


# Its own run

def test_a_change_runs_when_the_step_succeeded(github):
    assert github.look(run(7, A)) == {1: ("live", f"it runs: {link(7)}")}


@pytest.mark.parametrize("steps", [
    pytest.param(["failure"], id="the step"), pytest.param(["skipped"], id="a step before it"),
    pytest.param([None, None], id="a job before it, so its own never began")])
def test_a_deploy_that_failed_is_told_with_its_run(github, steps):
    assert github.look(run(7, A, "failure", steps)) == {1: ("failed", f"its last deploy failed: {link(7)}")}


def test_what_fails_after_the_step_changes_nothing(github):
    assert states(github.look(run(7, A, "failure", ["success"]))) == {1: "live"}


def test_a_step_in_several_jobs_has_to_succeed_in_each(github):
    assert states(github.look(run(7, A, "failure", ["success", "failure"]))) == {1: "failed"}


@pytest.mark.parametrize("ended, told", [
    ("failure", "its last deploy failed"), ("cancelled", "its last deploy was cancelled or ran out of time")])
def test_a_job_that_never_began_may_have_the_step_too(github, ended, told):
    """GitHub gives no steps for it: staging was proved, and production was still to come."""
    said = github.look(run(7, A, ended, jobs=[*run(7, A)["jobs"], {"steps": []}]))
    assert said == {1: ("failed", f"{told}: {link(7)}")}


def test_a_job_that_a_good_run_left_out_changes_nothing(github):
    assert states(github.look(run(7, A, jobs=[*run(7, A)["jobs"], {"steps": []}]))) == {1: "live"}


def test_a_deploy_that_is_not_over_is_waited_for(github):
    said = github.look(run(7, A, status="in_progress"))
    assert said == {1: ("waiting", f"its deploy is in progress: {link(7)}")}


@pytest.mark.parametrize("ended, steps", [
    pytest.param("success", ["skipped"], id="the secret for the deploy is not there"),
    pytest.param("success", [None], id="the workflow had no such step yet"),
    pytest.param("skipped", [], id="a condition left out every job")])
def test_a_deploy_that_nobody_looked_at_is_never_called_live(github, ended, steps):
    said = github.look(run(7, A, ended, steps))
    assert said == {1: ("unknown", f"nobody looked whether it runs, the step did not run: {link(7)}")}


def test_a_run_that_is_run_again_counts_anew(github):
    assert states(github.look(run(7, A, "failure", ["failure"]))) == {1: "failed"}
    assert states(github.look(run(7, A, run_attempt=2))) == {1: "live"}


# The deploys after it

def test_a_later_deploy_brings_what_was_cancelled(github):
    said = github.look(cancelled(7, A), cancelled(8, B), run(9, C), merged=[A, B, C])
    assert said == {n: ("live", f"it runs: {link(9)}") for n in (1, 2, 3)}


def test_a_later_deploy_brings_only_what_its_commit_has(github):
    """A PR that went into another one's branch is older than what was deployed before that branch landed."""
    assert github.look(run(8, B), line=[B, A, C]) == {1: ("waiting", "no deploy has started for it yet")}


@pytest.mark.parametrize("jobs", [[], [{"steps": []}]])
def test_without_a_later_one_a_deploy_cancelled_before_it_began_waits_for_it(github, jobs):
    said = github.look(run(7, A, "cancelled", jobs=jobs))
    assert said == {1: ("waiting", f"its deploy was cancelled, so it waits for the next one: {link(7)}")}


def test_a_deploy_that_was_stopped_failed(github):
    """By hand, or by GitHub because the server never said that it runs the new version."""
    said = github.look(run(7, A, "cancelled", ["cancelled"]))
    assert said == {1: ("failed", f"its last deploy was cancelled or ran out of time: {link(7)}")}


def test_a_deploy_that_the_next_one_stopped_waits_for_that_one(github):
    said = github.look(run(7, A, "cancelled", ["cancelled"]), run(8, B, status="in_progress"), merged=[A, B])
    assert said == {n: ("waiting", f"its deploy is in progress: {link(8)}") for n in (1, 2)}


def test_after_a_failed_deploy_the_next_one_decides(github):
    failed = run(7, A, "failure", ["failure"])
    assert states(github.look(failed, run(8, B, status="queued"), merged=[A, B])) == {1: "waiting", 2: "waiting"}
    said = github.look(failed, run(8, B, "failure", ["failure"]), merged=[A, B])
    assert said == {n: ("failed", f"its last deploy failed: {link(8)}") for n in (1, 2)}


@pytest.mark.parametrize("ended", ["cancelled", "skipped"])
def test_a_run_that_did_nothing_does_not_hide_the_failed_one_before_it(github, ended):
    said = github.look(run(7, A, "failure", ["failure"]), run(8, B, ended, steps=()), merged=[A, B])
    assert said[1] == ("failed", f"its last deploy failed: {link(7)}")


def test_a_deploy_before_the_merge_says_nothing_about_it(github):
    said = github.look(run(7, A, "failure", ["failure"]), merged=[A, B])
    assert said[2] == ("waiting", "no deploy has started for it yet")


# No run of its own

def ci(sha, **its):
    """A run of another workflow that the same push started."""
    return run(6, sha, path=".github/workflows/ci.yml", **its)


def test_what_the_path_filter_leaves_out_deploys_nothing(github):
    assert github.look(ci(A)) == {1: ("none", "it deploys nothing: its push did not start deploy.yml")}
    assert github.asked() == ["graphql", "workflows/deploy.yml/runs", "runs", "workflows/deploy.yml"]


OF_OTHERS = "on:\n  push:\n  pull_request:\n    paths: ['!docs/**']\njobs:\n  clear:\n    steps:\n      - with:\n    " \
            "      paths: '/*'\n" + JOBS


@pytest.mark.parametrize("runs, github_has", [
    pytest.param([], {}, id="GitHub has not seen the push, or lost it"),
    pytest.param([ci(A, event="schedule")], {}, id="only the clock started something"),
    pytest.param([run(9, A, "startup_failure", (), path="BuildFailed")], {}, id="GitHub could start nothing"),
    pytest.param([ci(A), run(9, A, "startup_failure", (), path="BuildFailed")], {}, id="GitHub could not start all"),
    pytest.param([ci(A)], {"now": MERGED[A] + 600}, id="GitHub may not show each run yet"),
    pytest.param([ci(A)], {"state": "disabled_manually"}, id="somebody switched the workflow off"),
    pytest.param([ci(A)], {"files": {DEPLOY: OF_OTHERS}}, id="the paths are not those of a push")])
def test_when_it_may_not_be_the_path_filter_the_deploy_is_still_to_come(github, runs, github_has):
    assert github.look(*runs, **github_has) == {1: ("waiting", "no deploy has started for it yet")}


def test_a_deploy_that_is_too_far_back_in_the_list_is_no_reason_to_say_none(github):
    """GitHub gives a hundred runs at a time."""
    later = [run(100 + n, B, status="queued") for n in range(100)]
    assert states(github.look(ci(A), run(7, A, "failure", ["failure"]), *later)) == {1: "waiting"}


# Which runs deploy the commit that they name

@pytest.mark.parametrize("event", ["schedule", "workflow_dispatch"])
def test_the_clock_or_somebody_may_start_a_deploy_too(github, event):
    assert states(github.look(run(7, A, event=event))) == {1: "live"}


@pytest.mark.parametrize("event, files", [
    pytest.param("pull_request", FILES, id="a fork may call its branch as the default one is called"),
    pytest.param("workflow_run", FILES, id="it names the newest commit, whichever it deploys"),
    pytest.param("workflow_dispatch", {DEPLOY: FILTERED.replace("jobs:", "  workflow_dispatch:\n    inputs:\njobs:")},
                 id="somebody may choose another version in the inputs")])
def test_a_run_that_may_deploy_another_commit_does_not_count(github, event, files):
    failed, other = run(7, A, "failure", ["failure"]), run(8, B, event=event)
    assert states(github.look(failed, other, files=files)) == {1: "failed"}


@pytest.mark.parametrize("on", [
    "on:\n  workflow_run:\n    workflows: [CI]", "on:\n  workflow_call:", "on: push", "on:\n  push:\n    tags: ['v*']",
    "on:\n  push:\n    branches: [release]\n    paths: [main]", "on:\n  workflow_dispatch:\n    inputs:\n      push:"])
def test_a_workflow_that_no_merge_starts_is_refused(github, on):
    error = github.error(run(7, A), files={DEPLOY: f"{on}\n{JOBS}"})
    assert error.startswith(f"octocat/hello: only a deploy that a push to main starts can be read, and {DEPLOY} is")


@pytest.mark.parametrize("on", [
    "on:\n  push:", "'on':\n    push:\n        tags: ['v*']\n        branches:\n        - main",
    "on: # when\n# an image\n\n  push:   # a merge\n    branches: [main]"])
def test_the_push_may_be_written_in_every_usual_way(github, on):
    assert states(github.look(run(7, A), files={DEPLOY: f"{on}\n{JOBS}"})) == {1: "live"}


# What it asks GitHub

def test_what_runs_or_deploys_nothing_is_not_asked_about_again(github):
    runs = [run(7, A), ci(B)]
    first = github.look(*runs, merged=[A, B])
    github.asked()
    assert states(first) == {1: "live", 2: "none"}
    assert (github.look(*runs, merged=[A, B]), github.asked()) == (first, [])


def test_one_that_still_fails_costs_one_question_about_runs(github):
    failed = run(7, A, "failure", ["failure"])
    github.look(failed)
    assert github.asked() == ["graphql", "workflows/deploy.yml/runs", "runs/7/jobs?per_page=100"]
    github.look(failed)
    assert github.asked() == ["graphql", "workflows/deploy.yml/runs"]


def test_deploys_before_the_merge_are_not_opened(github):
    github.look(run(7, A, "failure", ["failure"]), run(8, B, status="in_progress"), merged=[B])
    assert github.asked() == ["graphql", "workflows/deploy.yml/runs"]


def failed_runs(sha, count):
    return [run(100 + n, sha, "failure", ["failure"], created_at=iso(MERGED[sha] + 10 + n)) for n in range(count)]


UNREAD = ("waiting", "its deploys are still being read, there are many: the next look goes on")


def test_what_does_not_fit_into_one_look_is_read_in_the_next(github):
    """The core stops a look after a minute, and what that one read would be lost."""
    runs = [run(7, A), *failed_runs(A, 31)]
    assert (github.look(*runs), len(github.asked())) == ({1: UNREAD}, 32)
    assert (states(github.look(*runs)), len(github.asked())) == ({1: "live"}, 4)


def test_whether_a_merge_deploys_nothing_may_wait_for_the_next_look_too(github):
    runs = [ci(A), *failed_runs(B, 30)]
    said = github.look(*runs, merged=[A, B])
    assert (said[1], said[2][0]) == (UNREAD, "failed")
    assert states(github.look(*runs, merged=[A, B])) == {1: "none", 2: "failed"}


def test_a_run_that_was_skipped_is_not_opened(github):
    github.look(run(7, A, "skipped", []))
    assert github.asked() == ["graphql", "workflows/deploy.yml/runs"]


def test_what_it_keeps_is_only_about_what_it_is_asked_for(github):
    runs = [run(7, A), run(8, B, "failure", ["failure"])]
    github.look(*runs, merged=[A, B])
    github.look(*runs, merged=[B])
    assert github.keep == {"step": STEP, "prs": {}, "runs": {"8.1": "failed"}}


def test_with_another_step_in_the_settings_everything_is_read_again(github):
    files, runs = {DEPLOY: FILTERED + "      - name: Build\n"}, [run(7, A, "failure", ["failure"])]
    assert states(github.look(*runs, files=files, settings={"step": "Build"})) == {1: "live"}
    assert states(github.look(*runs, files=files)) == {1: "failed"}


def test_each_repo_is_asked_for_itself(github):
    said = github.look(run(7, A), run(8, C, "failure", ["failure"], repo="octocat/notes"), merged=[A], notes=[C])
    assert states(said) == {1: "live", 3: "failed"}


WRONG = [pytest.param(None, "Could not resolve to a Repository", id="nobody finds it"),
         pytest.param({}, "octocat/notes: none of its workflows have a step", id="it has no such step"),
         pytest.param({DEPLOY: f"on:\n  workflow_call:\n{JOBS}"}, "octocat/notes: only a deploy that a push to main",
                      id="no push starts it")]


@pytest.mark.parametrize("notes_files, told", WRONG)
def test_what_is_wrong_with_one_repo_is_said_of_its_changes_only(github, notes_files, told):
    said = github.look(run(7, A), notes=[C], notes_files=notes_files)
    assert said[1][0] == "live"
    assert said[3][0] == "unknown" and told in said[3][1]


def test_a_repo_whose_changes_all_run_already_counts_as_a_good_one(github):
    github.look(run(7, A))
    assert states(github.look(run(7, A), notes=[C], notes_files={})) == {1: "live", 3: "unknown"}


def test_when_something_is_wrong_with_each_repo_it_is_an_error(github):
    error = github.error(notes=[C], settings={"step": "Prove it"})
    assert error.startswith("octocat/hello: none of its workflows have a step `Prove it`")


def test_the_default_branch_may_have_any_name(github):
    assert states(github.look(run(7, A, head_branch="trunk"), branch="trunk")) == {1: "live"}


# The step, and what can't be read

@pytest.mark.parametrize("line", [f'- name: "{STEP}"', f"- id: prove\n        name: '{STEP}'   # asks the server"])
def test_the_step_may_be_written_in_every_usual_way(github, line):
    files = {**FILES, DEPLOY: FILTERED.replace(f"- name: {STEP}", line)}
    assert states(github.look(run(7, A), files=files)) == {1: "live"}


def test_the_lines_may_end_as_windows_ends_them(github):
    files = {DEPLOY: FILTERED.replace("\n", "\r\n")}
    assert states(github.look(run(7, A), ci(B), files=files, merged=[A, B])) == {1: "live", 2: "none"}


@pytest.mark.parametrize("other", [f"name: {STEP}\non: push\n", f"on: push\njobs:\n  test:\n    name: {STEP}\n"])
def test_a_workflow_or_a_job_that_is_called_like_the_step_is_none(github, other):
    files = {**FILES, ".github/workflows/ci.yml": other}
    assert states(github.look(run(7, A), files=files)) == {1: "live"}


@pytest.mark.parametrize("files, told", [
    ({}, "none of its workflows have a step"), ({DEPLOY: f"# - name: {STEP}\n"}, "none of its workflows have a step"),
    ({**FILES, ".github/workflows/staging.yml": FILTERED}, "2 of its workflows have a step")])
def test_a_repo_without_exactly_one_such_workflow_is_a_mistake_in_the_settings(github, files, told):
    error = github.error(run(7, A), files=files)
    assert error.startswith(f"octocat/hello: {told}") and "mend `step` under [part.github-actions]" in error


@pytest.mark.parametrize("settings", [{}, {"step": ""}, {"step": 5}])
def test_the_step_has_to_stand_in_the_settings(github, settings):
    assert 'write `step = "<the name of the step that proves a deploy>"`' in github.error(settings=settings)


@pytest.mark.parametrize("fails, told", [
    ("To get started with GitHub CLI, please run:  gh auth login", "run `gh auth login`"),
    ("gh: Bad credentials (HTTP 401)", "run `gh auth login`"),
    ("gh: API rate limit exceeded for user ID 1. (HTTP 403)", "it lets you read again within the hour"),
    ("gh: Could not resolve to a Repository with the name 'octocat/hello'.", "`gh auth switch`"),
    ("gh: HTTP 502", 'GitHub said "gh: HTTP 502": it is read again in a few minutes')])
def test_when_github_gives_no_answer_the_error_says_what_to_do(github, fails, told):
    error = github.error(fails=fails)
    assert told in error and "\n" not in error


def test_what_hits_every_repo_is_an_error_even_when_only_one_was_asked_about(github):
    github.look(run(7, A))
    assert "rate limit" in github.error(run(7, A), notes=[C], fails="gh: API rate limit exceeded for user ID 1.")


def test_an_answer_in_another_form_is_an_error(github):
    assert "has a form that this version can't read" in github.error(run(7, A, jobs=None))


def test_without_gh_it_says_where_to_get_it(github):
    assert "https://cli.github.com" in github.error(path=github.path / "nothing-here")


def test_the_core_runs_it_with_the_users_step(github, load, monkeypatch):
    monkeypatch.setenv("PATH", str(github.path), prepend=os.pathsep)
    github.look(run(7, A))
    parts = load("parts")
    part = parts.Part("github-actions", PART, TOML, SETTINGS)
    merged = [{"pr": "https://github.com/octocat/hello/pull/1", "sha": A, "at": MERGED[A], "files": []}]
    got = parts.ask_live(part, merged, {}, 1798127000)
    assert (got["live"][0]["state"], got["left_out"]) == ("live", {})
