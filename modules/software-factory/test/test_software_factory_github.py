"""ship.py and my_prs.py: what GitHub says about your pull requests, and who has to do what next on each."""
import json
import subprocess
import threading
import time

import pytest

FACTS = {"must_run": [], "start_ci": None, "approved_by": "github", "owed_by": None, "person_checks": {},
         "not_ci": {}, "before_merge": None, "no_reply": [], "review": "off", "deploys": {}, "wrong": []}
OWNERS = {"approved_by": "label:owners-approved", "owed_by": "owners"}
PLAN = {"not_ci": {"plan/": "read the failed plan", "apply": "read the failed apply"},
        "before_merge": {"when": "plan/", "unless": "apply", "say": "apply, then merge"}}
LABEL = {"must_run": ["build"], "start_ci": "label:run-ci"}
SHOTS = {"person_checks": {"UI Review": "accept the new screenshots"}}
STATE, CHECKS, CHANGES = "mergeStateStatus", "statusCheckRollup", "files(first"   # each stands in one of the searches


def job(name, state="SUCCESS", at="2026-12-24T10:01:00Z", run=8):
    """A check run of the workflow `ci`; `state` is its result, or how far it is."""
    going = state in ("QUEUED", "IN_PROGRESS")
    return {"__typename": "CheckRun", "name": name, "startedAt": at,
            "status": state if going else "COMPLETED", "conclusion": None if going else state,
            "detailsUrl": f"https://github.com/octocat/hello/actions/runs/{run}/job/1",
            "checkSuite": {"workflowRun": {"event": "pull_request", "workflow": {"name": "ci"}}}}


def status(name, state, description=""):
    return {"__typename": "StatusContext", "context": name, "state": state, "description": description}


def checks(*contexts, more=False):
    found = {"pageInfo": {"hasNextPage": more}, "nodes": list(contexts)}
    return {"nodes": [{"commit": {"statusCheckRollup": {"contexts": found}}}]}


def thread(body, url, author="mona", **over):
    last = {"author": author and {"login": author}, "body": body, "url": url}
    return {"isResolved": False, "isOutdated": False, "comments": {"nodes": [last]}, **over}


def threads(*nodes, more=False):
    return {"pageInfo": {"hasNextPage": more}, "nodes": list(nodes)}


def person(login):
    return {"__typename": "User", "login": login}


def bot(login):
    return {"__typename": "Bot", "login": login}


def review(author, body, state="COMMENTED", at="2026-12-24T11:00:00Z"):
    return {"author": author, "body": body, "state": state, "submittedAt": at}


def comment(author, body, at="2026-12-24T11:00:00Z"):
    return {"author": author, "body": body, "createdAt": at}


def page(*nodes):
    return [{"data": {"search": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": list(nodes)}}}]


@pytest.fixture
def settings(load, world):
    world.settings(user='version = 1\n[groups]\npersonal = ["octocat/*"]\nwork = ["example/app-*"]\n'
                        '[on]\ngroups = ["personal"]\n')
    return load("settings").load()


@pytest.fixture
def everywhere(load, world):
    return load("settings").load()


@pytest.fixture
def search(load, world, everywhere):
    """search(node, …): your PRs, when these are what GitHub gives to every question."""
    def answer(*nodes):
        world.answers(page(*nodes))
        return load("my_prs").search(everywhere)
    return answer


# The search

def test_a_pr_gets_its_plain_keys(search, node):
    def commit(oid, at, name):
        return {"commit": {"oid": oid, "committedDate": at, "messageHeadline": "x", "author": {"name": name},
                           "parents": {"totalCount": 1}}}

    seven = node(
        7, isDraft=True, labels={"nodes": [{"name": "run-ci"}, {"name": "docs"}]}, additions=20, deletions=4,
        body="See https://claude.ai/code/session_01Old and\nhttps://claude.ai/code/session_01Example\n",
        files={"totalCount": 2, "nodes": [{"path": "hello.py", "additions": 12, "deletions": 3},
                                          {"path": "docs/a.md", "additions": 8, "deletions": 1}]},
        history={"totalCount": 2, "nodes": [commit("c1", "2026-12-24T10:00:00Z", "Octo Cat"),
                           commit("c2", "2026-12-24T12:00:00Z", "Hubot (bot)")]},
        first={"nodes": [{"commit": {"author": {"name": "Mona"}}}]})
    seven["baseRepository"].update(defaultBranchRef={"name": "trunk"}, marker={"text": "the public site\n"})
    [pr] = search(seven)
    want = {"repo": "octocat/hello", "ref": "hello#7", "default": "trunk", "marker": "the public site\n",
            "labels": {"run-ci", "docs"}, "paths": ["hello.py", "docs/a.md"], "big": False,
            "shas": ["c1", "c2"], "first_author": "Mona", "last_author": "Hubot (bot)",
            "pushed": "2026-12-24T12:00:00Z", "session": "session_01Example", "onto": None,
            "reviews": [], "comments": [], "number": 7, "title": "Say hello", "isDraft": True}
    assert {key: pr[key] for key in want} == want


def test_a_pr_without_a_session_link_or_a_marker_has_none(search, node):
    [pr] = search(node())
    assert (pr["session"], pr["marker"]) == (None, None)


@pytest.mark.parametrize("marker", [{"text": ""}, {"text": None}, {}])   # empty, no text, a folder
def test_a_marker_that_says_nothing_is_still_a_marker(search, node, marker):
    seven = node()
    seven["baseRepository"]["marker"] = marker
    [pr] = search(seven)
    assert pr["marker"] == ""


def test_an_author_whose_account_is_gone_is_called_ghost_as_on_github(search, node, load):
    [pr] = search(node(comments={"nodes": [comment(None, "and on Windows?")]}))
    assert "@ghost" in load("my_prs").next_action(pr, FACTS).action


def test_the_searches_are_joined_by_url_and_the_oldest_comes_first(load, world, everywhere, node):
    old, new = node(7), node(9, createdAt="2026-12-24T12:00:00Z")
    parts = (("mergeable", "mergeStateStatus", "title", "state", "createdAt", "number", "headRefName", "baseRefName",
              "headRefOid", "isDraft", "body", "reviewDecision", "labels", "additions", "deletions", "baseRepository"),
             ("commits",),
             ("files", "history", "first", "reviewThreads", "author", "reviews", "comments"))
    for word, keys in zip((STATE, CHECKS, CHANGES), parts):
        world.answers(page(*({"url": pr["url"], **{key: pr[key] for key in keys}} for pr in (new, old))), word)
    found = load("my_prs").search(everywhere)
    assert [pr["ref"] for pr in found] == ["hello#7", "hello#9"]
    assert all(pr["paths"] and pr["mergeable"] == "MERGEABLE" and pr["commits"]["nodes"] for pr in found)
    assert len(world.asked()) == len(parts)


def test_the_searches_run_side_by_side(load, everywhere, monkeypatch):
    my_prs = load("my_prs")
    together = threading.Barrier(len(my_prs.PARTS), timeout=10)

    def read(*_):
        together.wait()   # breaks when one search waits for the end of another
        return page()
    monkeypatch.setattr(load("ship"), "read", read)
    assert my_prs.search(everywhere) == []


def test_a_pr_that_was_opened_or_closed_between_the_searches_waits_for_the_next_list(load, world, everywhere, node):
    world.answers(page(node(7), node(8)), STATE)
    world.answers(page(node(7)))
    assert [pr["number"] for pr in load("my_prs").search(everywhere)] == [7]


def test_every_page_of_an_answer_counts(load, world, everywhere, node):
    world.answers(page(*(node(n) for n in range(1, 101))) + page(node(101)))
    assert len(load("my_prs").search(everywhere)) == 101
    assert all(word in asked for asked in world.asked()
               for word in ("--paginate", "after:$endCursor", "pageInfo{hasNextPage endCursor}"))   # gh needs all three


def test_only_the_repos_of_the_group_are_asked_for_and_kept(load, world, settings, node):
    world.answers(page(node(7, "example/app-web"), node(8, "example/other")), "org:example")
    world.answers(page(node(9)), "org:octocat")
    my_prs = load("my_prs")
    assert [pr["repo"] for pr in my_prs.search(settings)] == ["octocat/hello"]
    assert [pr["repo"] for pr in my_prs.search(settings, "work")] == ["example/app-web"]
    assert all("is:pr is:open author:@me archived:false" in asked for asked in world.asked())


def test_no_groups_means_every_repo(search, world, node):
    assert len(search(node(7), node(8, "example/app"))) == 2
    assert not any("org:" in asked or "repo:" in asked for asked in world.asked())


def test_a_name_that_two_repos_share_is_written_with_its_owner(search, node):
    refs = [pr["ref"] for pr in search(node(7), node(8, "example/Hello"), node(9, "octocat/notes"))]
    assert refs == ["octocat/hello#7", "example/Hello#8", "notes#9"]


def test_a_pr_on_the_branch_of_another_one_names_it(search, node):
    prs = search(node(7, headRefName="feat/a"), node(8, baseRefName="feat/a"),
                 node(9, "octocat/notes", baseRefName="feat/a"))
    assert [pr["onto"] for pr in prs] == [None, "hello#7", None]


def test_the_lines_of_a_text_say_what_it_asks_and_what_is_owed_after_the_merge(search, node):
    [pr] = search(node(body="Says hello.\n\nAsks: in French too?\nThen: `make seed`\n"))
    assert (pr["asks"], pr["after"], pr["then"], pr["holds"]) == (
        ["in French too?"], [], ["make seed"], ["Asks: in French too?"])


@pytest.fixture
def after(load, search, node, monkeypatch):
    """after("#3", stands=("OPEN", "why not"), runs="waiting"): (the names that hello#7 still waits for, what it asks)
    when live.py says this of hello#3. runs=None: its live check does not answer."""
    def read(line, stands=("MERGED", ""), runs="live"):
        def ask(prs, *_):
            if not runs:
                raise load("ship").Fail("my-deploys: production does not answer")
            return {pr["url"]: {"state": runs} for pr in prs}
        monkeypatch.setattr(load("live"), "runs", ask)
        three = {"url": node(3)["url"], "state": stands[0]}
        monkeypatch.setattr(load("live"), "standing", lambda urls: {url: (three, stands[1]) for url in urls})
        [pr] = search(node(7, body=f"After: {line}"))
        assert all(one["url"] == three["url"] for one in pr["after"])
        return [one["ref"] for one in pr["after"]], pr["asks"]
    return read


OPEN, CLOSED = ("OPEN", "open, not merged"), ("CLOSED", "closed, not merged")


@pytest.mark.parametrize("line", ["#3", "Octocat/HELLO#3", "#3 live"])
def test_it_waits_for_one_that_is_open(after, line):
    assert after(line, stands=OPEN) == (["hello#3"], [])


@pytest.mark.parametrize("line, runs, waits", [
    ("#3", "waiting", []), ("#3 live", "live", []), ("#3 live", "none", []), ("#3 live", "waiting", ["hello#3"]),
    ("#3 live", "failed", ["hello#3"])])
def test_one_that_has_landed_holds_it_only_until_it_runs_when_the_line_says_so(after, line, runs, waits):
    assert after(line, runs=runs) == (waits, [])


@pytest.mark.parametrize("line, more, question", [
    ("#3", {"stands": CLOSED}, "After: #3 (hello#3: closed, not merged)"),
    ("#3 live", {"runs": "unknown"}, "After: #3 live (nothing says whether hello#3 runs)"),
    ("#3 live", {"runs": None}, "After: #3 live (nothing says whether hello#3 runs)")])
def test_what_no_program_can_tell_is_asked(after, line, more, question):
    assert after(line, **more) == ([], [question])


def test_a_landing_does_not_look_after_whom_it_comes(load, world, node):
    """The yes has judged that, and `land` goes by the order it noted."""
    seven = node(7, body="After: #3")
    world.answers({"data": {"p0": seven}}, "p0:resource")
    assert load("my_prs").reread_alone([seven["url"]])[seven["url"]]["after"] == []
    assert len(world.asked()) == 1


def test_a_fork_or_the_default_branch_is_nothing_to_stand_on(search, node):
    prs = search(node(5, headRefName="main", baseRefName="release"),
                 node(6, headRefName="next", isCrossRepository=True), node(7), node(8, baseRefName="next"))
    assert [pr["onto"] for pr in prs] == [None] * 4


@pytest.mark.parametrize("path, lines, big", [
    ("hello.py", 100, False), ("hello.py", 101, True), ("package.json", 500, True), ("tests/a.py", 500, False),
    ("web/__tests__/a.ts", 500, False), ("test_a.py", 500, False), ("a_test.go", 500, False), ("a.spec.ts", 500, False),
    ("a.stories.tsx", 500, False), ("docs/a.md", 500, False), (".wiki/a.txt", 500, False), ("uv.lock", 500, False),
    ("web/package-lock.json", 500, False), ("go.sum", 500, False),
])
def test_big_is_more_than_a_hundred_lines_of_code(search, node, path, lines, big):
    [pr] = search(node(files={"totalCount": 1, "nodes": [{"path": path, "additions": lines - 1, "deletions": 1}]}))
    assert pr["big"] is big


@pytest.mark.parametrize("files", [
    None, {"totalCount": 101, "nodes": [{"path": "a.md", "additions": 1, "deletions": 0}] * 100}])
def test_files_that_can_not_be_read_whole_are_none_and_big(search, node, files):
    [pr] = search(node(files=files))
    assert (pr["paths"], pr["big"]) == (None, True)


def test_a_renamed_file_counts_with_its_old_name_too(search, world, node):
    world.answers([{"filename": "docs/a.yml", "previous_filename": "prod/a.yml"}, {"filename": "b.py"}],
                  "repos/octocat/hello/pulls/7/files")
    moved = [{"path": "docs/a.yml", "additions": 0, "deletions": 0, "changeType": "RENAMED"},
             {"path": "b.py", "additions": 1, "deletions": 0, "changeType": "MODIFIED"}]
    [pr] = search(node(files={"totalCount": 2, "nodes": moved}))
    assert pr["paths"] == ["docs/a.yml", "b.py", "prod/a.yml"]


def test_a_merge_state_github_has_not_worked_out_is_asked_for_again(search, world, node):
    world.answers({"data": {"p0": {"mergeable": "CONFLICTING", "mergeStateStatus": "DIRTY"}}}, "p0:resource")
    prs = search(node(7), node(8, mergeable="UNKNOWN", mergeStateStatus="UNKNOWN"))
    assert [pr["mergeable"] for pr in prs] == ["MERGEABLE", "CONFLICTING"]
    assert sum("p0:resource" in asked for asked in world.asked()) == 1


def test_the_commits_of_a_pr_with_more_than_a_search_gives_are_read(search, world, node):
    """Without them a PR that takes in many others would not name the oldest ones. Merges are none of them, as always."""
    def commits(*oids, parents=1):
        return [{"sha": oid, "parents": [{}] * parents} for oid in oids]
    world.answers([{"commits": commits("c1", "c2") + commits("m1", parents=2)}, {"commits": commits("c3")}],
                  f"--paginate --slurp repos/octocat/hello/compare/main...{7:040x}")
    seven = node()
    seven["history"]["totalCount"] = 101
    [pr] = search(seven)
    assert pr["shas"] == ["c1", "c2", "c3"]


def test_threads_and_checks_that_a_search_cuts_off_are_read(search, world, node, load):
    pages = [{"data": {"repository": {"pullRequest": {"reviewThreads": threads(one)}}}}
             for one in (thread("Fixed in abc", "t1"), thread("why?", "t2"))]
    world.answers(pages, "number=7")
    rest = {"description": "", "link": "", "workflow": "ci"}
    world.answers([{"name": "test", "state": "SUCCESS", "bucket": "pass", **rest},
                   {"name": "e2e", "state": "FAILURE", "bucket": "fail", **rest}],
                  "pr checks https://github.com/octocat/hello/pull/8")
    seven, eight = search(node(7, reviewThreads=threads(thread("Fixed in abc", "t1"), more=True)),
                          node(8, commits=checks(job("test"), more=True)))
    next_action = load("my_prs").next_action
    assert next_action(seven, FACTS).action == "answer 1 review comment: [1](t2)"
    assert next_action(eight, FACTS).action == "red: e2e"


# Reading some of them again

def test_reread_gives_the_prs_asked_for_whatever_became_of_them(load, world, node):
    merged, closed = node(8, state="MERGED"), node(3, "octocat/notes", state="CLOSED", history={"totalCount": 0, "nodes": []})
    world.answers({"data": {"p0": merged, "p1": closed}}, "p1:resource")
    world.answers(page(node(6, headRefName="feat/a"), node(7, baseRefName="feat/a")))
    urls = [node(7)["url"], merged["url"], closed["url"]]
    now = load("my_prs").reread(urls)
    assert {url: pr["state"] for url, pr in now.items()} == dict(zip(urls, ("OPEN", "MERGED", "CLOSED")))
    assert now[urls[0]]["onto"] == "hello#6"   # a PR nobody asked for
    assert now[urls[1]]["ref"] == "hello#8"
    searches = [asked for asked in world.asked() if "search(" in asked]
    assert searches and all("repo:octocat/hello repo:octocat/notes" in asked for asked in searches)


def test_a_merge_of_the_default_branch_is_none_of_the_commits_a_pr_shares_with_another(load, world, everywhere, node):
    """hello#8 was built on hello#7, which then took in the default branch: hello#8 brings hello#7, not the reverse."""
    seven, eight = node(7), node(8)
    eight["history"]["nodes"][:0] = seven["history"]["nodes"]
    merge = {"oid": "c" * 40, "committedDate": "2026-12-24T11:00:00Z", "messageHeadline": "Merge branch 'main'",
             "author": {"name": "Octo Cat"}, "parents": {"totalCount": 2}}
    seven["history"]["nodes"] = [*seven["history"]["nodes"], {"commit": merge}]
    world.answers(page(seven, eight))
    prs = load("my_prs").search(everywhere)
    assert {pr["ref"]: load("sets").brings(pr, prs) for pr in prs} == {"hello#7": [], "hello#8": ["hello#7"]}


def test_reread_leaves_out_a_pr_that_github_no_longer_shows(load, world, node):
    world.answers({"data": {"p0": None}}, "p0:resource")
    world.answers(page(node(8)))
    assert list(load("my_prs").reread([node(7)["url"], node(8)["url"]])) == [node(8)["url"]]


# An error is never an empty list

@pytest.mark.parametrize("err, rc, told", [
    ("To get started with GitHub CLI, please run:  gh auth login\nOr use a token.", 4, "run `gh auth login`"),
    ("gh: Bad credentials (HTTP 401)", 1, "run `gh auth login`"),
    ("gh: API rate limit exceeded for user ID 1.", 1, "within the hour"),
    ("error connecting to api.github.com\ncheck your internet connection", 1, "try again in a minute"),
])
def test_a_read_that_fails_is_one_line_that_says_what_to_do(load, world, everywhere, err, rc, told):
    world.answers("", err=err, rc=rc)
    with pytest.raises(load("ship").Fail) as e:
        load("my_prs").search(everywhere)
    assert told in str(e.value) and " ".join(err.split()) in str(e.value) and "\n" not in str(e.value)


def test_a_gh_too_old_for_the_list_says_which_one_is_needed(load, world, everywhere):
    world.answers("", err="unknown flag: --slurp\n\nUsage:  gh api <endpoint> [flags]", rc=1)
    with pytest.raises(load("ship").Fail, match="^your `gh` is too old, 2.50 or newer is needed: see https"):
        load("my_prs").search(everywhere)


def test_one_failed_search_fails_the_list(load, world, everywhere, node):
    world.answers("", CHANGES, err="gh: HTTP 502", rc=1)
    world.answers(page(node()))
    with pytest.raises(load("ship").Fail, match="HTTP 502"):
        load("my_prs").search(everywhere)


def test_an_answer_that_is_no_json_fails(load, world, everywhere):
    world.answers("<html>")
    with pytest.raises(load("ship").Fail, match="try again"):
        load("my_prs").search(everywhere)


def test_a_gh_that_is_not_there_fails(load, world, everywhere, monkeypatch):
    monkeypatch.setenv("SOFTWARE_FACTORY_GH", str(world.tmp / "no-gh"))
    with pytest.raises(load("ship").Fail, match="https://cli.github.com"):
        load("my_prs").search(everywhere)


def test_a_gh_that_hangs_fails(load, world, monkeypatch):
    def hang(cmd, timeout, **_):
        raise subprocess.TimeoutExpired(cmd, timeout)
    monkeypatch.setattr(subprocess, "run", hang)
    with pytest.raises(load("ship").Fail, match="try again"):
        load("ship").read("api", "user")


# Who has to do what next

@pytest.fixture
def act(load, world, pr):
    """act(facts, …): the next action on a PR with these fields, where `facts` holds what differs from the defaults."""
    def next_action(facts=(), reviews=(), comments=(), **fields):
        one = {**pr(**fields), "reviews": list(reviews), "comments": list(comments)}
        return load("my_prs").next_action(one, {**FACTS, **dict(facts)})
    return next_action


WAITS = {"reviewDecision": "REVIEW_REQUIRED", "mergeStateStatus": "BLOCKED"}
OK = {"reviewDecision": "APPROVED"}


@pytest.mark.parametrize("facts, fields, want", [
    ({}, {}, ("you", "could merge now", "merge")),
    ({}, OK, ("you", "could merge now", "merge")),
    ({}, {"mergeable": "CONFLICTING"}, ("agent", "conflicts with main", "")),
    ({}, {"commits": checks(job("test"), job("e2e (4/4)", "FAILURE"))}, ("agent", "red: e2e (4/4)", "")),
    ({}, {"commits": checks(job("test", "ACTION_REQUIRED"))}, ("agent", "red: test (action required)", "")),
    ({}, {"commits": checks(job("test"), job("e2e", "IN_PROGRESS"))}, ("others", "still running: e2e", "")),
    ({}, {"commits": checks(job("test"), status("deploy", "PENDING"))}, ("others", "still running: deploy", "")),
    ({}, {"commits": checks(job("test"), job("deploy", "SKIPPED"), job("size", "NEUTRAL"))},
     ("you", "could merge now", "merge")),
    # Only the newest run of a check counts.
    ({}, {"commits": checks(job("test", at="2026-12-24T10:01:00Z"),
                            job("test", "FAILURE", at="2026-12-24T10:09:00Z"))},
     ("agent", "red: test", "")),
    ({}, {"commits": checks(job("test", "FAILURE", at="2026-12-24T10:01:00Z"),
                            job("test", at="2026-12-24T10:09:00Z"))},
     ("you", "could merge now", "merge")),
    # A check that must run, and the label that starts the checks of a draft.
    ({"must_run": ["build"]}, {}, ("others", "has not run yet: build", "")),
    ({"must_run": ["test"]}, {}, ("you", "could merge now", "merge")),
    (LABEL, {"isDraft": True}, ("agent", "add the label `run-ci`: build has not run", "")),
    (LABEL, {"isDraft": True, "commits": checks(job("lint", "IN_PROGRESS"))},
     ("agent", "add the label `run-ci`: build has not run", "")),
    (LABEL, {"isDraft": True, "labels": {"run-ci"}}, ("others", "has not run yet: build", "")),
    (LABEL, {}, ("others", "has not run yet: build", "")),
    ({}, {"isDraft": True, "mergeStateStatus": "DRAFT"}, ("you", "a finished draft", "draft")),
    # What its text asks is yours to answer, once it is green and no draft any more.
    ({}, {"body": "Asks: in French too?\nAsks: Latin?"}, ("you", 'asks you: "in French too?" and "Latin?"', "")),
    ({}, {"body": "Asks: in French too?", **WAITS}, ("you", 'asks you: "in French too?"', "")),
    ({}, {"body": "Asks: in French too?", "isDraft": True}, ("you", "a finished draft", "draft")),
    ({}, {"body": "Asks: in French too?", "mergeable": "CONFLICTING"}, ("agent", "conflicts with main", "")),
    # One that has to run first. One that only has to land first may land with the same yes.
    ({}, {"after": [{"ref": "hello#3", "live": True}]}, ("others", "lands once hello#3 runs", "")),
    ({}, {"after": [{"ref": "hello#3", "live": True}, {"ref": "app#4", "live": True}]},
     ("others", "lands once hello#3 and app#4 run", "")),
    ({}, {"after": [{"ref": "hello#3", "live": True}], **WAITS}, ("others", "waits for a review", "")),
    ({}, {"after": [{"ref": "hello#3", "live": False}]}, ("you", "could merge now", "merge")),
    # Approvals.
    ({}, {"reviewDecision": "CHANGES_REQUESTED"}, ("agent", "a review asks for changes: make what is missing, then ask for a new look", "")),
    ({}, WAITS, ("others", "waits for a review", "")),
    (OWNERS, {**WAITS, "commits": checks(job("test"), status("owners", "PENDING", "Waiting on the platform team"))},
     ("others", "waits for a review: Waiting on the platform team", "")),
    (OWNERS, {**OK, "commits": checks(job("test"), status("owners", "SUCCESS", "the tool crashed"))},
     ("others", "waits for a review: the tool crashed", "")),
    (OWNERS, {**OK, "labels": {"owners-approved"}}, ("you", "could merge now", "merge")),
    (OWNERS, {"labels": {"owners-approved"}, **WAITS},
     ("others", "waits for a review: owners approved, but GitHub still wants an approval", "")),
    # Checks that only a person can clear.
    (SHOTS, {**OK, "commits": checks(job("test"), status("UI Review", "PENDING", "2 changes"))},
     ("you", "accept the new screenshots: UI Review (2 changes)", "person_checks")),
    (SHOTS, {**WAITS, "commits": checks(job("test"), status("UI Review", "PENDING", "2 changes"))},
     ("you", "accept the new screenshots: UI Review (2 changes); waits for a review", "")),
    (SHOTS, {**OK, "commits": checks(job("test"), job("UI Review", "FAILURE"))},
     ("you", "accept the new screenshots: UI Review", "person_checks")),
    # A step between the approval and the merge.
    (PLAN, {**OK, "commits": checks(status("plan/app", "SUCCESS"))},
     ("you", "approved and green: apply, then merge", "before_merge")),
    (PLAN, {**OK, "commits": checks(status("plan/app", "SUCCESS"), status("apply", "PENDING"),
                                    status("apply: app", "PENDING"))},
     ("you", "approved and green: apply, then merge", "before_merge")),
    (PLAN, {**OK, "commits": checks(status("plan/app", "SUCCESS"), status("apply", "SUCCESS"))},
     ("you", "could merge now", "merge")),
    (PLAN, {**OK, "commits": checks(status("plan/app", "PENDING"))}, ("others", "still running: plan/app", "")),
    (PLAN, {**OK, "commits": checks(job("test"))}, ("you", "could merge now", "merge")),
    (PLAN, {**OK, "commits": checks(status("plan/app", "FAILURE"), status("plan/db", "ERROR"))},
     ("you", "read the failed plan: plan/app, plan/db", "")),
    (PLAN, {**OK, "commits": checks(status("plan/app", "FAILURE"), job("test", "FAILURE"))},
     ("agent", "red: test", "")),
    # Approved, but.
    (PLAN, {**OK, "mergeStateStatus": "UNSTABLE", "commits": checks(status("plan/app", "SUCCESS"), status("apply", "PENDING"))},
     ("you", "approved and green: apply, then merge", "before_merge")),
    ({}, {**OK, "mergeStateStatus": "BLOCKED"}, ("you", "GitHub does not let it merge (blocked): look at its page", "")),
    ({}, {**OK, "mergeStateStatus": "BEHIND"}, ("agent", "GitHub wants the newest main in it first", "")),
    ({}, {**OK, "mergeable": "UNKNOWN", "mergeStateStatus": "UNKNOWN"},
     ("others", "GitHub is still working out whether it can be merged", "")),
])
def test_the_next_action(act, facts, fields, want):
    found = act(facts, **fields)
    assert (found.who, found.action, found.step) == want


@pytest.mark.parametrize("run, newest, want", [
    (8, (None, 9), "still running: test"),
    (8, ("success", 9), "red: test (cancelled)"),   # it has no such check, so nobody ran it
    (8, ("startup_failure", 9), "red: test (cancelled)"),
    (8, ("cancelled", 9), "red: test (cancelled)"),
    (9, ("cancelled", 9), "red: test (cancelled)"),
])
def test_a_cancelled_check_waits_for_the_newer_run_that_replaced_it(act, world, run, newest, want):
    runs = [{"id": newest[1], "name": "ci", "conclusion": newest[0]}, {"id": 7, "name": "ci", "conclusion": "success"}]
    world.answers({"workflow_runs": runs}, f"repos/octocat/hello/actions/runs?head_sha={7:040x}")
    assert act(commits=checks(job("lint"), job("test", "CANCELLED", run=run))).action == want


@pytest.mark.parametrize("state", ["CLEAN", "UNSTABLE"])
def test_a_cancelled_check_that_a_newer_run_repeated_is_gone_though_github_still_counts_it(act, world, state):
    """One push starts the workflow for the branch and for the PR, and the second run cancels the first."""
    world.answers({"workflow_runs": [{"id": 9, "name": "ci", "conclusion": "success"}]}, "actions/runs?head_sha")
    first = job("test", "CANCELLED", run=8)
    first["checkSuite"]["workflowRun"]["event"] = "push"
    assert act(mergeStateStatus=state, commits=checks(first, job("test", run=9))).step == "merge"


def test_no_checks_yet_is_running_for_five_minutes_after_the_push(act):
    def ago(minutes):
        return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - minutes * 60))
    none = {"nodes": [{"commit": {"statusCheckRollup": None}}]}
    assert act(commits=none, pushed=ago(4)).action == "pushed just now, its checks have not started"
    assert act(commits=none, pushed=ago(6)).step == "merge"
    assert act(pushed=ago(1)).step == "merge"


def test_a_thread_is_answered_by_a_reply_by_you_or_by_the_code_that_moved_on(act):
    found = act(reviewThreads=threads(
        thread("please fix", "t1"), thread("Fixed in abc123", "t2"), thread("Done in abc123", "t3"),
        thread("Not acting: it is checked above", "t4"), thread("I put the note in the docs.", "t5", author="octocat"),
        thread("who asks?", "t6", author=None), thread("nit", "t7", isResolved=True),
        thread("this moved", "t8", isOutdated=True)))
    assert (found.who, found.action) == ("agent", "answer 2 review comments: [1](t1) [2](t6)")


def test_a_person_who_wrote_below_the_code_is_answered_by_name(act):
    """hubot approved later and mona2 was answered. A bot, a tool, an empty review and you wait for nothing."""
    found = act(
        {"no_reply": ["planner"]},
        reviews=[review(person("mona"), "the cap is per user, not global"), review(person("hubot"), "rename this"),
                 review(person("hubot"), "lgtm", "APPROVED", "2026-12-24T12:00:00Z"), review(bot("helper"), "summary"),
                 review(person("mona3"), "address the findings", "CHANGES_REQUESTED"), review(person("mona4"), "  ")],
        comments=[comment(person("mona2"), "per user?"), comment(person("planner"), "Ran the plan for `app`"),
                  comment(bot("coverage"), "80%"),
                  comment(person("octocat"), "Fixed in abc123 @mona2", "2026-12-24T12:00:00Z"),
                  comment(person("octocat"), "@mona3 thanks, both fixed", "2026-12-24T12:00:00Z"),
                  comment(person("octocat"), "Not acting: @mona said so before", "2026-12-24T10:00:00Z")])
    assert (found.who, found.action) == ("agent", "answer what @mona and @mona3 wrote on it")


def test_what_an_approval_says_beside_its_yes(load, pr):
    assert load("ship").approval_notes(pr(reviews=[
        review(person("mona"), "LGTM. The only ask:\nno autofocus | please", "APPROVED"),
        review(person("mona4"), "a" * 121, "APPROVED"),
        review(person("mona2"), "Lgtm!", "APPROVED"),
        review(person("mona3"), "rename x", "APPROVED"), review(bot("helper"), "Risk: low", "APPROVED")],
        comments=[comment(person("octocat"), "Fixed in abc123 @mona3", "2026-12-24T12:00:00Z")])
    ) == ['@mona: "LGTM. The only ask: no autofocus / please"', f'@mona4: "{"a" * 119}…"']


def test_who_asked_for_changes_looks_again_once_all_is_answered(act):
    found = act(reviewDecision="CHANGES_REQUESTED", reviews=[
        review(person("mona"), "rename x", "CHANGES_REQUESTED"), review(person("hubot"), "", "CHANGES_REQUESTED"),
        review(person("hubot"), "", "APPROVED", "2026-12-24T12:00:00Z"), review(bot("helper"), "", "CHANGES_REQUESTED")],
        comments=[comment(person("octocat"), "Fixed in abc123 @mona", "2026-12-24T12:00:00Z")])
    assert (found.who, found.action) == ("others", "waits for @mona to look again")


def test_an_answered_thread_that_is_still_open_holds_back_the_merge(act):
    found = act(reviewThreads=threads(
        thread("Fixed in abc123, see app?tab=2", "t1"), thread("I renamed it.", "t2", author="octocat"),
        thread("which loop?", "t3", author="octocat"), thread("nit", "t4", isResolved=True)))
    assert (found.who, found.action) == ("agent", "finish and close 2 review threads: [1](t1) [2](t2)")


def test_a_question_to_the_reviewer_waits_for_them(act):
    found = act(reviewThreads=threads(thread("Do you mean the outer loop?", "t1", author="octocat")))
    assert (found.who, found.action) == ("others", "waits for an answer in 1 review thread: [1](t1)")


@pytest.mark.parametrize("permission, who", [("READ", "others"), ("TRIAGE", "others"), ("WRITE", "you")])
def test_who_may_not_merge_in_a_repo_is_not_asked_to(act, node, permission, who):
    repo = {**node()["baseRepository"], "viewerPermission": permission}
    assert act(baseRepository=repo).who == who


def test_a_workflow_that_is_in_no_list_of_checks_is_not_green(act):
    found = act(mergeStateStatus="UNSTABLE", commits=checks(job("docs")))
    assert (found.who, found.step) == ("you", "") and "may wait for an approval" in found.action


# Your own review of the code

def patch(path, *lines, at=1):
    return "\n".join([f"diff --git a/{path} b/{path}", f"--- a/{path}", f"+++ b/{path}", f"@@ -{at} +{at} @@",
                      f" context {at}", *lines, ""])


@pytest.fixture
def reviewed(world):
    """reviewed("20261224-100000", diff): a finished review of hello#7 that read `sha`."""
    def write(start, diff="", sha="old", repo="hello", finished=True):
        folder = world.tmp / "runs" / f"{repo}-pr7-{start}"
        folder.mkdir(parents=True)
        about = {"url": f"https://github.com/octocat/{repo}/pull/7", "headRefOid": sha}
        (folder / "pr.json").write_text(json.dumps(about))
        (folder / "diff.patch").write_text(diff)
        if finished:
            (folder / "final.md").touch()
    return write


AGAIN = "changed after its review: review it again"


def test_code_that_changed_since_its_review_is_reviewed_again(act, world, reviewed):
    """A removed SQL comment is a `---` line. The rebase, the test and the docs are no change of the code."""
    reviewed("20261224-100000", patch("q.sql", "--- one") + patch("a.py", "+x = 1") + patch("test_a.py", "+old")
             + patch("a.md", "+old"))
    world.answers(patch("q.sql", "--- two") + patch("a.py", "+x = 1", at=90) + patch("test_a.py", "+new"), "pr diff")
    assert act({"review": "each"}, **OK)[:2] == ("agent", f"{AGAIN} (q.sql)")
    assert act({"review": "big"}, **OK, big=True).action == f"{AGAIN} (q.sql)"
    assert act({"review": "big"}, **OK).step == "merge"   # nobody asks for a review of so few lines
    assert act({"review": "off"}, **OK).step == "merge"
    assert act({"review": "each"}, **WAITS).action == "waits for a review"   # not while it still waits for people


def test_a_rebase_needs_no_new_review(act, world, reviewed):
    reviewed("20261224-100000", patch("a.py", "+x = 1"))
    reviewed("20261224-110000", patch("a.py", "+x = 2"), finished=False)
    reviewed("20261224-120000", patch("a.py", "+x = 3"), repo="notes")
    world.answers(patch("a.py", "+x = 1", at=90), "pr diff")
    assert act({"review": "each"}, **OK).step == "merge"


def test_the_newest_finished_review_counts(act, world, reviewed):
    reviewed("20261224-100000", patch("a.py", "+x = 1"))
    reviewed("20261224-110000", patch("a.py", "+x = 2"))
    world.answers(patch("a.py", "+x = 1"), "pr diff")
    assert act({"review": "each"}, **OK).action == f"{AGAIN} (a.py)"


def test_a_diff_too_large_for_github_to_show_counts_as_changed(act, world, reviewed):
    reviewed("20261224-100000", patch("a.py", "+x = 1"))
    world.answers("", "pr diff", rc=1, err="could not find pull request diff: HTTP 406: Sorry, the diff exceeded the "
                                           "maximum number of files (300).")
    assert act({"review": "each"}, **OK).action == f"{AGAIN} (a.py)"


@pytest.mark.parametrize("how, fields, want", [
    ("off", {"big": True}, False), ("big", {}, False), ("big", {"big": True}, True), ("each", {}, True),
    ("each", {"paths": ["a.md", "tests/a.py"]}, False), ("each", {"paths": ["a.md", "uv.lock"]}, True),
    ("each", {"paths": None}, True), ("big", {"big": True, "paths": ["fixtures/a.json"]}, False),
])
def test_no_review_when_the_repo_asks_for_one(load, world, pr, how, fields, want):
    assert load("tools").no_review(pr(**fields), {**FACTS, "review": how}) is want


def test_a_review_of_the_present_code_is_a_review_and_an_older_one_is_not(load, world, pr, reviewed):
    tools, each = load("tools"), {**FACTS, "review": "each"}
    world.answers(patch("a.py", "+x = 2"), "pr diff")
    reviewed("20261224-100000", patch("a.py", "+x = 1"))
    assert tools.no_review(pr(), each)
    reviewed("20261224-110000", sha=pr()["headRefOid"])
    assert not tools.no_review(pr(), each)
