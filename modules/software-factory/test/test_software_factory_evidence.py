"""scripts/evidence.py: what is said to be checked on a pull request, from GitHub's answer, the dual review's folders
and the results files in the user's clones. Every PR here has two commits: `a7…`, then the head `b7…`."""
import json
import os
from datetime import UTC, datetime

import pytest

PATCH = "diff --git a/a.py b/a.py\n--- a/a.py\n+++ b/a.py\n@@ -1 +1 @@\n{}\n"


def link(number, repo="octocat/hello"):
    return f"https://github.com/{repo}/pull/{number}"


@pytest.fixture
def evidence(load, world):
    world.settings(user=f'version = 1\nclones = ["{world.tmp}/code/*"]\n[on]\nparts = ["linear"]\n')
    return load("evidence")


@pytest.fixture
def clone(world):
    """clone("hello", "octocat/hello"): the user's clone of that repo in the folder `hello`."""
    def make(folder, repo, url="git@github.com:{}.git"):
        config = world.tmp / "code" / folder / ".git/config"
        config.parent.mkdir(parents=True)
        config.write_text(f'[remote "origin"]\n\turl = {url.format(repo)}\n\tfetch = +refs/heads/*\n')
    return make


@pytest.fixture
def results(world):
    """results("hello/pr-7-e2e", text): a results file in that folder below a clone's .local-dev, each newer than the
    one before. Gives its path."""
    made = []

    def write(place, text, name="results.md"):
        folder, _, below = place.partition("/")
        path = world.tmp / "code" / folder / ".local-dev" / below / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        made.append(path)
        os.utime(path, (world.now + len(made),) * 2)
        return path
    return write


@pytest.fixture
def review(world):
    """review(7, "a700000000", "+x"): a finished dual review of hello#7 at that commit, which read that change and found
    `ids`. Gives its folder."""
    def write(number, sha, change="+x", day="20261201", finished=True, ids=()):
        folder = world.tmp / "runs" / f"hello-pr{number}-{day}-000000"
        (folder / "round1").mkdir(parents=True)
        found = [{"id": name, "severity": "blocking", "file": "a.py", "line": 3, "title": f"title of {name}"}
                 for name in ids]
        (folder / "reviewers.json").write_text('{"sides": [{"name": "opus"}]}')
        (folder / "round1/opus.json").write_text(json.dumps({"findings": found}))
        (folder / "pr.json").write_text(json.dumps({"url": link(number), "headRefOid": sha}))
        (folder / "diff.patch").write_text(PATCH.format(change))
        if finished:
            (folder / "final.md").write_text("")
        return folder
    return write


@pytest.fixture
def told(evidence, world, node, capsys):
    """told(7, …): what the program prints about hello#7, whose last commit changed `file` and has this message. Its
    checks, threads, comments and so on are those of `on_it`, as GitHub gives them."""
    def ask(number=7, file="a.py", lines=5, message="", text="", repo="octocat/hello", now="+x", on_it=None, **over):
        pr = {"number": number, "url": link(number, repo), "title": f"Say {number}",
              "body": f"Part of EX-{number}00\n\n{text}", "headRefName": "x", "headRefOid": f"b{number}00000000",
              "changedFiles": 2,
              "files": [{"path": file, "additions": lines, "deletions": 0},
                        {"path": "a_test.py", "additions": 900, "deletions": 0}],
              "commits": [{"oid": f"a{number}00000000", "messageBody": ""},
                          {"oid": f"b{number}00000000", "messageBody": message}], **over}
        world.answers(pr, "pr view", link(number, repo))
        world.answers(PATCH.format(now), "pr diff", link(number, repo))
        both = node(number, repo, headRefOid=pr["headRefOid"], **(on_it or {}))
        world.answers({"data": {"p0": both}}, "resource(url:", link(number, repo))
        evidence.results.cache_clear()   # one run of the program reads them once
        evidence.main([link(number, repo)])
        return capsys.readouterr().out
    return ask


@pytest.fixture
def row(told):
    """row(7, …): the cells of the row of hello#7 in what `told` gives."""
    def ask(*args, **over):
        head, rule, line = told(*args, **over).splitlines()[:3]
        assert head == "| PR | Dual review | /simplify | Local test | Live |" and rule == "|---|---|---|---|---|"
        return dict(zip(("pr", "review", "simplify", "test", "live"), line.strip("| ").split(" | "), strict=True))
    return ask


@pytest.fixture
def listed(load, evidence):
    """listed("EX-700"): a part listed these items."""
    def save(*keys):
        ticket = {"part": "linear", "prs": [], "repo_path": None, "closes": None}
        tickets = {key: ticket for key in keys}
        load("store").save(load("store").ITEMS(), {**load("items").BEFORE, "tickets": tickets})
    return save


# --- the dual review

def test_a_review_of_the_newest_commit_is_at_the_head(row, review):
    review(7, "b700000000")
    review(7, "a700000000", day="20261202", finished=False)   # it never finished, so the older one counts
    assert row(7)["review"] == "at the head"


def test_a_review_of_an_older_commit_says_whether_the_code_is_still_the_same(row, review):
    for number in (2, 3):
        review(number, f"a{number}00000000")
    assert row(2, now="+y")["review"] == "at a20000000, 1 file(s) changed since"
    assert row(3)["review"] == "at a30000000, code same as the head"


def test_without_a_review_it_is_not_shown_and_without_code_not_needed(row):
    assert row(7)["review"] == "not shown"
    assert row(4, "docs/x.md")["review"] == "not needed (no code that runs)"


# --- /simplify

@pytest.mark.parametrize("pr, said", [
    ({"lines": 51}, "not shown (51 lines)"),
    ({"lines": 50}, "not needed (50 lines)"),
    ({"file": "docs/x.md", "lines": 80}, "not needed (0 lines)"),
    ({"file": "uv.lock", "lines": 80}, "not needed (0 lines)"),
    ({"lines": 51, "message": "why\n\nSimplified: a helper"}, "ran at the head"),
    ({"lines": 51, "message": "not Simplified: yet"}, "not shown (51 lines)")])
def test_simplify_is_asked_for_from_51_lines_on(row, pr, said):
    assert row(**pr)["simplify"] == said


def test_simplify_that_ran_at_an_older_commit_says_which(row):
    commits = [{"oid": "a700000000", "messageBody": ""}, {"oid": "b700000000", "messageBody": "Simplified: x"},
               {"oid": "c700000000", "messageBody": ""}]
    found = row(7, headRefOid="c700000000", commits=commits)
    assert found["simplify"] == "ran at b70000000, 1 commit(s) before the head"


def test_nothing_is_not_needed_when_github_does_not_give_every_file(row):
    found = row(4, "docs/x.md", changedFiles=140)
    assert found["review"] == "not shown" and found["simplify"] == "not shown (at least 0 lines)"
    assert found["test"].startswith("not shown")


# --- the local test

def test_a_results_file_is_found_by_the_pull_request_in_its_path_and_says_which_commit(row, clone, results):
    clone("hello", "octocat/hello")
    file = results("hello/pr-1-e2e", "at a100000000")
    assert row(1)["test"] == f"read {file} (names a10000000, 1 commit(s) before the head)"
    file = results("hello/e2e-day/7", "first a700000000, then all good at b700000000")
    assert row(7)["test"] == f"read {file} (names the head)"   # the newest one that it names


def test_a_results_file_is_found_by_the_item_of_the_pull_request(row, clone, results, listed):
    clone("hello", "octocat/hello")
    file = results("hello/ex-200", "it worked")
    assert row(2)["test"] == "not shown"   # no part listed EX-200, so it is only a word
    listed("EX-200")
    assert row(2)["test"] == f"read {file} (names no commit of this PR)"


def test_a_results_file_of_several_is_found_by_the_name_of_each_in_its_text(row, clone, results):
    clone("hello", "octocat/hello")
    file = results("hello/shared", "| PR 3 b300000000 | PASS |, 5 rows, #6, 4/8, and hello#9, " + link(10))
    results("hello/pr-55", "| x | PASS |")
    assert row(3)["test"] == f"read {file} (names the head)"
    assert row(9)["test"] == row(10)["test"] == f"read {file} (names no commit of this PR)"
    for number in (5, 6, 8):   # a bare number is in any text
        assert row(number)["test"] == "not shown"


def test_the_newest_results_file_counts(row, clone, results):
    clone("hello", "octocat/hello")
    results("hello/pr-7-e2e", "first", "results.md")
    newest = results("hello/pr-7-e2e", "again", "results-2.md")
    assert row(7)["test"].startswith(f"read {newest} ")


def test_in_a_clone_of_another_repo_only_the_whole_name_counts(row, clone, results):
    clone("hello", "octocat/hello")
    clone("other", "octocat/notes")
    clone("mine", "mona/hello")
    results("other/pr-7-e2e", "PR 7 is fine")
    results("mine/shared", "mona/hello#7 and " + link(7, "mona/hello"))
    assert row(7)["test"] == "not shown"
    file = results("other/shared", "octocat/hello#7 is fine")
    assert row(7)["test"].startswith(f"read {file} ")


@pytest.mark.parametrize("url", ["git@github.com-work:{}.git", "https://github.com/{}", "https://github.com/{}/",
                                 "ssh://git@github.com/{}.git"])
def test_a_clone_is_known_by_the_address_of_its_remote(row, clone, results, url):
    clone("any-name", "Octocat/Hello", url)
    results("any-name/pr-7-e2e", "")
    assert row(7)["test"].startswith("read ")


def test_without_a_clone_it_says_that_it_could_not_look(row, world):
    assert row(7)["test"] == "not shown (`clones` in your settings leads to no clone of octocat/hello)"
    assert row(4, "docs/x.md")["test"] == "not needed (no code that runs)"


def test_the_factorys_own_folder_is_no_place_for_results(row, clone, results, world):
    clone("hello", "octocat/hello")
    results("hello/software-factory/pr-7", "")
    world.state.symlink_to(world.tmp / "code/hello/.local-dev/software-factory")
    assert row(7)["test"] == "not shown"


# --- live

@pytest.mark.parametrize("text, said", [
    ("Live: one chat turn on a | local stack -> it answered", "one chat turn on a / local stack -> it answered"),
    ("**Live:** NOT run. It needs a real workspace. " + "word " * 60,
     "NOT run. It needs a real workspace." + " word" * 24 + " ..."),
    ("## Live\n\nThe page, by hand.\n\n## Next", "The page, by hand."),
    ("Live:\n\n## Next\n\nDelivered: x", "not shown"),
    ("", "not shown")])
def test_what_the_text_of_the_pull_request_says_about_a_real_try(row, text, said):
    assert row(7, text=text)["live"] == said


# --- what came back on one that is named

BOTS = """version = 1
[repo."octocat/hello"]
must_run = ["types"]
review = "each"
bots = {reviewer = {by = "scribe", call = "@reviewer"}, second = {by = "hubot", call = "@second"}}
"""


def job(name, conclusion="SUCCESS", status="COMPLETED"):
    return {"__typename": "CheckRun", "name": name, "status": status, "conclusion": conclusion, "checkSuite": None,
            "startedAt": "2026-12-24T10:01:00Z", "detailsUrl": f"https://ci.example/{name}"}


def on_it(*jobs, **over):
    """What GitHub gives for a PR with these checks on its last commit."""
    contexts = {"pageInfo": {"hasNextPage": False}, "nodes": list(jobs)}
    return {"commits": {"nodes": [{"commit": {"statusCheckRollup": {"contexts": contexts}}}]}, **over}


def wrote(login, body, hour, edited=None, kind="Bot"):
    return {"author": {"__typename": kind, "login": login}, "body": body, "url": f"{link(7)}#{login}{hour}",
            "createdAt": f"2026-12-24T{hour}:00:00Z", "updatedAt": f"2026-12-24T{edited or hour}:00:00Z"}


@pytest.fixture
def lists(told, load, world, monkeypatch, tmp_path):
    """lists(on_it(…), comments=[…]): what stands about hello#7 below the table, with these comments for its bots. It
    runs in an empty folder, so without a dispositions.md."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(load("tools"), "no_reviewer", lambda: "")

    def ask(github, comments=(), **over):
        return told(on_it={"comments": {"nodes": list(comments)}, **github}, **over).partition("\n\nhello#7\n")[2]
    return ask


@pytest.fixture
def dispositions(tmp_path):
    """dispositions(folder, "A-1 | fixed b700000000"): the worker's answers to that review, in the test's folder."""
    def write(folder, *lines):
        file = tmp_path / ".local-dev/ship/dispositions.md"
        file.parent.mkdir(parents=True)
        file.write_text("\n".join([f"run: {folder.name}", *lines]))
    return write


def test_all_answers_on_a_pull_request_come_from_one_command(lists, review, world):
    world.settings(account=BOTS)
    folder = review(7, "b700000000", ids=["A-1", "A-2"])
    thread = {"isResolved": False, "isOutdated": False, "comments": {"nodes": [
        {"author": {"login": "scribe"}, "body": "a typo", "url": link(7) + "#t1"}]}}
    github = on_it(job("docs"), job("test", "FAILURE"), job("e2e", None, "IN_PROGRESS"),
                   reviewThreads={"pageInfo": {"hasNextPage": False}, "nodes": [thread]})
    said = [wrote("octocat", "@reviewer @second", 10), wrote("scribe", "one typo", 11),
            wrote("mona", "why?", 12, kind="User")]
    assert lists(github, said) == f"""\
Came back (3):
- checks: 1 passed, 1 failed
- reviewer: {link(7)}#scribe11
- your review of b70000000, 2 of 2 findings to act on: {folder}/final.md
Still running (3):
- e2e
- types, which has not started
- second, which has written nothing since it was called
To fix or to answer (5):
- test is red · https://ci.example/test
- no answer in the review thread {link(7)}#t1
- no answer to what @mona wrote on the pull request
- A-1 (blocking) a.py:3 title of A-1: no answer yet
- A-2 (blocking) a.py:3 title of A-2: no answer yet
"""


def test_it_asks_github_twice_for_a_pull_request(lists, world):
    """Once for the table and once for the lists."""
    world.settings(account=BOTS)
    lists(on_it())
    assert len(world.asked()) == 2


def test_nothing_is_left_when_all_is_green_and_answered(lists, review):
    review(7, "b700000000")
    assert lists(on_it(job("test"))).endswith("\nStill running: nothing\nTo fix or to answer: nothing\n")


def test_a_conflict_is_to_fix(lists):
    assert "\n- conflicts with main\n" in lists(on_it(mergeable="CONFLICTING"))


def test_two_red_checks_of_one_name_have_a_line_each(lists):
    def red(workflow):
        its_run = {"workflowRun": {"event": "push", "workflow": {"name": workflow}}}
        return {**job("build", "FAILURE"), "detailsUrl": f"https://ci.example/{workflow}", "checkSuite": its_run}
    found = lists(on_it(red("mac"), red("web")))
    assert "0 passed, 2 failed" in found
    assert "\n- build is red · https://ci.example/mac\n- build is red · https://ci.example/web\n" in found


def test_a_check_that_people_answer_is_theirs(lists, world):
    world.settings(account='version = 1\n[repo."octocat/hello"]\nperson_checks = {"UI" = "accept the pictures"}\n')
    found = lists(on_it(job("UI", "FAILURE")))
    assert "0 passed, 0 failed\n- left to people: UI (failure)\n" in found


def test_checks_that_a_label_starts_are_not_waited_for(lists, world):
    world.settings(account='version = 1\n[repo."octocat/hello"]\nmust_run = ["types"]\nstart_ci = "label:run-ci"\n')
    found = lists(on_it(isDraft=True))
    assert "Still running: nothing\n" in found and "\n- types has not run: a draft needs the label `run-ci`\n" in found


def test_a_push_whose_checks_github_does_not_list_yet(lists, node):
    history = node()["history"]
    history["nodes"][0]["commit"]["committedDate"] = datetime.now(UTC).isoformat()
    assert "Still running (1):\n- pushed just now, its checks have not started\n" in lists(on_it(history=history))


def test_a_text_in_an_approval_is_shown(lists):
    said = {**wrote("mona", "LGTM, but rename the flag", 11, kind="User"), "state": "APPROVED",
            "submittedAt": "2026-12-24T11:00:00Z"}
    found = lists(on_it(reviews={"nodes": [said]}))
    assert '\n- an approval with a text, @mona: "LGTM, but rename the flag"\n' in found


@pytest.mark.parametrize("state, said", [("MERGED", "it is merged"), ("CLOSED", "it is closed")])
def test_after_the_merge_only_people_wait_for_an_answer(lists, world, state, said):
    world.settings(account=BOTS)
    found = lists(on_it(job("test", "FAILURE"), state=state), [wrote("mona", "why?", 12, kind="User")])
    assert f"\n- {said}\n" in found
    assert found.endswith("nothing\nTo fix or to answer (1):\n- no answer to what @mona wrote on the pull request\n")


def test_an_author_whose_account_is_gone(lists):
    assert "To fix or to answer: nothing" in lists(on_it(author=None))


def test_a_finding_is_to_fix_until_it_has_its_answer(lists, review, dispositions):
    """Also after a push. A line without a commit or a reason is no answer."""
    dispositions(review(7, "a700000000", ids=["A-1", "A-2", "A-3", "A-4"]),
                 "A-1 | fixed b700000000", "A-2 | declined | by design", "A-3 | todo", "A-4 | declined |")
    left = lists(on_it(), now="+y").partition("To fix or to answer (2):\n")[2]
    assert [line[:5] for line in left.splitlines()] == ["- A-3", "- A-4"]


def test_after_a_push_nobody_can_say_elsewhere_which_findings_are_left(lists, review):
    review(7, "a700000000", ids=["A-1"])
    found = lists(on_it(), now="+y")
    assert "To fix or to answer (1):\n- 1 finding(s) of your review, and the code has changed since: only in" in found


def test_a_review_runs_as_long_as_it_writes_something(lists, review):
    review(7, "a700000000")
    folder = review(7, "b700000000", day="20261202", finished=False)
    assert f"Still running (1):\n- your review in {folder}\n" in lists(on_it())


def test_a_review_that_stopped_halfway_is_not_waited_for(lists, review, world):
    folder = review(7, "b700000000", finished=False)
    for path in folder.rglob("*"):
        os.utime(path, (world.now,) * 2)
    found = lists(on_it())
    assert "Still running: nothing\n" in found
    assert f"\n- your review stopped halfway: `dual-review next {folder}`" in found


@pytest.mark.parametrize("wants, said", [
    ("each", "To fix or to answer (1):\n- no review has read this branch"), ("off", "To fix or to answer: nothing\n")])
def test_a_review_is_missing_only_where_the_repo_asks_for_one(lists, world, wants, said):
    world.settings(account=f'version = 1\n[repo."octocat/hello"]\nreview = "{wants}"\n')
    assert said in lists(on_it())


def test_a_review_that_nobody_can_run_here_is_not_to_fix(lists, load, monkeypatch, world):
    world.settings(account='version = 1\n[repo."octocat/hello"]\nreview = "each"\n')
    monkeypatch.setattr(load("tools"), "no_reviewer", lambda: "install it")
    found = lists(on_it())
    assert "\n- NOT reviewed, although this repo asks for it: install it\n" in found
    assert found.endswith("To fix or to answer: nothing\n")


@pytest.mark.parametrize("where, said", [
    ("comments", wrote("scribe", "fine", "09", edited=11)),   # it edits the one comment it has
    ("reviews", {**wrote("scribe", "fine", 11), "state": "COMMENTED", "submittedAt": "2026-12-24T11:00:00Z"})])
def test_a_bot_answers_with_an_edit_or_a_review_too(lists, world, where, said):
    world.settings(account=BOTS.partition("must_run")[0] + 'bots = {reviewer = {by = "scribe", call = "@reviewer"}}\n')
    github = on_it(comments={"nodes": [wrote("octocat", "@reviewer", 10)]}, reviews={"nodes": []})
    github[where]["nodes"].append(said)
    found = lists(github)
    assert f"\n- reviewer: {said['url']}\n" in found and "Still running: nothing\n" in found


def test_a_bot_that_nobody_called(lists, world):
    world.settings(account=BOTS)
    assert "\n- nobody has called reviewer, second. Fix: `gh pr comment " in lists(on_it())


# --- which pull requests

def test_without_a_name_it_is_every_open_one_that_is_not_hidden(evidence, world, node, row, capsys):
    world.settings(account='version = 1\n[on]\nhide = ["octocat/old"]\n')
    found = [node(7), node(7, "mona/hello"), node(8, "octocat/old")]
    world.answers([{"data": {"search": {"pageInfo": {"hasNextPage": False}, "nodes": found}}}], "search(")
    row(7)
    row(7, repo="mona/hello", title="a | b")
    evidence.main([])
    first, second = capsys.readouterr().out.splitlines()[2:]
    assert first.startswith("| octocat/hello#7 Say 7 | ") and second.startswith("| mona/hello#7 a / b | ")


def test_a_name_is_one_the_watcher_follows_or_has_its_owner(evidence, load, world):
    load("store").save(load("store").WATCH(), {"hello#7": {"url": link(7)}})
    assert evidence.link("hello#7") == evidence.link("octocat/hello#7") == evidence.link(link(7) + "/files") == link(7)
    for said in ("hello#8", "#7", "7"):
        with pytest.raises(load("ship").Fail, match=f"^{said} is none of your open pull requests: give its link"):
            evidence.link(said)


def test_a_pull_request_that_github_does_not_give_is_an_error(evidence, load, world):
    world.answers("", "pr view", err="no pull request 99", rc=1)
    with pytest.raises(load("ship").Fail, match="no pull request 99"):
        evidence.main([link(99)])
