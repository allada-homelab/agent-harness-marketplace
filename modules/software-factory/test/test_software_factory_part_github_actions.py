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
FILTERED = f"on:\n  push:\n    paths: ['!docs/**']\njobs:\n  deploy:\n    steps:\n      - name: {STEP}\n"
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
    files = [{"path": path, "object": {"text": text} if text else {}} for path, text in github["files"].items()]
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
if file := re.fullmatch(r"workflows/([^/]+)/runs", rest):
    runs = [run for run in runs if run["path"].endswith("/" + file[1])]
since = re.fullmatch(">=(.*)", given.get("created", ">="))[1]
runs = [run for run in runs if given["branch"] == run["head_branch"] and run["created_at"] >= since
        and all(given.get(name, run[name]) == run[name] for name in ("event", "head_sha"))]
answer({"workflow_runs": sorted(runs, key=lambda run: run["created_at"], reverse=True)})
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

    def says(*runs, merged=(A,), notes=(), settings=SETTINGS, path=tmp_path, **more):
        prs = [*(("octocat/hello", sha) for sha in merged), *(("octocat/notes", sha) for sha in notes)]
        (tmp_path / "github.json").write_text(json.dumps({
            "runs": runs, "files": FILES, "branch": "main", "line": [A, B, C], "fails": "",
            "dates": {sha: iso(at) for sha, at in MERGED.items()}, **more}))
        ask = {"contract": 1, "now": 1798127000, "settings": settings, "keep": keep, "answers": [], "merged": [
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


def test_without_a_later_one_a_cancelled_deploy_waits_for_it(github):
    said = github.look(cancelled(7, A))
    assert said == {1: ("waiting", f"its deploy was cancelled, so it waits for the next one: {link(7)}")}


def test_after_a_failed_deploy_the_next_one_decides(github):
    failed = run(7, A, "failure", ["failure"])
    assert states(github.look(failed, run(8, B, status="queued"), merged=[A, B])) == {1: "waiting", 2: "waiting"}
    said = github.look(failed, run(8, B, "failure", ["failure"]), merged=[A, B])
    assert said == {n: ("failed", f"its last deploy failed: {link(8)}") for n in (1, 2)}


def test_a_cancelled_deploy_does_not_hide_the_failed_one_before_it(github):
    said = github.look(run(7, A, "failure", ["failure"]), cancelled(8, B), merged=[A, B])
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


@pytest.mark.parametrize("runs, files", [
    pytest.param([], FILES, id="GitHub has not seen the push, or lost it"),
    pytest.param([ci(A, event="schedule")], FILES, id="only the clock started something"),
    pytest.param([run(6, A, "startup_failure", (), path="BuildFailed")], FILES, id="GitHub could start nothing"),
    pytest.param([ci(A)], {**FILES, DEPLOY: f"on: workflow_run\njobs:\n  deploy:\n    steps:\n      - name: {STEP}\n"},
                 id="something else starts the deploy later")])
def test_without_a_path_filter_that_explains_it_the_deploy_is_still_to_come(github, runs, files):
    assert github.look(*runs, files=files) == {1: ("waiting", "no deploy has started for it yet")}


def test_a_run_of_a_pull_request_is_no_deploy(github):
    """A fork may call its branch as the default one is called."""
    failed, of_fork = run(7, A, "failure", ["failure"]), run(8, B, steps=["skipped"], event="pull_request")
    assert states(github.look(failed, of_fork)) == {1: "failed"}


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


def test_what_it_keeps_is_only_about_what_it_is_asked_for(github):
    runs = [run(7, A), run(8, B, "failure", ["failure"])]
    github.look(*runs, merged=[A, B])
    github.look(*runs, merged=[B])
    assert github.keep == {"prs": {}, "runs": {"8.1": "failed"}}


def test_each_repo_is_asked_for_itself(github):
    said = github.look(run(7, A), run(8, C, "failure", ["failure"], repo="octocat/notes"), merged=[A], notes=[C])
    assert states(said) == {1: "live", 3: "failed"}


def test_the_default_branch_may_have_any_name(github):
    assert states(github.look(run(7, A, head_branch="trunk"), branch="trunk")) == {1: "live"}


# The step, and what can't be read

@pytest.mark.parametrize("line", [f'- name: "{STEP}"', f"- id: prove\n        name: '{STEP}'   # asks the server"])
def test_the_step_may_be_written_in_every_usual_way(github, line):
    files = {**FILES, DEPLOY: FILTERED.replace(f"- name: {STEP}", line)}
    assert states(github.look(run(7, A), files=files)) == {1: "live"}


@pytest.mark.parametrize("files, told", [
    ({}, "none of its workflows have a step"), ({DEPLOY: f"# - name: {STEP}\n"}, "none of its workflows have a step"),
    ({**FILES, ".github/workflows/staging.yml": FILTERED}, "2 of its workflows have a step")])
def test_a_repo_without_exactly_one_such_workflow_is_a_mistake_in_the_settings(github, files, told):
    error = github.error(run(7, A), files=files)
    assert error.startswith(f"octocat/hello: {told}") and "mend `step` under [part.github-actions]" in error


def test_the_step_has_to_stand_in_the_settings(github):
    assert 'write `step = "<the name of the step that proves a deploy>"`' in github.error(settings={})


@pytest.mark.parametrize("fails, told", [
    ("To get started with GitHub CLI, please run:  gh auth login", "run `gh auth login`"),
    ("gh: Bad credentials (HTTP 401)", "run `gh auth login`"),
    ("gh: API rate limit exceeded for user ID 1. (HTTP 403)", "it lets you read again within the hour"),
    ("gh: Could not resolve to a Repository with the name 'octocat/hello'.", "`gh auth switch`"),
    ("gh: HTTP 502", 'GitHub said "gh: HTTP 502": it is read again in a few minutes')])
def test_when_github_gives_no_answer_the_error_says_what_to_do(github, fails, told):
    error = github.error(fails=fails)
    assert told in error and "\n" not in error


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
