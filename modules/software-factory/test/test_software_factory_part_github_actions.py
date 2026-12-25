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
ON_PUSH = f"on:\n  push:\n    paths: ['!docs/**']\n{JOBS}"
FILES = {DEPLOY: ON_PUSH, ".github/workflows/ci.yml": "on: push\n", ".github/workflows/old": None}   # a folder
A, B, C = "a" * 40, "b" * 40, "c" * 40   # the commits that PRs 1, 2 and 3 brought to the default branch, in this order
MERGED = {A: 1798100000, B: 1798100600, C: 1798101200}
NUMBER = {A: 1, B: 2, C: 3}
NOW = 1798127000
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
    if isinstance(its, list):   # gh prints the answer too, and gives no code: GraphQL refuses with HTTP 200
        print(json.dumps({"data": {"repository": None}, "errors": [{"type": its[0], "message": its[1]}]}))
        sys.exit("gh: " + its[1])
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
if repo == "octocat/notes" and github["no_notes_runs"]: sys.exit(github["no_notes_runs"])
file, since = re.fullmatch(r"workflows/([^/]+)/runs", rest)[1], re.fullmatch(">=(.*)", given["created"])[1]
answer({"workflow_runs": sorted((run for run in runs if run["path"].endswith("/" + file) and run["created_at"] >= since
                                 and run["head_branch"] == given["branch"]), key=lambda run: run["created_at"],
                                reverse=True)})
"""
SLOW = """import runpy, time
from pathlib import Path
asked = Path({asked!r})
time.monotonic = lambda: {slow} * len(asked.read_text().splitlines()) if asked.exists() else 0
runpy.run_path("live.py", run_name="__main__")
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
    `error(…)`: the error of such a look, or None; beside its answers one line for each. `slow`: how many seconds each question takes, on a clock of the
    test. `keep`: what a look keeps, which the next one is told. `asked()`: what GitHub was asked since the last
    time."""
    (tmp_path / "gh").write_text(GH.replace("{python}", sys.executable))
    (tmp_path / "gh").chmod(0o755)
    keep, log = {}, tmp_path / "asked.jsonl"

    def says(*runs, merged=(A,), notes=(), settings=SETTINGS, path=tmp_path, now=NOW, slow=0, **more):
        prs = [*(("octocat/hello", sha) for sha in merged), *(("octocat/notes", sha) for sha in notes)]
        (tmp_path / "github.json").write_text(json.dumps({
            "runs": runs, "files": FILES, "notes_files": FILES, "branch": "main", "line": [A, B, C], "fails": "",
            "no_notes_runs": "", "dates": {sha: iso(at) for sha, at in MERGED.items()}, **more}))
        ask = {"contract": 1, "now": now, "settings": settings, "keep": keep, "answers": [], "merged": [
            {"pr": f"https://github.com/{repo}/pull/{NUMBER[sha]}", "sha": sha, "at": MERGED[sha], "files": []}
            for repo, sha in prs]}
        program = ["-c", SLOW.format(asked=str(log), slow=slow)] if slow else ["live.py"]
        ran = subprocess.run([sys.executable, *program], cwd=PART, input=json.dumps(ask), capture_output=True,
                             text=True, env={"PATH": str(path)}, check=True)
        return json.loads(ran.stdout)

    def look(*runs, **more):
        said = says(*runs, **more)
        keep.clear()
        keep.update(said["keep"])
        return {int(one["pr"].rpartition("/")[2]): (one["state"], one["say"]) for one in said["live"]}

    def asked():
        lines = log.read_text().splitlines() if log.exists() else []
        log.unlink(missing_ok=True)
        return [json.loads(line).replace("repos/octocat/hello/actions/", "") for line in lines]
    def error(*runs, **more):
        said = says(*runs, **more)
        return "\n".join(said["error"]) if "live" in said and "error" in said else said.get("error")
    return SimpleNamespace(look=look, error=error, keep=keep, asked=asked, path=tmp_path)


def states(said):
    return {number: state for number, (state, _) in said.items()}


# Its own run

def test_a_change_runs_when_the_step_succeeded(github):
    assert github.look(run(7, A)) == {1: ("live", f"it runs: {link(7)}")}


def test_a_deploy_that_failed_is_told_with_its_run(github):
    assert github.look(run(7, A, "failure", ["failure"])) == {1: ("failed", f"its last deploy failed: {link(7)}")}


@pytest.mark.parametrize("ended, told", [
    ("failure", "its last deploy failed"), ("cancelled", "its last deploy was cancelled or ran out of time")])
def test_a_success_of_the_step_is_no_proof_when_its_run_did_not_succeed(github, ended, told):
    """Staging was proved, and production, whose job has the step too, never came to it."""
    assert github.look(run(7, A, ended, ["success", None])) == {1: ("failed", f"{told}: {link(7)}")}


def test_a_job_that_its_own_condition_left_out_is_not_noticed(github):
    assert states(github.look(run(7, A, jobs=[*run(7, A)["jobs"], {"steps": []}]))) == {1: "live"}


def test_a_deploy_that_is_not_over_is_waited_for(github):
    said = github.look(run(7, A, status="in_progress"))
    assert said == {1: ("waiting", f"its deploy is in progress: {link(7)}")}


@pytest.mark.parametrize("ended, steps", [
    pytest.param("success", ["skipped"], id="the secret for the deploy is not there"),
    pytest.param("success", [None], id="the workflow had no such step yet"),
    pytest.param("success", ["success", "failure"], id="one of its jobs may fail"),
    pytest.param("skipped", [], id="a condition left out every job")])
def test_a_deploy_without_a_success_of_the_step_says_just_that(github, ended, steps):
    said = github.look(run(7, A, ended, steps))
    assert said == {1: ("unknown", "its deploy ended without a success of the step, so nobody knows whether it runs: "
                                   f"{link(7)}")}


def test_a_run_that_is_run_again_counts_anew(github):
    assert states(github.look(run(7, A, "failure", ["failure"]))) == {1: "failed"}
    assert states(github.look(run(7, A, run_attempt=2))) == {1: "live"}


# The deploys after it

def test_a_later_deploy_brings_what_was_cancelled(github):
    said = github.look(cancelled(7, A), cancelled(8, B), run(9, C), merged=[A, B, C])
    assert said == {n: ("live", f"it runs: {link(9)}") for n in (1, 2, 3)}


def test_the_newest_deploy_that_succeeded_is_the_last_one_looked_at(github):
    assert states(github.look(run(7, A), run(8, B), merged=[A, B])) == {1: "live", 2: "live"}
    assert "runs/7/jobs?per_page=100" not in github.asked()


def test_a_later_deploy_brings_only_what_its_commit_has(github):
    """A PR that went into another one's branch is older than what was deployed before that branch landed."""
    assert states(github.look(run(8, B), line=[B, A, C])) == {1: "waiting"}


def test_a_merge_that_started_no_deploy_waits_for_the_next_one(github):
    assert github.look() == {
        1: ("waiting", "no deploy has started for it yet; if its files start none, the next one brings it")}
    assert states(github.look(run(8, B), merged=[A, B])) == {1: "live", 2: "live"}


@pytest.mark.parametrize("jobs", [[], [{"steps": []}]])
def test_without_a_later_one_a_deploy_cancelled_before_it_began_waits_for_it(github, jobs):
    said = github.look(run(7, A, "cancelled", jobs=jobs))
    assert said == {1: ("waiting", f"its deploy was cancelled, so it waits for the next one: {link(7)}")}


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
    assert states(github.look(run(7, A, "failure", ["failure"]), merged=[A, B])) == {1: "failed", 2: "waiting"}


# Which runs deploy the commit that they name

@pytest.mark.parametrize("event", ["schedule", "workflow_dispatch"])
def test_the_clock_or_somebody_may_start_a_deploy_too(github, event):
    assert states(github.look(run(7, A, event=event))) == {1: "live"}


def by_hand(takes):
    return {DEPLOY: ON_PUSH.replace("jobs:", f"  workflow_dispatch:{takes}\njobs:")}


@pytest.mark.parametrize("event, files", [
    pytest.param("pull_request", FILES, id="a fork may call its branch as the default one is called"),
    pytest.param("workflow_run", FILES, id="it names the newest commit, whichever it deploys"),
    pytest.param("workflow_dispatch", by_hand("\n    inputs:"), id="the inputs may choose another version"),
    pytest.param("workflow_dispatch", by_hand(" {'inputs': {tag: {}}}"), id="so may those on one line")])
def test_a_run_that_may_deploy_another_commit_does_not_count(github, event, files):
    failed, other = run(7, A, "failure", ["failure"]), run(8, B, event=event)
    assert states(github.look(failed, other, files=files)) == {1: "failed"}


@pytest.mark.parametrize("on", [
    "on:\n  workflow_call:", "on:\n  workflow_dispatch:\n    inputs:\n      push:", "on: push", "on: {push: }",
    "on:\n  push: {branches: [release]}", "on:\n  push:\n    {branches: [release]}", "on:\n  push:\n    tags: ['v*']",
    "on:\n  push:\n    branches: [release]\n    paths: [main]", "on:\n  push:\n    'branches': [release]",
    "on:\n  push:\n    branches: [main-old, 'main-*', a/main]", "on:\n  push:\n    branches: ['**', '!main']",
    "on:\n  push:\n    branches:\n      - release   # not main"])
def test_a_workflow_that_a_merge_may_not_start_is_refused(github, on):
    error = github.error(files={DEPLOY: f"{on}\n{JOBS}"})
    assert error.startswith(f"octocat/hello: nobody can be sure that a push to main starts {DEPLOY}: it takes a line")


@pytest.mark.parametrize("on", [
    "on:\n  push:", "'on':\n    push:\n        tags: ['v*']\n        'branches':\n        - release\n        - main",
    "on:\n  push:\n    'paths-ignore':\n    - docs/**", "on:\n  push:\n    branches: [release, \"main\"]",
    "on: # when\n# an image\n\n  push:   # a merge\n    branches: [main]   # it alone"])
def test_the_push_may_be_written_in_the_usual_ways(github, on):
    assert states(github.look(run(7, A), files={DEPLOY: f"{on}\n{JOBS}"})) == {1: "live"}


# What it asks GitHub, and for how long

def test_what_runs_is_not_asked_about_again(github):
    first = github.look(run(7, A))
    github.asked()
    assert (github.look(run(7, A)), github.asked()) == (first, [])


def test_how_a_run_ended_is_asked_once(github):
    unproven = run(7, A, steps=["skipped"])
    github.look(unproven)
    assert github.asked() == ["graphql", "workflows/deploy.yml/runs", "runs/7/jobs?per_page=100"]
    github.look(unproven)
    assert github.asked() == ["graphql", "workflows/deploy.yml/runs"]


@pytest.mark.parametrize("ended", ["failure", "skipped"])
def test_a_run_that_can_prove_nothing_is_not_opened(github, ended):
    github.look(run(7, A, ended))
    assert github.asked() == ["graphql", "workflows/deploy.yml/runs"]


def test_deploys_before_the_merge_are_not_opened(github):
    github.look(run(7, A, steps=["skipped"]), run(8, B, status="in_progress"), merged=[B])
    assert github.asked() == ["graphql", "workflows/deploy.yml/runs"]


def test_what_it_keeps_is_only_about_what_it_is_asked_for(github):
    runs = [run(7, A), run(8, B, "failure", ["failure"])]
    github.look(*runs, merged=[A, B], notes=[C])
    github.look(*runs, merged=[B])
    assert github.keep == {"step": STEP, "prs": {}, "repos": {
        "octocat/hello": {"at": NOW, "runs": {"8.1": "failed"}, "wrong": "", "said": {
            "https://github.com/octocat/hello/pull/2": ["failed", f"its last deploy failed: {link(8)}"]}}}}


def test_with_another_step_in_the_settings_everything_is_read_again(github):
    files, runs = {DEPLOY: ON_PUSH + "      - name: Build\n"}, [run(7, A, steps=["failure"])]
    assert states(github.look(*runs, files=files, settings={"step": "Build"})) == {1: "live"}
    assert states(github.look(*runs, files=files)) == {1: "unknown"}


UNREAD = ("waiting", "its deploys are still being read, there are many: the next look goes on")


def test_what_does_not_fit_into_one_look_is_read_in_the_next(github):
    """The core stops a look after a minute, and what that one read would be lost."""
    later = [run(100 + n, A, steps=["skipped"], created_at=iso(MERGED[A] + 10 + n)) for n in range(30)]
    assert (github.look(run(7, A), *later, slow=2), len(github.asked())) == ({1: UNREAD}, 21)
    assert states(github.look(run(7, A), *later, slow=2)) == {1: "live"}


def test_a_look_that_ends_early_forgets_nothing_that_was_read(github):
    unproven = run(7, A, steps=["skipped"])
    github.look(unproven)
    github.look(unproven, run(8, B, steps=["skipped"]), slow=21)
    assert github.keep["repos"]["octocat/hello"]["runs"] == {"7.1": "unproven"}


def test_what_a_look_does_not_come_to_stays_as_it_was(github):
    """Else a failed deploy would be told again after each look that ends early."""
    failed = run(7, A, "failure", ["failure"])
    first = github.look(failed)
    assert states(first) == {1: "failed"} and github.look(failed, run(8, B), slow=21) == first


def test_the_repo_that_was_read_longest_ago_goes_first(github):
    """Here only one fits into a look."""
    runs = [run(7, A, status="queued"), run(8, C, status="queued", repo="octocat/notes")]
    looks = [github.look(*runs, notes=[C], slow=21, now=NOW + n) for n in range(3)]
    mine, other = ("waiting", f"its deploy is queued: {link(7)}"), ("waiting", f"its deploy is queued: {link(8)}")
    assert looks == [{1: mine, 3: UNREAD}, {1: mine, 3: other}, {1: mine, 3: other}]
    assert [one["at"] for one in github.keep["repos"].values()] == [NOW + 2, NOW + 1]


def test_each_repo_is_asked_for_itself(github):
    said = github.look(run(7, A), run(8, C, "failure", ["failure"], repo="octocat/notes"), merged=[A], notes=[C])
    assert states(said) == {1: "live", 3: "failed"}


def test_the_default_branch_may_have_any_name(github):
    assert states(github.look(run(7, A, head_branch="trunk"), branch="trunk")) == {1: "live"}


# One repo that can't be read

RESTRICTED = ("Although you appear to have the correct authorization credentials, the `octocat` organization has enabled "
              "OAuth App access restrictions, meaning that data access to third-parties is limited. For more "
              "information on these restrictions, including how to enable this app, visit https://docs.github.com")
WRONG = [
    pytest.param({"notes_files": {}}, "none of its workflows have a step", id="it has no such step"),
    pytest.param({"notes_files": {DEPLOY: f"on:\n  workflow_call:\n{JOBS}"}}, "nobody can be sure",
                 id="no push starts it"),
    pytest.param({"notes_files": ["NOT_FOUND", "Could not resolve to a Repository with the name 'octocat/notes'."]},
                 "`gh auth login`", id="nobody finds it"),
    pytest.param({"notes_files": ["FORBIDDEN", "Resource protected by organization SAML enforcement."]},
                 "`gh auth login`", id="its organization wants a sign-in of its own"),
    pytest.param({"notes_files": ["FORBIDDEN", "Resource not accessible by personal access token"]},
                 "`gh auth login`", id="the token may not read its files"),
    pytest.param({"no_notes_runs": "gh: Not Found (HTTP 404)"}, "`gh auth login`", id="its runs can't be seen"),
    pytest.param({"no_notes_runs": "gh: Resource not accessible by personal access token (HTTP 403)"},
                 "`gh auth login`", id="the token may not read its runs"),
    pytest.param({"no_notes_runs": f"gh: {RESTRICTED} (HTTP 403)"}, "`gh auth login`",
                 id="its organization has not let this app in")]


@pytest.mark.parametrize("notes, told", WRONG)
def test_what_is_wrong_with_one_repo_is_told_with_its_name(github, notes, told):
    error = github.error(run(7, A), notes=[C], **notes)
    assert error.startswith("octocat/notes: ") and told in error and "octocat/hello" not in error


@pytest.mark.parametrize("notes, told", WRONG)
def test_the_others_get_their_answers_and_its_own_changes_none(github, notes, told):
    assert states(github.look(run(7, A), notes=[C], **notes)) == {1: "live"}


def test_what_is_wrong_is_told_too_when_a_look_does_not_come_to_that_repo(github):
    """An error that is gone for one look would count as a new one after it."""
    queued = run(7, A, status="queued")
    github.look(queued, notes=[C], notes_files={})
    assert github.error(queued, notes=[C], notes_files={}, slow=21).startswith("octocat/notes: none of its workflows")


def test_what_was_mended_is_no_error_any_more(github):
    github.look(run(7, A), notes=[C], notes_files={})
    assert github.error(run(7, A), run(8, C, repo="octocat/notes"), notes=[C]) is None


def test_a_wrong_step_is_told_for_each_repo(github):
    first, second = github.error(notes=[C], settings={"step": "Prove it"}).splitlines()
    assert first.startswith("octocat/hello: none of its workflows have a step `Prove it`")
    assert second.startswith("octocat/notes: none of its workflows have a step `Prove it`")


# The step, and what can't be read

@pytest.mark.parametrize("line", [f'- name: "{STEP}"', f"- id: prove\n        name: '{STEP}'   # asks the server"])
def test_the_step_may_be_written_in_every_usual_way(github, line):
    files = {**FILES, DEPLOY: ON_PUSH.replace(f"- name: {STEP}", line)}
    assert states(github.look(run(7, A), files=files)) == {1: "live"}


def test_the_lines_may_end_as_windows_ends_them(github):
    assert states(github.look(run(7, A), files={DEPLOY: ON_PUSH.replace("\n", "\r\n")})) == {1: "live"}


@pytest.mark.parametrize("other", [f"name: {STEP}\non: push\n", f"on: push\njobs:\n  test:\n    name: {STEP}\n"])
def test_a_workflow_or_a_job_that_is_called_like_the_step_is_none(github, other):
    files = {**FILES, ".github/workflows/ci.yml": other}
    assert states(github.look(run(7, A), files=files)) == {1: "live"}


@pytest.mark.parametrize("files, told", [
    ({}, "none of its workflows have a step"), ({DEPLOY: f"# - name: {STEP}\n"}, "none of its workflows have a step"),
    ({**FILES, ".github/workflows/staging.yml": ON_PUSH}, "2 of its workflows have a step")])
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
    ("gh: HTTP 502", 'GitHub said "gh: HTTP 502": it is read again in a few minutes')])
def test_when_github_gives_no_answer_at_all_the_error_says_what_to_do(github, fails, told):
    error = github.error(fails=fails)
    assert error.startswith("GitHub said") and told in error and "\n" not in error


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
    got = parts.ask_live(part, merged, {}, NOW)
    assert (got["live"][0]["state"], got["left_out"]) == ("live", {})
