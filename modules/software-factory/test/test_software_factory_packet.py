"""scripts/packet.py in a throwaway git repo, with a fake `gh` and a run folder of the dual review. The draft of the
fixture is finished; each test takes one thing away."""
import json
import shutil
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

URL = "https://github.com/octocat/hello/pull/7"
RUN = "hello-pr7-20261224-100000"
SETTINGS = """version = 1
[repo."octocat/hello"]
must_run = ["test"]
start_ci = "label:run-ci"
owed_by = "owners"
review = "each"
bots = {reviewer = {by = "scribe", starts = "<!-- reviewer", call = "@reviewer"}, second = {by = "hubot"}}
"""
SPEC = """Ticket: EX-7
# Spec

## Acceptance criteria

- a draft without its label | is refused
2. an empty line is dropped

## Proof

tests only
"""


def job(name, state="SUCCESS", run=8, workflow="ci"):
    return {"__typename": "CheckRun", "name": name, "startedAt": f"2026-12-24T10:{run:02}:00Z",
            "status": state if state == "IN_PROGRESS" else "COMPLETED", "conclusion": state,
            "detailsUrl": f"https://github.com/octocat/hello/actions/runs/{run}/job/1",
            "checkSuite": {"workflowRun": {"event": f"event {run}", "workflow": {"name": workflow}}}}


def person(login, kind="User"):
    return {"__typename": kind, "login": login}


def comment(login, body, day=24, **over):
    at = f"2026-12-{day}T00:00:00Z"
    return {"author": person(login), "body": body, "createdAt": at, "updatedAt": at, "url": URL, **over}


def review(login, state, body, day=24, kind="User"):
    return {"author": person(login, kind), "body": body, "state": state, "submittedAt": f"2026-12-{day}T00:00:00Z",
            "url": URL}


def thread(body, n, author="mona", **over):
    last = {"author": person(author), "body": body, "url": f"{URL}#t{n}"}
    return {"isResolved": False, "isOutdated": False, "comments": {"nodes": [last]}, **over}


def finding(name, line=3):
    return {"id": name, "severity": "blocking", "file": "a.py", "line": line, "title": f"title of {name}"}


@pytest.fixture
def draft(load, world, node, monkeypatch, capsys):
    """A draft of hello#7 whose review found A-1, fixed by the commit after it, and B-1, declined. `run()`: the exit
    code and what `software-factory packet` prints in its folder; then `left()`: what `evidence` still lists there."""
    repo, folder = world.tmp / "repo", world.tmp / "runs" / RUN
    world.settings(user=SETTINGS)
    monkeypatch.setattr(load("tools"), "no_reviewer", lambda: "")
    repo.mkdir()
    monkeypatch.chdir(repo)
    for who in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{who}_NAME", "mona")
        monkeypatch.setenv(f"GIT_{who}_EMAIL", "mona@example.com")

    def git(*args):
        return subprocess.run(["git", "-c", "commit.gpgsign=false", *args], check=True, capture_output=True,
                              text=True).stdout.strip()

    def commit(say, *files, lines=3):
        for name in files:
            (repo / name).parent.mkdir(parents=True, exist_ok=True)
            (repo / name).write_text("".join(f"line {n}\n" for n in range(lines)))
            git("add", name)
        git("commit", "-q", "--allow-empty", "-m", say)
        return git("rev-parse", "HEAD")

    def diff():
        """As GitHub and the dual review print it, whatever the user's git is set to."""
        return git("diff", "--no-ext-diff", "--no-color", "-U3", "--src-prefix=a/", "--dst-prefix=b/",
                   "origin/main...HEAD") + "\n"

    git("init", "-q", "-b", "feat/7")
    git("remote", "add", "origin", "git@github.com:octocat/hello.git")
    base = commit("base")
    git("update-ref", "refs/remotes/origin/main", base)
    read = commit("reviewed", "big.py", lines=60)
    fix = commit("fix")

    (folder / "round1").mkdir(parents=True)
    (folder / "pr.json").write_text(json.dumps({"url": URL, "headRefOid": read}))
    (folder / "diff.patch").write_text(diff())
    (folder / "reviewers.json").write_text('{"sides": [{"name": "opus"}, {"name": "codex"}]}')
    (folder / "round1/opus.json").write_text(json.dumps({"findings": [finding("A-1")]}))
    (folder / "round1/codex.json").write_text(json.dumps({"findings": [finding("B-1")]}))
    (folder / "final.md").touch()
    kept = repo / ".local-dev/ship"
    kept.mkdir(parents=True)
    (kept / "spec.md").write_text(SPEC)
    (kept / "dispositions.md").write_text(f"run: {RUN}\nA-1 | fixed {fix}\nB-1 | declined | the caller checks it\n")

    # What people wrote has its answer; what a bot or the author wrote, and an approval, needs none.
    pr = node(isDraft=True, body="## Why\r\n\r\nFixes EX-7\r\n",
              reviews={"nodes": [review("omar", "COMMENTED", "cap it per domain"), review("ben", "APPROVED", "lgtm"),
                                 review("helper", "COMMENTED", "a summary", kind="Bot")]},
              comments={"nodes": [
                  comment("octocat", "@reviewer", day=23),
                  *(comment("", body, url=f"{URL}#c{n}", author=person(login, "Bot")) for n, (login, body) in enumerate((
                      ("scribe", "<!-- reviewer --> one bug"), ("hubot", "fine"), ("scribe", "<!-- reviewer --> fine"),
                      ("scribe", "hm")), 2)),
                  comment("sam", "can this be per domain?"), comment("octocat", "Fixed in abc123 @omar @sam", day=25)]})
    pr["reviewThreads"]["nodes"] = [thread("please fix", 1, isResolved=True),
                                    thread("Not acting: the caller checks it", 2), thread("Fixed in abc123", 3)]
    checks = [job("test"), job("deploy", "SKIPPED"),
              {"__typename": "StatusContext", "context": "owners", "state": "PENDING", "description": ""}]
    it = SimpleNamespace(
        pr=pr, checks=checks, comments=pr["comments"]["nodes"], git=git, commit=commit, diff=diff, base=base, read=read,
        fix=fix, folder=folder, world=world, spec=kept / "spec.md", answers=kept / "dispositions.md", head=None, newest=[])

    def run():
        files = [line.split("\t") for line in git("diff", "--numstat", "origin/main...HEAD").splitlines()]
        pr["files"] = {"totalCount": len(files), "nodes": [
            {"path": path, "additions": int(more.strip("-") or 0), "deletions": int(less.strip("-") or 0)} for more, less, path in files]}
        pr["headRefOid"] = it.head or git("rev-parse", "HEAD")
        pr["commits"]["nodes"][0]["commit"]["statusCheckRollup"]["contexts"]["nodes"] = checks
        world.answers({"url": URL}, "pr view")
        world.answers({"data": {"p0": pr}}, "resource(url:")
        world.answers(diff(), "pr diff")
        world.answers({"workflow_runs": [{"id": n, "name": "ci", "status": state,
                                            "conclusion": "success" if state == "completed" else None} for n, state in it.newest]},
                      "actions/runs?head_sha=")
        world.answers([{"data": {"search": {"pageInfo": {"hasNextPage": False}, "nodes": [pr]}}}], "search(")
        capsys.readouterr()
        return load("packet").main([]), capsys.readouterr().out

    it.run = run
    it.left = lambda: "\n".join(load("evidence").came_back(URL)).partition("Still running")[2]
    return it


def only(draft, *files):
    """The PR changes nothing but these files, and has no review."""
    shutil.rmtree(draft.folder)
    draft.git("update-ref", "refs/remotes/origin/main", draft.fix)
    draft.commit("small", *files)


def rebase(draft, lines=60, also=("status",)):
    """The base has moved, and the reviewed commit stands on it under a new name: `lines` long, and with what the git
    command `also` does. After it come the code that fixes A-1, and a text."""
    draft.git("reset", "-q", "--hard", draft.base)
    draft.git("update-ref", "refs/remotes/origin/main", draft.commit("base moved", "other.py"))
    draft.commit("reviewed", "big.py", lines=lines)
    draft.git(*also)
    draft.git("commit", "-q", "--amend", "--no-edit")
    fixed = draft.commit("fix it", "fix.py")
    draft.commit("describe it", "big.md")
    draft.answers.write_text(draft.answers.read_text().replace(draft.fix, fixed))


def guard(draft, line):
    """The change under review: a check goes into big.py, before this line."""
    draft.git("reset", "-q", "--hard", "origin/main")
    lines = Path("big.py").read_text().splitlines(keepends=True)
    Path("big.py").write_text("".join([*lines[:line], "check(user)\n", *lines[line:]]))
    draft.git("commit", "-q", "-a", "-m", "reviewed")


def binary(draft, holds):
    """The change under review: m.wasm, which holds these bytes."""
    draft.git("reset", "-q", "--hard", "origin/main")
    Path("m.wasm").write_bytes(holds)
    draft.git("add", "m.wasm")
    draft.git("commit", "-q", "-m", "reviewed")


def merge_the_base(draft):
    """The base has moved, and the branch took it in."""
    head = draft.git("rev-parse", "HEAD")
    draft.git("checkout", "-q", "--detach", draft.base)
    draft.git("update-ref", "refs/remotes/origin/main", draft.commit("not ours", "other.py"))
    draft.git("checkout", "-q", "--detach", head)
    draft.git("merge", "-q", "--no-edit", "origin/main")
    return draft.git("rev-parse", "HEAD")


def refused(draft, gate):
    """What `packet` says when nothing but this gate fails."""
    code, out = draft.run()
    assert code == 1 and out.count("FAIL ") == 1 and out.startswith(f"FAIL {gate}: ") and out.count("\n") == 1, out
    return out


def test_a_finished_draft(draft):
    code, out = draft.run()
    assert code == 0
    assert out == f"""# Packet: {URL}

Ticket: EX-7

Head: `{draft.fix}`

| Gate | Proof |
|---|---|
| spec | 2 acceptance criteria in .local-dev/ship/spec.md |
| ticket | EX-7: first line of .local-dev/ship/spec.md, and on a line of the pull request's text |
| draft-pr | an open draft |
| pushed | {draft.fix[:12]} is the newest commit of the pull request |
| ci | 1 passed, 1 skipped; left to people: owners (pending) |
| review | {draft.folder} (read {draft.read[:12]} by opus and codex): 1 fixed, 1 declined |
| threads | 2 of 3 threads are open, and each has its answer; so has what people wrote outside them |
| bots | called: reviewer |

## Declined findings

- B-1 (blocking) a.py:3 title of B-1: the caller checks it

## Fixed findings

- A-1 (blocking) a.py:3 title of A-1 → {draft.fix}

## Commits after the review that no fix line names

None.

## Review bots

- reviewer: {URL}#c4
- second: {URL}#c3

## Acceptance criteria

| Criterion | Proof |
|---|---|
| a draft without its label \\| is refused | |
| an empty line is dropped | |
"""


def test_everything_that_is_missing_is_said_at_once(draft):
    draft.spec.unlink()
    draft.checks[:] = [job("test", "FAILURE")]
    draft.comments[0]["body"] = "thanks"
    code, out = draft.run()
    assert code == 1
    assert out == f"""\
FAIL spec: there is no {draft.spec}. Fix: save there what was agreed, as the step `build` says
FAIL ci: failed: test. Fix: mend what failed, and run this again when every check has ended
FAIL bots: nobody has called reviewer. Fix: `gh pr comment {URL} --body '@reviewer'`
"""


# spec and ticket

def test_a_spec_without_criteria(draft):
    draft.spec.write_text("Ticket: EX-7\n\n## Acceptance criteria\n\n## Proof\n\ntests only\n")
    assert "has no line under a heading `Acceptance criteria`" in refused(draft, "spec")


def test_a_spec_that_does_not_say_what_it_is_for(draft):
    draft.spec.write_text(SPEC.partition("\n")[2])
    assert "does not start with `Ticket: <key>`" in refused(draft, "ticket")


@pytest.mark.parametrize("line", ["- Fixes EX-7", "* Part of EX-7", "closes ex-7"])
def test_the_text_names_the_ticket(draft, line):
    draft.pr["body"] = f"Why\n{line}\n"
    assert draft.run()[0] == 0


def test_only_a_line_of_the_text_ties_the_ticket(draft):
    draft.pr.update(body="See EX-7\nFixes EX-8", title="Say hello (EX-7)", headRefName="feat/ex-7-hello")
    assert "has no line `Fixes EX-7` or `Part of EX-7`" in refused(draft, "ticket")


def test_the_line_that_the_tickets_part_wants(draft, load):
    draft.spec.write_text(SPEC.replace("EX-7", "octocat/hello#12"))
    tickets = {"octocat/hello#12": {"part": "linear", "closes": "Settles {key}"}}
    load("store").save(load("store").ITEMS(), {**load("items").BEFORE, "tickets": tickets})
    draft.world.settings(account='version = 1\n[on]\nparts = ["linear"]\n')
    draft.pr["body"] = "Settles octocat/hello#12"
    assert draft.run()[0] == 0


def test_work_that_has_no_ticket(draft):
    draft.spec.write_text(SPEC.replace("Ticket: EX-7", "Ask: make hello louder"))
    draft.pr["body"] = "Why"
    code, out = draft.run()
    assert code == 0
    assert "\nAsk: make hello louder\n" in out
    assert "| ticket | none: the user asked for it, see the first line of .local-dev/ship/spec.md |" in out


# the draft and its newest commit

@pytest.mark.parametrize("over, said", [
    ({"state": "MERGED"}, "is merged: only an open one needs this"),
    ({"mergeable": "CONFLICTING"}, "it conflicts with main. Fix: bring the newest main in"),
])
def test_what_is_no_open_draft(draft, over, said):
    draft.pr.update(over)
    assert said in refused(draft, "draft-pr")


def test_one_that_its_landing_took_out_of_draft_can_be_finished_again(draft, load):
    draft.pr.update(isDraft=False, reviewThreads={"pageInfo": {"hasNextPage": False}, "nodes": []})
    code, out = draft.run()
    assert code == 0 and "| draft-pr | open, and out of draft |" in out
    assert load("store").load(load("store").PACKETS()) == {URL: draft.fix}


def test_a_commit_that_is_not_pushed(draft):
    draft.head = draft.read
    assert f"this folder is at {draft.fix[:12]}, the pull request at {draft.read[:12]}" in refused(draft, "pushed")


def test_a_push_whose_checks_github_does_not_list_yet(draft):
    draft.world.settings(user=SETTINGS.replace('must_run = ["test"]\n', ""))
    draft.checks.clear()
    draft.pr["history"]["nodes"][0]["commit"]["committedDate"] = datetime.now(UTC).isoformat()
    assert "it is not finished: pushed just now, its checks have not started" in refused(draft, "draft-pr")


# ci

def test_checks_that_keep_it_from_green(draft):
    draft.checks[:] = [job("lint", "FAILURE"), job("types", "IN_PROGRESS")]
    assert "failed: lint; still running: types; has not run: test (a draft needs the label `run-ci`). Fix" in refused(
        draft, "ci")


def test_the_label_is_there_already(draft):
    draft.checks[:] = []
    draft.pr["labels"]["nodes"] = [{"name": "run-ci"}]
    assert "has not run: test. Fix" in refused(draft, "ci")


def test_a_cancelled_check_that_a_finished_run_replaced(draft):
    draft.checks += [job("lint", "CANCELLED", run=2), job("lint", run=9)]
    draft.newest += [(2, "completed"), (9, "completed")]
    assert draft.run()[0] == 0


@pytest.mark.parametrize("newest, said", [([(2, "completed")], "failed: lint (cancelled)"),
                                          ([(2, "completed"), (9, "in_progress")], "still running: lint")])
def test_a_cancelled_check_that_nothing_replaced(draft, newest, said):
    draft.checks.append(job("lint", "CANCELLED", run=2))
    draft.newest += newest
    assert said in refused(draft, "ci")


# the review

NONE_NEEDED = '| review | none needed for this change: `review` is "'


@pytest.mark.parametrize("files", [
    ["README.md", "a_test.py", "test_a.py", "conftest.py", "b.test.tsx", "c.stories.tsx", "x/__snapshots__/s.snap",
     "x/fixtures/f.json"],
    ["tests/helpers.py"], ["web/__tests__/a.ts"], ["b.spec.ts"], ["c.test.js"]])
def test_docs_and_tests_need_no_review(draft, files):
    only(draft, *files)
    code, out = draft.run()
    assert code == 0 and f'{NONE_NEEDED}each" for this repo |' in out


@pytest.mark.parametrize("files", [["small.py"], ["docs/a.md", "small_test.py", "small.py"]])
def test_code_that_no_review_has_read(draft, files):
    only(draft, *files)
    assert "no review has read this branch" in refused(draft, "review")


def test_code_that_nobody_can_review_here(draft, load, monkeypatch):
    """The draft goes on without a review, and the user reads that it had none."""
    monkeypatch.setattr(load("tools"), "no_reviewer", lambda: "the plugin is not there")
    only(draft, "small.py")
    code, out = draft.run()
    assert code == 0 and "| review | NOT reviewed, although this repo asks for it: the plugin is not there |" in out


def test_a_stale_review_is_no_reason_to_go_without_one(draft, load, monkeypatch):
    monkeypatch.setattr(load("tools"), "no_reviewer", lambda: "the plugin is not there")
    rebase(draft, lines=61)
    assert "have it reviewed, as the step `check` says. the plugin is not there\n" in refused(draft, "review")


@pytest.mark.parametrize("wants", ["off", "big"])
def test_a_repo_that_asks_for_no_review_of_this(draft, wants):
    draft.world.settings(user=SETTINGS.replace('"each"', f'"{wants}"'))
    only(draft, "small.py")
    code, out = draft.run()
    assert code == 0 and f'{NONE_NEEDED}{wants}" for this repo |' in out


def test_a_review_that_has_not_ended(draft):
    (draft.folder / "final.md").unlink()
    assert f"the review in {draft.folder} has not ended" in refused(draft, "review")


def test_the_newest_review_of_the_branch_counts(draft):
    """Also one that has not ended, although an older one has."""
    newer = draft.folder.with_name(RUN.replace("100000", "110000"))
    newer.mkdir()
    (newer / "pr.json").write_text(json.dumps({"url": URL, "headRefOid": draft.fix}))
    assert f"the review in {newer} has not ended" in refused(draft, "review")


def test_answers_to_another_review(draft):
    draft.answers.write_text(draft.answers.read_text().replace("1000", "0900"))
    assert f"does not start with `run: {RUN}`, the last review" in refused(draft, "review")


def test_the_first_line_of_the_answers_may_be_the_path_of_the_run(draft):
    draft.answers.write_text(draft.answers.read_text().replace(RUN, str(draft.folder)))
    assert draft.run()[0] == 0


def test_a_review_without_findings_needs_no_answers(draft):
    for file in (draft.folder / "round1").iterdir():
        file.write_text('{"findings": []}')
    draft.answers.unlink()
    assert draft.run()[0] == 0


def test_a_review_by_one_reviewer_says_so(draft):
    (draft.folder / "reviewers.json").write_text('{"sides": [{"name": "opus"}]}')
    draft.answers.write_text(f"run: {RUN}\nA-1 | fixed {draft.fix}\n")
    assert f"(read {draft.read[:12]} by opus, ONE reviewer only): 1 fixed, 0 declined |" in draft.run()[1]


def test_a_finding_that_the_judge_dropped_needs_no_answer(draft):
    (draft.folder / "decisions.json").write_text(json.dumps({"A-1": {"as": "blocking"}, "B-1": {"as": "rejected"}}))
    draft.answers.write_text(f"run: {RUN}\nA-1 | fixed {draft.fix}\n")
    code, out = draft.run()
    assert code == 0 and "): 1 fixed, 0 declined |" in out


def test_a_finding_without_an_answer(draft):
    draft.answers.write_text(f"run: {RUN}\nA-1 | fixed {draft.fix}\nB-1 | declined\n")
    assert "review: B-1 (blocking) a.py:3 title of B-1: no answer yet. Fix: write a line" in refused(draft, "review")


def test_a_blocker_of_the_review_before_that_nobody_reported_again(draft):
    old = {"id": "OLD-1", "file": "a.py", "line": 3, "title": "anyone can delete", "claim": "no check"}
    (draft.folder / "pairs.json").write_text(json.dumps({"same": [], "carried": [old]}))
    assert "review: OLD-1 (blocking) a.py:3 anyone can delete: no answer yet" in refused(draft, "review")
    draft.answers.write_text(draft.answers.read_text() + "OLD-1 | declined | only the owner gets here\n")
    assert "- OLD-1 (blocking) a.py:3 anyone can delete: only the owner gets here\n" in draft.run()[1]


def test_fixed_by_the_commit_that_was_reviewed(draft):
    draft.answers.write_text(draft.answers.read_text().replace(draft.fix, draft.read))
    assert f"title of A-1: {draft.read} is no commit of this branch after the reviewed" in refused(draft, "review")


def test_fixed_by_a_commit_of_another_branch(draft):
    draft.git("checkout", "-q", "--detach", draft.base)
    elsewhere = draft.commit("elsewhere", "other.py")
    draft.git("checkout", "-q", "--detach", draft.fix)
    draft.answers.write_text(draft.answers.read_text().replace(draft.fix, elsewhere))
    assert f"title of A-1: {elsewhere} is no commit of this branch" in refused(draft, "review")


def test_fixed_by_what_the_base_brought_in(draft):
    merged = merge_the_base(draft)
    for sha in (merged, draft.git("rev-parse", "origin/main")):
        draft.answers.write_text(f"run: {RUN}\nA-1 | fixed {sha}\nB-1 | declined | the caller checks it\n")
        code, out = draft.run()
        assert code == 0 and f"title of A-1 → {sha}\n" in out


def test_two_findings_fixed_by_one_commit(draft):
    draft.answers.write_text(f"run: {RUN}\nA-1 | fixed {draft.fix[:9]}\nB-1 | fixed {draft.fix[:9]}\n")
    code, out = draft.run()
    assert code == 0
    assert (f"- A-1 (blocking) a.py:3 title of A-1 → {draft.fix[:9]}\n"
            f"- B-1 (blocking) a.py:3 title of B-1 → {draft.fix[:9]}\n") in out


def test_commits_after_the_review(draft):
    """With the merge of the base, which can undo reviewed code, and without what came with it."""
    more = draft.commit("polish")
    merged = merge_the_base(draft)
    code, out = draft.run()
    listed = out.partition("no fix line names\n\n")[2].partition("\n\n## ")[0].splitlines()
    assert code == 0 and [line[:14] for line in listed] == [f"- {merged[:12]}", f"- {more[:12]}"]


def test_a_rebase_after_the_fixes_needs_no_new_review(draft):
    """Neither the reviewed commit under its new name nor those of the base count as commits after the review."""
    rebase(draft)
    code, out = draft.run()
    assert code == 0
    again = draft.git("rev-parse", "HEAD~2")
    assert f"(read {again[:12]} by opus and codex): 1 fixed, 1 declined |" in out
    assert f"no fix line names\n\n- {draft.git('rev-parse', 'HEAD')[:12]} describe it\n\n## Review bots" in out


@pytest.mark.parametrize("change", [
    {"lines": 61},
    {"also": ("update-index", "--chmod=+x", "big.py")},
    {"also": ("mv", "other.py", "other_test.py")},   # code that runs no more
])
def test_a_rebase_that_changed_the_code(draft, change):
    rebase(draft, **change)
    assert "or a rebase changed the code that one had read" in refused(draft, "review")


def test_a_rebase_that_put_a_reviewed_line_elsewhere(draft):
    """It adds the same line, but the check stands in another place now."""
    draft.git("reset", "-q", "--hard", draft.base)
    draft.git("update-ref", "refs/remotes/origin/main", draft.commit("base moved", "big.py", lines=60))
    guard(draft, 5)
    (draft.folder / "diff.patch").write_text(draft.diff())
    guard(draft, 50)
    draft.answers.write_text(f"run: {RUN}\nA-1 | declined | by design\nB-1 | declined | by design\n")
    assert "or a rebase changed the code that one had read" in refused(draft, "review")


def test_a_rebase_that_put_another_binary_in_place_of_the_reviewed_one(draft):
    """Git shows no line of either."""
    binary(draft, b"\0good")
    (draft.folder / "diff.patch").write_text(draft.diff())
    binary(draft, b"\0evil")
    draft.answers.write_text(f"run: {RUN}\nA-1 | declined | by design\nB-1 | declined | by design\n")
    assert "or a rebase changed the code that one had read" in refused(draft, "review")


@pytest.mark.parametrize("name, value", [("diff.noprefix", "true"), ("diff.external", "true"), ("color.ui", "always")])
def test_a_rebase_with_git_settings_of_the_users_own(draft, name, value):
    rebase(draft)
    draft.git("config", name, value)
    assert draft.run()[0] == 0


def test_fixed_by_the_reviewed_commit_under_its_new_name(draft):
    rebase(draft)
    again = draft.git("rev-parse", "HEAD~2")
    draft.answers.write_text(f"run: {RUN}\nA-1 | fixed {again}\nB-1 | declined | the caller checks it\n")
    assert f"title of A-1: {again} is no commit of this branch after the reviewed" in refused(draft, "review")


# what people and bots wrote

@pytest.mark.parametrize("last", [thread("Done in abc123", 4), thread("why here?", 4, author="octocat"),
                                  thread("please fix", 4, isOutdated=True)])
def test_a_thread_that_has_its_answer(draft, last):
    draft.pr["reviewThreads"]["nodes"].append(last)
    assert draft.run()[0] == 0


def test_a_thread_without_an_answer(draft):
    draft.pr["reviewThreads"]["nodes"].append(thread("thanks, will look", 4))
    assert f"no answer in the review thread {URL}#t4. Fix: answer with `Fixed in <sha>`" in refused(draft, "threads")


@pytest.mark.parametrize("where, said", [("reviews", review("ben", "CHANGES_REQUESTED", "why not reuse X?", day=26)),
                                         ("comments", comment("ben", "does this cover the bulk path?", day=26))])
def test_a_person_without_an_answer(draft, where, said):
    draft.pr[where]["nodes"].append(said)
    assert "no answer to what @ben wrote on the pull request" in refused(draft, "threads")


def test_a_bot_that_somebody_else_called(draft):
    draft.comments[0]["author"]["login"] = "ben"
    assert "nobody has called reviewer" in refused(draft, "bots")


def test_a_repo_without_bots(draft):
    draft.world.settings(user=SETTINGS.partition("bots")[0])
    code, out = draft.run()
    assert code == 0 and "| bots | called: none has to be |" in out and "## Review bots\n\nNone.\n" in out


def test_a_bot_that_has_not_written_yet(draft):
    del draft.comments[1:5]
    code, out = draft.run()
    assert code == 0 and "- reviewer: no word yet\n- second: no word yet\n" in out


# beside `software-factory evidence`

NOTHING = ": nothing\nTo fix or to answer: nothing"


@pytest.mark.parametrize("named, spoil", [
    (NOTHING, lambda draft: None),
    ("there is no /", lambda draft: draft.spec.unlink()),
    ("has no line `Fixes EX-7`", lambda draft: draft.pr.update(body="Why")),
    ("conflicts with main", lambda draft: draft.pr.update(mergeable="CONFLICTING")),
    ("this folder is at", lambda draft: setattr(draft, "head", "c7" * 20)),   # somebody else pushed that
    ("lint is red", lambda draft: draft.checks.append(job("lint", "FAILURE"))),
    ("- lint", lambda draft: draft.checks.append(job("lint", "IN_PROGRESS"))),
    ("a draft needs the label `run-ci`", lambda draft: draft.checks.clear()),
    ("it may wait for an approval", lambda draft: (draft.pr.update(mergeStateStatus="UNSTABLE"), draft.checks.pop())),
    ("no review has read this branch", lambda draft: only(draft, "small.py")),
    ("a rebase changed the code", lambda draft: rebase(draft, lines=61)),
    ("- your review in /", lambda draft: (draft.folder / "final.md").unlink()),
    ("title of A-1: no answer yet", lambda draft: draft.answers.unlink()),
    ("is no commit of this branch", lambda draft: draft.answers.write_text(
        f"run: {RUN}\nA-1 | fixed {draft.read}\nB-1 | declined | by design\n")),
    ("no answer in the review thread", lambda draft: draft.pr["reviewThreads"]["nodes"].append(thread("hm", 4))),
    ("no answer to what @ben wrote", lambda draft: draft.comments.append(comment("ben", "why?", day=26))),
    ("nobody has called reviewer", lambda draft: draft.comments[0].update(body="thanks")),
])
def test_evidence_names_what_packet_refuses_for_and_has_nothing_left_when_it_passes(draft, named, spoil):
    spoil(draft)
    code, _ = draft.run()
    left = draft.left()
    assert named in left and (code == 0) == (left == NOTHING)


@pytest.mark.parametrize("elsewhere", [("checkout", "-q", "-b", "other"),
                                       ("remote", "set-url", "origin", "git@github.com:octocat/notes.git")])
def test_evidence_asks_nothing_of_a_folder_that_is_not_the_worktree(draft, elsewhere):
    draft.git(*elsewhere)
    draft.spec.unlink()
    draft.run()
    assert draft.left() == NOTHING


# what can't be read

def test_a_mistake_in_the_settings_is_shown(draft):
    """A line that does not count may be the one that asked for more. Not one about another repo."""
    draft.world.settings(user=SETTINGS.replace('"each"', '"always"').replace("[repo", 'colour = "red"\n[repo')
                         + 'ask = "slack"\n[repo."octocat/notes"]\nask = "slack"\nreview = "never"\n')
    code, out = draft.run()
    shown = out.partition("## Mistakes in the settings\n")[2].partition("\n## ")[0]
    assert code == 0 and shown.count("\n- ") == 3 and "octocat/notes" not in shown
    assert "colour" in shown and '`review = "always"`' in shown and "the part slack is not on" in shown


@pytest.mark.parametrize("err, said", [
    ('no pull requests found for branch "feat/7"', "this branch has no pull request. Fix: open it as a draft"),
    ("HTTP 502", 'GitHub could not be read, gh says "HTTP 502"')])
def test_no_answer_from_github(draft, err, said):
    draft.world.answers("", "pr view", err=err, rc=1)
    assert said in refused(draft, "draft-pr")


def test_the_commit_that_was_finished_is_kept_and_none_that_was_not(draft, load):
    draft.run()
    kept = load("store").load(load("store").PACKETS())
    assert kept == {URL: draft.git("rev-parse", "HEAD")}
    draft.commit("not pushed yet")
    draft.head = kept[URL]
    assert draft.run()[0] == 1
    assert load("store").load(load("store").PACKETS()) == kept


def test_outside_of_a_repo(load, world, monkeypatch, capsys):
    monkeypatch.chdir(world.tmp)
    assert load("packet").main([]) == 1
    assert 'FAIL draft-pr: `git rev-parse` says "fatal: not a git repository' in capsys.readouterr().out
