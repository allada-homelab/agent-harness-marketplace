"""The part `github-issues`, run as the core runs it: its reader asks `gh`, here a small GitHub of our own, and is done
in one round. The answers have the form in which GitHub gave them on 2026-12-25."""
import json
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

PART = Path(__file__).resolve().parent.parent / "parts" / "github-issues"
TOML = tomllib.loads((PART / "part.toml").read_text())
WORDS = {p.stem: p.read_text() for p in (PART / "words").glob("*.md")}
WRITES = r"gh issue (?!list|view|status)\w+|--method (?!GET)\w+"
ASKED = "is:issue is:open archived:false "
NOBODYS = "no:assignee (-is:public OR author:@me)"
OCTO, MONA = {"__typename": "User", "login": "octocat"}, {"__typename": "User", "login": "mona"}
HUBOT = {"__typename": "Bot", "login": "hubot"}
ME, OTHER, APP = {"isViewer": True}, {"isViewer": False}, {}   # who an issue is assigned to
GH = """#!{python}
import json, re, sys
from pathlib import Path
here = Path(__file__).parent
ask = json.load(sys.stdin)
with open(here / "asked.jsonl", "a") as f: f.write(json.dumps(ask) + "\\n")
github = json.loads((here / "github.json").read_text())
if "prints" in github:
    out, err, code = github["prints"]
    sys.stdout.write(out); sys.stderr.write(err); sys.exit(code)
data, errors = {}, []
def missing(alias, kind, said):
    data[alias] = None; errors.append({"type": kind, "path": [alias], "message": said})
for alias, owner in re.findall(r'(\\w+):repositoryOwner\\(login:"([^"]+)"', ask["query"]):
    data[alias] = None if owner in github["gone"] else {"login": owner}
for alias, owner, name, n in re.findall(
        r'(\\w+):repository\\(owner:"([^"]+)",name:"([^"]+)"\\){(?:it:issueOrPullRequest\\(number:(\\d+))?',
        ask["query"]):
    repo = f"{owner}/{name}"
    if repo in github["gone"]:
        missing(alias, "NOT_FOUND", f"Could not resolve to a Repository with the name '{repo}'.")
    elif repo in github["hidden"]: missing(alias, "FORBIDDEN", "Resource protected by organization SAML enforcement.")
    elif n: data[alias] = {"it": github["issues"][f"{repo}#{n}"]}
    else:
        name = github["renamed"].get(repo, repo)
        data[alias] = {"nameWithOwner": name, "hasIssuesEnabled": repo not in github["off"]}
if "found:search(" in ask["query"]:
    start = int(ask["variables"]["after"] or 0); end = start + 100
    data["others"] = {"issueCount": github["others"]}
    data["found"] = {"issueCount": github["total"] or len(github["listed"]), "nodes": github["listed"][start:end],
                     "pageInfo": {"hasNextPage": end < len(github["listed"]), "endCursor": str(end)}}
print(json.dumps({"data": data, **({"errors": errors} if errors else {})}))
if errors: sys.stderr.write("gh: " + errors[0]["message"]); sys.exit(1)
"""


def ref(number, state="OPEN", reason=None, status=None, repo="octocat/hello", in_org=False, may="ADMIN",
        archived=False):
    """What every issue says, also one that only blocks another."""
    return {"number": number, "state": state, "stateReason": reason, "status": status and {"name": status},
            "repository": {"nameWithOwner": repo, "isArchived": archived, "isInOrganization": in_org,
                           "viewerPermission": may}}


def issue(number, author=OCTO, tie="OWNER", assigned=(), blocked_by=(), subs=(), hidden=0, hidden_subs=0, fields=(),
          notes=(), prs=(), milestone=None, body="", **its):
    """An open issue that the user wrote in a repo of their own, with nobody assigned and nothing else said about it."""
    one = ref(number, **its)
    return {**one, "title": f"Title of {number}", "url": f"https://github.com/octocat/hello/issues/{number}",
            "body": body, "author": author, "viewerDidAuthor": author == OCTO, "authorAssociation": tie,
            "milestone": milestone, "assignedActors": {"nodes": list(assigned)},
            "blockedBy": {"nodes": list(blocked_by)}, "subIssues": {"nodes": list(subs)},
            "issueDependenciesSummary": {"blockedBy": sum(b["state"] == "OPEN" for b in blocked_by) + hidden},
            "subIssuesSummary": {"total": len(subs) + hidden_subs,
                                 "completed": sum(s["state"] != "OPEN" for s in subs)},
            "issueFieldValues": {"nodes": [{"value": v, "field": {"name": n}} if n else {} for n, v in fields]},
            "closedByPullRequestsReferences": {"nodes": [{"url": url} for url in prs]},
            "comments": {"nodes": [{"viewerDidAuthor": mine, "body": body} for mine, body in notes]}}


@pytest.fixture
def github(tmp_path):
    """github(issue(…), …): what the reader says when a search finds these. `asked()`: each question so far."""
    (tmp_path / "gh").write_text(GH.replace("{python}", sys.executable))
    (tmp_path / "gh").chmod(0o755)

    def read(*listed, repos=("octocat/*",), known=(), path=tmp_path, **more):
        (tmp_path / "github.json").write_text(json.dumps({
            "listed": listed, "total": None, "others": 0, "gone": [], "hidden": [], "off": [], "renamed": {},
            "issues": {}, **more}))
        ask = {"contract": 1, "now": 1798127000, "settings": {}, "me": {"github": "octocat"}, "repos": list(repos),
               "known": list(known), "prs": [], "keep": {}, "answers": []}
        done = subprocess.run([sys.executable, *TOML["read"]["run"][1:]], cwd=PART, input=json.dumps(ask), text=True,
                              capture_output=True, env={"PATH": str(path)}, timeout=30)
        assert (done.returncode, done.stderr) == (0, "")
        return json.loads(done.stdout)
    read.asked = lambda: [json.loads(line) for line in (tmp_path / "asked.jsonl").read_text().splitlines()]
    read.path = tmp_path
    return read


def searches(asked):
    """{name: the words of that search} in one question."""
    return {name: json.loads(words) for name, words in
            re.findall(r'(\w+):search\(type:ISSUE_ADVANCED,query:("(?:[^"\\]|\\.)*")', asked["query"])}


def keys(out):
    return [one["key"] for one in out["items"]]


# Which issues

@pytest.mark.parametrize("repos, search", [
    (["octocat/*", "example/hello"], "(((org:octocat OR repo:example/hello) assignee:@me) OR "
                                     f"((org:octocat OR repo:example/hello) {NOBODYS}))"),
    ([], f"((assignee:@me) OR (user:@me {NOBODYS}))"),
    (["octocat/*", "*/*"], f"((assignee:@me) OR (user:@me {NOBODYS}))")])
def test_one_question_finds_the_users_issues_and_nobodys_but_no_strangers_in_a_public_repo(github, repos, search):
    out = github(issue(12), issue(13), repos=repos)
    (asked,) = github.asked()
    assert searches(asked)["found"] == ASKED + search
    assert (keys(out), out["whole"], out["said"]) == (["octocat/hello#12", "octocat/hello#13"], True, "2 open")


def test_what_strangers_wrote_in_public_repos_is_only_counted(github):
    out = github(issue(12), others=312)
    assert out["said"] == "1 open; not listed: 312 that others wrote in public repos"
    assert searches(github.asked()[0])["others"] == f"{ASKED}(org:octocat) no:assignee is:public -author:@me"


def test_a_pattern_for_the_start_of_a_name_takes_only_what_fits_it(github):
    out = github(issue(12), issue(3, repo="octocat/notes"), repos=["Octocat/he*"])
    assert (keys(out), out["said"]) == (["octocat/hello#12"], "1 open")


def test_a_long_list_is_read_page_by_page(github):
    out = github(*(issue(n) for n in range(250)))
    assert (len(out["items"]), out["whole"]) == (250, True)
    assert [asked["variables"]["after"] for asked in github.asked()] == [None, "100", "200"]


def test_when_a_search_gives_less_than_there_is_the_list_is_not_whole(github):
    out = github(*(issue(n) for n in range(1000)), total=1340)
    assert (len(out["items"]), out["whole"], out["said"]) == (1000, False, "1000 open; only 1000 of 1340 could be read")


def test_a_known_issue_is_read_by_its_key_whatever_became_of_it(github):
    more = {"octocat/hello#2": issue(2, state="CLOSED", reason="COMPLETED"), "octocat/hello#7": {},
            "mona/notes#3": issue(3, MONA, repo="mona/notes", assigned=[OTHER]),
            "octocat/old#4": issue(4, repo="octocat/old", archived=True)}
    out = github(issue(12), issues=more, gone=["octocat/gone"], hidden=["example/secret"],
                 known=["octocat/hello#12", *more, "octocat/hello#2", "octocat/gone#5", "example/secret#6"])
    assert keys(out) == ["octocat/hello#12", "octocat/hello#2", "mona/notes#3"], "no pull request, nothing archived"
    assert (out["whole"], out["said"]) == (True, "1 open")
    _, second = github.asked()
    assert re.findall(r"number:(\d+)", second["query"]) == ["2", "7", "3", "4", "5", "6"]


# What an item says

def one(out):
    (item,) = out["items"]
    return item


def test_an_item_with_all_there_is_to_say(github):
    pr = "https://github.com/octocat/hello/pull/7"
    full = issue(12, status="In progress", assigned=[OTHER, ME], prs=[pr], blocked_by=[ref(9)],
                 notes=[(True, "**Factory brief** octocat/hello#12 Picked: A (2026-12-24)\r\nmore")],
                 fields=[("Priority", "High"), ("Target date", "2026-12-31"), ("Effort", "Low"), (None, None)],
                 milestone={"title": "v2", "dueOn": "2026-12-28T00:00:00Z"})
    assert one(github(full)) == {
        "key": "octocat/hello#12", "title": "Title of 12", "url": "https://github.com/octocat/hello/issues/12",
        "state": "started", "word": "In progress", "by": {"name": "octocat", "trusted": True}, "repo": "octocat/hello",
        "mine": True, "marks": ["groomed", "picked"], "needs": [{"key": "octocat/hello#9", "state": "open"}],
        "prs": [pr], "priority": 2, "due": "2026-12-31", "group": {"name": "v2", "ends": "2026-12-28"}}


def test_what_an_issue_does_not_say_is_left_out(github):
    bare = one(github(issue(12, fields=[("Priority", "Someday")])))
    assert set(bare) == {"key", "title", "url", "state", "word", "by", "repo", "marks", "needs", "prs"}
    assert (bare["marks"], bare["needs"], bare["prs"]) == ([], [], [])


@pytest.mark.parametrize("state, reason, status, says", [
    ("OPEN", None, None, ("open", "Open")), ("OPEN", "REOPENED", "Backlog", ("open", "Backlog")),
    ("OPEN", None, "Todo", ("open", "Todo")), ("OPEN", None, "In progress", ("started", "In progress")),
    ("OPEN", None, "In review", ("started", "In review")), ("CLOSED", "COMPLETED", "Done", ("done", "Done")),
    ("CLOSED", None, None, ("done", "Closed")), ("CLOSED", "NOT_PLANNED", "Not planned", ("dropped", "Not planned")),
    ("CLOSED", "DUPLICATE", None, ("dropped", "Closed"))])
def test_the_state_and_githubs_own_word_for_it(github, state, reason, status, says):
    got = one(github(issue(12, state=state, reason=reason, status=status)))
    assert (got["state"], got["word"]) == says


@pytest.mark.parametrize("assigned, mine", [([], None), ([ME], True), ([OTHER], False), ([OTHER, ME], True),
                                            ([APP], False)])
def test_whose_an_issue_is(github, assigned, mine):
    assert one(github(issue(12, assigned=assigned))).get("mine") == mine


@pytest.mark.parametrize("trusted, author, tie, its", [
    (True, OCTO, "OWNER", {}), (True, OCTO, "MEMBER", {"in_org": True, "may": "WRITE"}),
    (False, OCTO, "MEMBER", {"in_org": True, "may": "READ"}), (False, OCTO, "NONE", {"may": "READ"}),
    (True, MONA, "OWNER", {}), (True, MONA, "COLLABORATOR", {}), (False, MONA, "CONTRIBUTOR", {}),
    (False, MONA, "NONE", {}), (False, MONA, "MEMBER", {"in_org": True}),
    (False, MONA, "COLLABORATOR", {"in_org": True}),
    (False, HUBOT, "COLLABORATOR", {}), (False, None, "NONE", {})])
def test_trusted_is_only_who_surely_may_push(github, trusted, author, tie, its):
    name = author["login"] if author else "ghost"
    assert one(github(issue(12, author, tie, **its)))["by"] == {"name": name, "trusted": trusted}


def test_blockers_and_sub_issues_come_first_in_other_repos_too(github):
    got = one(github(issue(12, blocked_by=[ref(9), ref(3, "CLOSED", "COMPLETED", repo="octocat/notes")],
                           subs=[ref(13, status="In review"), ref(14, "CLOSED", "NOT_PLANNED")])))
    assert got["needs"] == [
        {"key": "octocat/hello#9", "state": "open"}, {"key": "octocat/notes#3", "state": "done"},
        {"key": "octocat/hello#13", "state": "started", "sub": True},
        {"key": "octocat/hello#14", "state": "dropped", "sub": True}]


def test_a_sub_issue_that_blocks_it_too_is_a_blocker(github):
    got = one(github(issue(12, blocked_by=[ref(9)], subs=[ref(9)])))
    assert got["needs"] == [{"key": "octocat/hello#9", "state": "open"}]


@pytest.mark.parametrize("unseen, sub", [({"hidden": 2}, {}), ({"hidden_subs": 2}, {"sub": True})])
def test_what_the_user_may_not_see_holds_the_issue_up_all_the_same(github, unseen, sub):
    got = one(github(issue(12, blocked_by=[ref(9)], **unseen)))
    assert got["needs"][1:] == [{"key": "2 that GitHub does not show you", "state": "unknown", **sub}]


@pytest.mark.parametrize("line", [
    "Requires: #9", "- Requires: P1.02 #9", "* **Depends on:** #9", "**Blocked by**: octocat/hello#9",
    "2. requires: #9", "- [ ] blocked by: #9"])
def test_what_has_to_come_first_may_stand_in_its_text(github, line):
    (got, _) = github(issue(12, MONA, body=f"Says hello.\r\n\r\n{line}\r\nBye #3"), issue(9))["items"]
    assert got["needs"] == [{"key": "octocat/hello#9", "state": "open"}]


@pytest.mark.parametrize("line", [
    "It says: Requires: #9", "> Requires: #9", "`Requires:` #9", "- [x] Requires: #9", "Requires: notes#9",
    "Requires: a key", "Related: #9", "Requires: #12"])
def test_any_other_line_holds_nothing_up(github, line):
    assert one(github(issue(12, body=line)))["needs"] == []


def test_one_that_is_not_on_the_list_is_asked_about(github):
    there = {"octocat/hello#3": ref(3, "CLOSED", "COMPLETED"), "octocat/notes#4": ref(4, repo="octocat/notes"),
             "octocat/hello#7": {"number": 7, "state": "MERGED", "repository": {"nameWithOwner": "octocat/hello"}},
             "octocat/hello#8": None}
    got = one(github(issue(12, body="Requires: #3, octocat/notes#4, #7\nRequires: #8"), issues=there))
    assert got["needs"] == [
        {"key": "octocat/hello#3", "state": "done"}, {"key": "octocat/notes#4", "state": "open"},
        {"key": "octocat/hello#7", "state": "done"}, {"key": "octocat/hello#8", "state": "unknown"}]


def test_a_blocker_that_the_text_names_too_stands_there_once(github):
    got = one(github(issue(12, body="Requires: #9, #3", blocked_by=[ref(9)], subs=[ref(3)]),
                     issues={"octocat/hello#9": ref(9), "octocat/hello#3": ref(3)}))
    assert got["needs"] == [{"key": "octocat/hello#9", "state": "open"}, {"key": "octocat/hello#3", "state": "open"}]


ASKS = re.search(r"`(\*\*Factory status\*\* \S+ asks)`", WORDS["note"])[1]   # as a session is told to write it


@pytest.mark.parametrize("notes, marks", [
    ([(True, "**Factory brief** octocat/hello#12\nRecommended: A")], ["groomed"]),
    ([(True, "**Factory brief** octocat/hello#12 Picked: B (2026-12-24)\n"), (True, "**Factory status**\nstage 3")],
     ["groomed", "picked"]),
    ([(True, f"{ASKS}\nWhich label?")], ["asks"]), ([(True, "**Factory status**\nnothing asks")], []),
    ([(False, "**Factory brief** octocat/hello#12 Picked: B (2026-12-24)"), (False, ASKS)], []),
    ([(True, f"> {ASKS}"), (True, "Picked: B")], [])])
def test_the_marks_are_read_off_the_factorys_own_notes_and_nobody_elses(github, notes, marks):
    assert one(github(issue(12, notes=notes)))["marks"] == marks


# What it can't read is an error, never a shorter list

GONE = {"errors": [{"message": "Field 'status' doesn't exist on type 'Issue'"}]}


@pytest.mark.parametrize("out, err, code, told", [
    ("", "To get started with GitHub CLI, please run:  gh auth login\n", 4, "run `gh auth login`"),
    ('{"message": "Bad credentials"}', "gh: Bad credentials (HTTP 401)", 1, "run `gh auth login`"),
    ("<html>Unicorn!</html>", "gh: HTTP 502", 1, 'GitHub said "gh: HTTP 502": it is read again in a few minutes'),
    ('{"errors": [{"type": "RATE_LIMIT", "message": "API rate limit already exceeded for user ID 1."}]}', "", 1,
     "it lets you read again within the hour"),
    (json.dumps(GONE), "", 1, "update the plugin"), ('{"data": {"found": null}}', "", 0, "can't read")])
def test_an_answer_that_is_none_is_an_error_that_says_what_to_do(github, out, err, code, told):
    said = github(prints=[out, err, code])
    assert list(said) == ["error"] and told in said["error"] and "\n" not in said["error"]


@pytest.mark.parametrize("repos, github_has, told", [
    (["octocat/hello", "octocat/gone"], {"gone": ["octocat/gone"]}, "'octocat/gone'.\": mend that name under [groups]"),
    (["example/hello"], {"hidden": ["example/hello"]}, "protected by organization SAML enforcement"),
    (["nobody/*"], {"gone": ["nobody"]}, "GitHub knows no nobody: mend that name under [groups]"),
    (["octocat/hello"], {"renamed": {"octocat/hello": "octocat/hi"}}, "octocat/hello is called octocat/hi now"),
    ([f"owner{n}/*" for n in range(16)], {}, "patterns for 16 owners, and GitHub searches 15 at most")])
def test_a_repo_that_a_search_would_leave_out_in_silence_is_an_error(github, repos, github_has, told):
    assert told in github(issue(12), repos=repos, **github_has)["error"]


def test_a_repo_with_its_issues_switched_off_is_named_and_the_others_are_read(github):
    out = github(issue(12), repos=["octocat/hello", "octocat/fork"], off=["octocat/fork"])
    assert (keys(out), out["said"]) == (["octocat/hello#12"], "1 open; issues are switched off in octocat/fork")


def test_without_gh_it_says_where_to_get_it(github, tmp_path):
    assert "https://cli.github.com" in github(path=tmp_path / "nothing-here")["error"]


# part.toml, the core, and the words

def test_an_issue_is_known_by_its_whole_key():
    assert [bool(re.fullmatch(TOML["read"]["key"], w)) for w in ("octocat/hello#12", "hello#12", "#12", "EX-12")] == [
        True, False, False, False]


def test_the_core_takes_all_of_it_and_a_pull_request_finishes_it_with_githubs_own_line(github, load, monkeypatch):
    parts = load("parts")
    monkeypatch.setenv("PATH", str(github.path), prepend=os.pathsep)
    github(issue(12, assigned=[ME], hidden=1, milestone={"title": "v2", "dueOn": None}))
    got = parts.step(parts.Part("github-issues", PART, TOML, {}), {"repos": ["octocat/*"], "known": []})
    assert (got["left_out"], got["items"][0]["closes"]) == ({}, "Closes {key}")
    assert got["items"][0]["group"] == {"name": "v2"}


def test_only_words_for_steps_of_the_main_session_write():
    assert {step for step, text in WORDS.items() if re.search(WRITES, text)} == {"note", "file", "close"}
