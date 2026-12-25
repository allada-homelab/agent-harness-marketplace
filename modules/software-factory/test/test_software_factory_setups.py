"""Three whole set-ups through bin/software-factory: a company, one person at home, and a stranger with nothing set up.

They test what a user types and reads, never how a script asks GitHub: the `gh` here understands the question."""
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from itertools import takewhile

import pytest

GITHUB = r'''#!{python}
import json, re, sys
from pathlib import Path
here, args = Path(__file__).parent, sys.argv[1:]
stdin = "" if sys.stdin.isatty() else sys.stdin.read()
asked = " ".join(args) + stdin
with open(here / "asked.jsonl", "a") as f:
    f.write(json.dumps(asked) + "\n")
hub = json.loads((here / "github.json").read_text())
OWNERS = ("octocat", "example")
TEXT = r'"(?:\\.|[^"\\])*"'

def end(out="", err="", rc=0):
    sys.stdout.write(out if isinstance(out, str) else json.dumps(out))
    sys.stderr.write(err)
    sys.exit(rc)

if hub["fails"] and hub["fails"].pop("when") in asked:
    end(**hub["fails"])
if args[:2] == ["auth", "status"]:
    end("github.com\n  ✓ Logged in to github.com account octocat (keyring)\n  - Active account: true\n")
if args[:2] == ["api", "user"]:
    end("octocat\n" if {"-q", "--jq"} & set(args) else {"login": "octocat"})
for arg in args:
    if m := re.fullmatch(r"/?(?:users|orgs)/([\w-]+)", arg):
        end({"login": m[1]}) if m[1] in OWNERS else end({"message": "Not Found"}, "gh: Not Found (HTTP 404)\n", 1)
if args[:2] == ["repo", "view"]:
    end({"mergeCommitAllowed": True})
if args[:2] != ["api", "graphql"]:
    end(err="the fake gh does not know: " + asked, rc=97)

if "--input" in args:
    sent = json.loads(stdin)
    given = {"query": sent["query"], **sent.get("variables", {})}
else:
    given = dict(a.split("=", 1) for flag, a in zip(args, args[1:]) if flag in ("-f", "-F", "--field", "--raw-field"))
    given = {k: stdin if v == "@-" else v for k, v in given.items()}
question = given.pop("query")
for name, value in given.items():
    question = re.sub(rf"\${name}\b", lambda _: json.dumps(value), question)

def search(words):
    where = [w.partition(":")[2].lower() for w in words.split() if w.startswith(("org:", "user:", "repo:"))]
    def found(pr):
        repo = pr["baseRepository"]["nameWithOwner"].lower()
        return ((pr["state"] == "OPEN" or "is:open" not in words)
                and (not where or repo in where or repo.split("/")[0] in where))
    nodes = list(filter(found, hub["pulls"]))
    return {"issueCount": len(nodes), "pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": nodes}

def pull(url):
    return next((pr for pr in hub["pulls"] if pr["url"] == url), None)

FIELDS = "search|resource|repository|pullRequest|viewer|repositoryOwner|user|organization"
data, repo = {}, {}
for m in re.finditer(rf'(?:(\w+)\s*:\s*)?\b({FIELDS})\s*(?:\(((?:{TEXT}|[^()"])*)\))?\s*{{', question):
    name, field = m[1] or m[2], m[2]
    words = {k: json.loads(v) for k, v in re.findall(rf"(\w+)\s*:\s*({TEXT}|\d+)", m[3] or "")}
    if field == "search":
        data[name] = search(words["query"])
    elif field == "resource":
        data[name] = pull(words["url"])
    elif field == "repository":
        path, repo = f"{words['owner']}/{words['name']}", {}
        data[name] = repo
    elif field == "pullRequest":
        repo[name] = pull(f"https://github.com/{path}/pull/{words['number']}")
    else:
        login = words.get("login", "octocat")
        data[name] = {"login": login, "repositories": {"totalCount": 3}} if login in OWNERS else None
page = {"data": data}
end([page] if "--slurp" in args else page)
'''
PR_FLOW = """#!/bin/sh
echo "$@" >> "$0.log"
[ "$*" = "watch --help" ] && echo "usage: pr-flow watch [--into BRANCH]" || exit 97
"""
WRITES = r"\bmutation\b|--method|-X |^pr (?!checks|view|diff|list)|^repo (?!view)"


@pytest.fixture
def github(world, monkeypatch):
    """`github(*pulls)`: from now on GitHub holds these pull requests. `fails=…`: and gh answers so when a question
    holds its `when`. At the end: nothing was written there, and nothing landed."""
    world.gh.write_text(GITHUB.replace("{python}", sys.executable, 1))
    pr_flow = world.gh.with_name("pr-flow")
    pr_flow.write_text(PR_FLOW)
    pr_flow.chmod(0o755)
    monkeypatch.setenv("PATH", f"{world.gh.parent}:/usr/bin:/bin")

    def holds(*pulls, fails=None):
        now = {"pulls": pulls, "fails": fails and {"when": "", **fails}}
        (world.gh.parent / "github.json").write_text(json.dumps(now))
    holds()
    yield holds
    assert not [question for question in world.asked() if re.search(WRITES, question)]
    log = world.gh.with_name("pr-flow.log")
    assert not log.exists() or set(log.read_text().splitlines()) == {"watch --help"}


def ago(hours):
    return (datetime.now(timezone.utc) - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")


def check_run(name, end):
    """One check. `end`: how it ended, None while it runs, or (state, text) for the kind that carries a text."""
    if isinstance(end, tuple):
        return {"__typename": "StatusContext", "context": name, "state": end[0], "description": end[1]}
    return {"__typename": "CheckRun", "name": name, "status": "COMPLETED" if end else "IN_PROGRESS", "conclusion": end,
            "startedAt": ago(2.5), "detailsUrl": "", "checkSuite": {"workflowRun": None}}


def said(who, text, **more):
    return {"author": {"__typename": "User", "login": who}, "body": text, **more}


@pytest.fixture
def pull(node):
    """pull("octocat/hello#7", labels=["ok"]): what GitHub gives for a pull request that is green, was pushed 3 hours
    ago and adds 15 lines."""
    def make(name, title="Say hello", hours=3, by="Octo Cat", files={"src/hello.py": 15}, labels=(), session=None,
             checks={"test": "SUCCESS"}, below=None, deploys=None, approvals=(), comments=(), later=(), **over):
        """`files`: how many lines it adds to each. `below`: the pull request whose commits are among its own.
        `approvals`, `comments`: (login, text). `later`: (author, title) of the commits after its first."""
        repo, number = name.split("#")
        pr = node(int(number), repo, title=title, createdAt=ago(hours), additions=sum(files.values()),
                  deletions=0, **over)
        pr["body"] = f"What and why.\n\nhttps://claude.ai/code/{session}" if session else "What and why."
        pr["baseRepository"]["marker"] = deploys and {"text": deploys}
        pr["labels"]["nodes"] = [{"name": label} for label in labels]
        pr["files"] = {"totalCount": len(files), "nodes": [
            {"path": path, "additions": lines, "deletions": 0} for path, lines in files.items()]}
        found = [check_run(*one) for one in checks.items()]
        rollup = {"contexts": {"pageInfo": {"hasNextPage": False}, "nodes": found}} if found else None
        pr["commits"]["nodes"] = [{"commit": {"statusCheckRollup": rollup}}]
        pr["reviews"]["nodes"] = [said(*one, state="APPROVED", submittedAt=ago(1)) for one in approvals]
        pr["comments"]["nodes"] = [said(*one, createdAt=ago(1)) for one in comments]

        own = [{"commit": {"oid": f"{number}{i:02}".zfill(40), "committedDate": ago(hours), "messageHeadline": line,
                           "author": {"name": who}, "parents": {"totalCount": 2 if line.startswith("Merge ") else 1}}}
               for i, (who, line) in enumerate([(by, title), *later])]
        pr["headRefOid"] = own[-1]["commit"]["oid"]
        pr["history"]["nodes"] = [*(below["history"]["nodes"] if below else ()), *own]
        pr["first"]["nodes"] = pr["history"]["nodes"][:1]
        return pr
    return make


def listed(world, *args):
    """`software-factory list`: what it prints, and the rows it saves for `yes`."""
    done = world.run("list", *args)
    assert done.returncode == 0, done.stderr
    number = re.fullmatch(r"list (\d+) saved", done.stdout.splitlines()[-1])[1]
    return done.stdout, json.loads((world.state / "lists" / f"{number}.json").read_text())["rows"]


def agreed(world, *what, said="merge them"):
    """`software-factory yes`: what it prints."""
    done = world.run("yes", *what, "--said", said)
    assert done.returncode == 0, done.stderr
    return done.stdout


def settings(world, *repo):
    """`software-factory settings`: what it prints."""
    done = world.run("settings", *repo)
    assert done.returncode == 0, done.stderr
    return done.stdout


def check(world):
    """`software-factory check`: what is well, and what is not. It exits 1 only for the second."""
    done = world.run("check")
    lines = [line.partition(" ")[::2] for line in done.stdout.splitlines()]
    well, wrong = ("\n".join(text.strip() for mark, text in lines if mark == this) for this in ("ok", "!"))
    assert {mark for mark, _ in lines} <= {"ok", "!"} and done.returncode == bool(wrong), done.stdout + done.stderr
    return well, wrong


def refused(world, *args):
    """A command that can't do its work: the one line it says."""
    done = world.run(*args)
    assert done.returncode == 1 and not done.stdout and len(done.stderr.splitlines()) == 1, done.stdout + done.stderr
    return done.stderr


def saved(rows, key):
    """{name: what the list saved under `key`} of every pull request. "section" is that of its row."""
    return {pr["ref"]: {**row, **pr}[key] for row in rows for pr in row["prs"]}


def to_know(text):
    """{name: the last cell of its line} of every pull request in the printed list."""
    return dict(re.findall(r"^\| \d+ \| \[([^\]]+)\].* \| (.*) \|$", text, re.M))


def ok(rows):
    """The names of those that "the green ones" may take."""
    return {name for name, may in saved(rows, "ok").items() if may}


def cell(text, name):
    """The row of the printed table that links to this pull request."""
    return next(line for line in text.splitlines() if line.startswith("|") and f"[{name}](" in line)


def lands(text):
    """The names of those that the last line lands, in that order."""
    below = text.partition("Lands now, repos side by side:\n")[2].splitlines()
    found = [name for line in takewhile(lambda line: line.startswith("  "), below) for step in line.split(", then ")
             for name in re.findall(r"[\w-]+#\d+", step.partition(" once ")[0])]
    assert bool(found) == bool(re.fullmatch(r"software-factory land \d+", text.splitlines()[-1]))
    return found


def noted(world):
    """{link: the commit that may land} of the last yes."""
    lines = (world.state / "yes.jsonl").read_text().splitlines()
    return {one["url"]: one["sha"] for one in json.loads(lines[-1])["lands"]}


def asks(text):
    """{name: what the user is asked first}"""
    below = text.partition("Asks you first:\n")[2].splitlines()
    return dict(line.strip().split(None, 1) for line in takewhile(lambda line: line.startswith("  "), below))


def why_not(text, name):
    """What `yes` says about one that neither lands nor is asked about."""
    assert name not in {*lands(text), *asks(text)}
    return next(line for line in text.splitlines() if line.strip().startswith(f"{name} "))


# ---------------------------------------------------------------- a company

EVERY_COMPUTER = """version = 1
[groups]
personal = ["octocat/*"]
"""
COMPANY = """version = 1   # this computer is the company's
[groups]
work = ["example/*"]
[on]
groups = ["work"]

[repo."example/*"]
approved_by = "label:owners-ok"
owed_by = "owners"
start_ci = "label:run-checks"
no_reply = ["ticket-tool"]

[repo."example/app"]
must_run = ["test", "build"]
person_checks = {"UI Review" = "accept the new screenshots"}
not_ci = {"plan/" = "read the failed plan", "apply" = "read the failed apply"}
before_merge = {when = "plan/", unless = "apply", say = "apply, then merge"}

[repo."example/site"]
deploys = {"kubernetes/" = "the shop"}
"""
GREEN = {"test": "SUCCESS", "build": "SUCCESS"}
APPROVED = {"labels": ["owners-ok"], "checks": GREEN}
CLASH = {"mergeable": "CONFLICTING", "mergeStateStatus": "DIRTY"}
QUESTION = {"pageInfo": {"hasNextPage": False}, "nodes": [{"isResolved": False, "isOutdated": False, "comments": {
    "nodes": [{"author": {"login": "mona"}, "body": "Why?", "url": "https://github.com/example/app/pull/1#r1"}]}}]}


@pytest.fixture
def company(world, github, pull):
    """GitHub holds the work of a team. `company(changed)`: and this one in place of its older self."""
    world.settings(user=EVERY_COMPUTER)
    dotfiles = world.tmp / "dotfiles" / "factory.toml"   # their settings are a link into a repo of their own
    dotfiles.parent.mkdir()
    dotfiles.write_text(COMPANY)
    (world.config / "account.toml").symlink_to(dotfiles)

    def approved(name, title, **checks):
        return pull(name, title, labels=["owners-ok"], checks={**GREEN, **checks})
    team = [
        pull("example/app#1", "Add the export button", **APPROVED),
        pull("example/app#2", "Sort it", checks={**GREEN, "owners": ("PENDING", "mona has not approved")}),
        pull("example/app#3", "Try a new menu", isDraft=True, checks={}),
        approved("example/app#4", "New colours", **{"UI Review": ("PENDING", "2 changes to accept")}),
        approved("example/app#5", "A bigger queue", **{"plan/queue": ("SUCCESS", ""), "apply": ("PENDING", "0/1")}),
        approved("example/app#6", "Faster search", test="FAILURE"),
        pull("example/app#7", "Rename the page", **APPROVED, comments=[("mona", "Should the old name stay?")]),
        pull("example/app#8", "Tidy the footer", isDraft=True, labels=["run-checks"], checks=GREEN),
        approved("example/app#9", "A second queue", **{"plan/queue": ("FAILURE", "")}),
        pull("example/app#10", "Shorter names", **APPROVED, comments=[("ticket-tool", "Linked to EX-12")],
             approvals=[("mona", "Fine, but tell support first")]),
        pull("example/app#11", "The approval tool broke", checks={**GREEN, "owners": ("SUCCESS", "error, passing")}),
        pull("example/app#12", "Its build never came", labels=["owners-ok"]),
        approved("example/app#13", "Still building", build=None),
        pull("example/site#3", "New front page", labels=["owners-ok"]),
        pull("example/site#4", "Two more servers", labels=["owners-ok"], files={"kubernetes/shop.yaml": 2}),
        pull("octocat/hello#7"),
    ]

    def holds(*changed):
        github(*{pr["url"]: pr for pr in [*team, *changed]}.values())
    holds()
    return holds


def test_company_list_puts_every_pr_where_its_next_step_is(world, company):
    _, rows = listed(world)
    assert saved(rows, "section") == {
        "app#1": "merge", "app#10": "merge", "site#3": "merge", "site#4": "merge", "app#8": "drafts",
        "app#4": "you", "app#5": "you", "app#9": "you", "app#3": "fix", "app#6": "fix", "app#7": "fix",
        "app#2": "waits", "app#11": "waits", "app#12": "waits", "app#13": "waits"}


def test_company_list_reads_top_to_bottom_with_one_run_of_numbers(world, company):
    text, rows = listed(world)
    assert re.match(r"15 open PRs · 4 wait only for your yes · read \d\d:\d\d\n", text)
    headings = ["Merge on your yes", "Finished drafts for you to read", "Needs something else from you", "To fix",
                "Waiting for checks or people"]
    assert re.findall("|".join([*headings, "Left alone"]), text) == headings
    assert text.count("| # | PR | What it is | Size | To know |") == 5
    assert [row["n"] for row in rows] == list(range(1, 16))
    first = "| 1 | [app#1](https://github.com/example/app/pull/1) | Add the export button |"
    assert cell(text, "app#1").startswith(first)


def test_company_list_says_what_each_one_lacks_in_the_words_of_the_settings(world, company):
    text, _ = listed(world)
    lacks = {"app#2": "mona has not approved", "app#3": "run-checks", "app#4": "accept the new screenshots",
             "app#5": "apply, then merge", "app#6": "test", "app#7": "mona", "app#9": "read the failed plan"}
    assert [name for name, words in lacks.items() if words not in cell(text, name)] == []


def test_company_list_marks_a_deploy_by_its_folder_and_what_an_approval_asks(world, company):
    marks = to_know(listed(world)[0])
    assert marks["site#3"] == marks["app#1"] == ""
    assert marks["site#4"] == "DEPLOYS: the shop"
    assert marks["app#10"] == 'first read @mona: "Fine, but tell support first"'


def test_company_list_takes_a_few_questions_not_one_for_each_pr(world, company):
    listed(world)
    assert len(world.asked()) < 5


def test_company_groups_keep_work_and_home_apart(world, company):
    assert "octocat" not in listed(world)[0]
    assert set(saved(listed(world, "personal")[1], "url")) == {"hello#7"}
    assert re.search("wrok.*work", refused(world, "list", "wrok"))


def test_company_yes_lands_the_named_rows_at_the_commits_the_list_showed(world, company):
    rows = listed(world)[1]
    commits, links = saved(rows, "sha"), saved(rows, "url")
    text = agreed(world, "1-3", said="merge 1-3")
    assert re.match(r'Understood: land .+   Your words: "merge 1-3"\n', text)
    assert [name for name in lands(text) if name != "site#3"] == ["app#1", "app#10"] and "site#3" in lands(text)
    assert noted(world) == {links[name]: commits[name] for name in lands(text)}
    assert "\n  example/app: app#1, then app#10\n" in text and "\n  example/site: site#3\n" in text and not asks(text)


@pytest.mark.parametrize("name, why", [
    ("app#2", "mona has not approved"), ("app#3", "run-checks"), ("app#4", "accept the new screenshots"),
    ("app#5", "apply, then merge"), ("app#6", "test"), ("app#8", "review|approv"), ("app#12", "running|build")])
def test_company_yes_lands_nothing_that_is_still_owed_something(world, company, name, why):
    listed(world)
    text = agreed(world, name, "app#1")
    assert lands(text) == ["app#1"] and re.search(why, why_not(text, name))


@pytest.mark.parametrize("change, why", [
    ({"state": "MERGED"}, "merged"), ({"state": "CLOSED"}, "closed"), (CLASH, "conflict"),
    ({"checks": {**GREEN, "test": "FAILURE"}}, "test"), ({"checks": {**GREEN, "build": None}}, "running"),
    ({"labels": []}, "review|approv"), ({"reviewThreads": QUESTION}, "answer 1 review comment"),
], ids=["merged", "closed", "conflict", "red", "running", "approval taken back", "open thread"])
def test_company_yes_reads_github_again_and_says_what_is_in_the_way_now(world, company, pull, change, why):
    listed(world)
    company(pull("example/app#1", **{**APPROVED, **change}))
    text = agreed(world, "app#1", "site#3")
    assert lands(text) == ["site#3"] and re.search(why, why_not(text, "app#1"))


def test_company_yes_asks_again_when_a_coworker_pushed_since_the_list(world, company, pull):
    seen = saved(listed(world)[1], "sha")["app#1"]
    now = pull("example/app#1", **APPROVED, later=[("hubot", "One more button"), ("hubot", "And its test")])
    company(now)
    text = agreed(world, "app#1", "site#3")
    assert lands(text) == ["site#3"] and "2 commits by hubot" in asks(text)["app#1"]
    assert f"https://github.com/example/app/compare/{seen}...{now['headRefOid']}" in asks(text)["app#1"]


def test_company_yes_still_counts_when_only_the_default_branch_came_in(world, company, pull):
    seen = saved(listed(world)[1], "sha")["app#1"]
    company(pull("example/app#1", **APPROVED, later=[("Octo Cat", "Merge branch 'main' into feat/1")]))
    text = agreed(world, "app#1")
    assert lands(text) == ["app#1"] and list(noted(world).values()) == [seen]


def test_company_settings_say_what_holds_for_a_repo_and_where_it_stands(world, company):
    text = settings(world, "example/app")
    assert re.search(r'must_run.*"test".*"build".*account\.toml.*example/app', text)
    assert re.search(r"approved_by.*label:owners-ok.*account\.toml.*example/\*", text)
    assert "the shop" not in text


def test_company_settings_name_the_real_place_behind_a_link(world, company):
    text = settings(world)
    assert str(world.config / "user.toml") in text
    assert str((world.tmp / "dotfiles" / "factory.toml").resolve()) in text


def test_company_check_is_well_and_counts_each_group(world, company):
    well, wrong = check(world)
    assert not wrong and "octocat" in well and "pr-flow" in well and "account.toml" in well
    assert re.search(r"\bwork\b.*\b15\b", well) and re.search(r"\bpersonal\b.*\b1\b", well)


def test_company_check_names_an_owner_this_sign_in_cannot_see(world, company):
    world.settings(account=COMPANY.replace('["example/*"]', '["example/*", "exmaple/*"]'))
    assert "exmaple" in check(world)[1]


def test_company_a_typo_about_one_repo_holds_back_that_repo_alone(world, company):
    world.settings(account=COMPANY.replace("must_run =", "must_rnu ="))
    text, rows = listed(world)
    top = text.partition("| # |")[0]
    assert re.search(r"account\.toml.*example/app.*must_rnu", top)
    assert "site#3" in ok(rows) and not {name for name in ok(rows) if name.startswith("app#")}
    assert lands(agreed(world, "green")) == ["site#3"]
    assert "app#1" in asks(agreed(world, "app#1"))


# ---------------------------------------------------------------- one person at home

HOME = """version = 1
[groups]
personal = ["octocat/*"]
[on]
leave = ["(my-bot)"]
hide = ["(noisy-bot)", "octocat/archive"]
[repo."octocat/notes"]
review = "big"
"""
BLOG = "the public blog\nEvery merge is online a minute later.\n"


@pytest.fixture
def home(world, github):
    """`home(*pulls)`: GitHub holds these pull requests of one person with repos of their own."""
    world.settings(user=HOME)
    return github


@pytest.fixture
def pile(world, home, pull):
    """What `list` prints and saves for a pile that somebody left lying around, all of it green."""
    seven = pull("octocat/hello#7")
    home(seven,
         pull("octocat/hello#8", baseRefName="feat/7"),
         pull("octocat/hello#9", below=seven),
         pull("octocat/hello#10", baseRefName="next"),
         pull("octocat/blog#4", deploys=BLOG),
         pull("octocat/notes#3", files={"src/notes.py": 150}),
         pull("octocat/notes#5"),
         pull("octocat/notes#6", files={"src/notes.py": 15, "tests/test_notes.py": 400}),
         pull("octocat/notes#16", hours=30 * 24),
         pull("octocat/notes#17", checks={}))
    return listed(world)


def test_home_list_marks_what_to_know_before_a_yes(pile):
    assert to_know(pile[0]) == {
        "hello#7": "", "notes#5": "", "notes#6": "", "notes#16": "", "hello#8": "lands after hello#7",
        "hello#9": "brings hello#7", "hello#10": 'aims at branch "next", not main', "blog#4": "DEPLOYS: the public blog",
        "notes#3": "no review", "notes#17": "no checks"}


def test_home_list_starts_with_those_that_need_no_second_look(pile):
    assert list(saved(pile[1], "section").items())[:4] == [
        ("hello#7", "merge"), ("notes#5", "merge"), ("notes#6", "merge"), ("notes#16", "merge")]


def test_home_a_big_change_nobody_reviewed_is_not_one_of_the_green_ones(pile):
    assert "notes#3" not in ok(pile[1]) and {"hello#7", "hello#9", "notes#5", "notes#6", "notes#17"} <= ok(pile[1])


def test_home_a_review_counts_once_it_is_finished(world, home, pull):
    big = pull("octocat/notes#3", files={"src/notes.py": 150})
    home(big)
    review = world.tmp / "runs" / "notes-pr3-20261224-101010"
    review.mkdir(parents=True)
    (review / "pr.json").write_text(json.dumps({"url": big["url"], "headRefOid": big["headRefOid"]}))
    assert to_know(listed(world)[0]) == {"notes#3": "no review"}
    (review / "final.md").write_text("Nothing found.\n")
    assert to_know(listed(world)[0]) == {"notes#3": ""}


def test_home_prs_of_one_session_are_one_row_and_one_number(world, home, pull):
    home(pull("octocat/hello#11", session="session_01Example"), pull("octocat/notes#13", session="session_02Example"),
         pull("octocat/notes#12", session="session_01Example"))
    text, rows = listed(world)
    assert [{pr["ref"] for pr in row["prs"]} for row in rows] == [{"hello#11", "notes#12"}, {"notes#13"}]
    assert "3 open PRs · 3 wait only for your yes" in text
    assert set(lands(agreed(world, "1"))) == {"hello#11", "notes#12"}


@pytest.fixture
def busy(world, home, pull):
    """One pull request is at rest, on one another session works, and one was pushed just now."""
    home(pull("octocat/hello#7"), pull("octocat/hello#18", session="session_01Example"),
         pull("octocat/notes#5", hours=4.2 / 60))
    session = {"pid": os.getpid(), "bridgeSessionId": "session_01Example", "name": "garden", "status": "busy"}
    (world.claude / "sessions" / f"{os.getpid()}.json").write_text(json.dumps(session))


def test_home_a_pr_somebody_is_at_work_on_is_shown_but_not_offered(world, busy):
    text, rows = listed(world)
    assert to_know(text) == {
        "hello#7": "", "hello#18": 'session "garden" is on it', "notes#5": "pushed 4 minutes ago"}
    assert ok(rows) == {"hello#7"}
    assert re.search(r"3 open PRs · 1 waits? only for your yes", text)
    text = agreed(world, "green")
    assert lands(text) == ["hello#7"] and "hello#18" in text.partition('Left out of "the green ones"')[2]


def test_home_a_session_is_not_in_its_own_way(world, busy, monkeypatch):
    monkeypatch.setenv("CLAUDE_CODE_BRIDGE_SESSION_ID", "session_01Example")
    assert to_know(listed(world)[0])["hello#18"] == ""


def test_home_bots_are_left_alone_or_hidden(world, home, pull):
    home(pull("octocat/hello#7"), pull("octocat/hello#13", by="Octo Cat (my-bot)"),
         pull("octocat/hello#14", by="hubot (noisy-bot)"), pull("octocat/archive#1"))
    text, rows = listed(world)
    assert saved(rows, "section") == {"hello#7": "merge", "hello#13": "left"}
    assert "Left alone (not yours to work on, land one by naming it)" in text and "2 hidden by your settings" in text
    assert lands(agreed(world, "green")) == ["hello#7"]
    assert lands(agreed(world, "hello#13")) == ["hello#13"]


def test_home_old_ones_are_one_line_until_asked_for(world, home, pull):
    home(pull("octocat/hello#7"), pull("octocat/hello#15", hours=9 * 24, **CLASH),
         pull("octocat/hello#16", hours=6 * 24, **CLASH),
         pull("octocat/notes#2", hours=20 * 24, checks={"test": "FAILURE"}))
    line = '2 PRs without a push for a week: say "show the old ones"'
    text, rows = listed(world)
    assert set(saved(rows, "url")) == {"hello#7", "hello#16"} and line in text
    text, rows = listed(world, "--old")
    assert set(saved(rows, "url")) == {"hello#7", "hello#15", "hello#16", "notes#2"} and line not in text


def test_home_yes_lands_a_stack_from_the_bottom(world, pile):
    text = agreed(world, "hello#8", "hello#7")
    assert lands(text) == ["hello#7", "hello#8"] and not asks(text)


@pytest.mark.parametrize("name, words", [
    ("hello#8", "hello#7"), ("hello#9", "brings hello#7"), ("hello#10", "next"), ("blog#4", "deploys: the public blog"),
], ids=["stacked", "brings another", "aims elsewhere", "deploys"])
def test_home_yes_asks_before_more_happens_than_was_named(world, pile, name, words):
    text = agreed(world, name)
    assert not lands(text) and words in asks(text)[name]


def test_home_yes_to_the_green_ones_but_one(world, pile):
    assert lands(agreed(world, "green", "--but", "notes#5", "notes#17", "hello#7")) == ["notes#6", "notes#16"]


def test_home_yes_to_a_deploy_needs_its_own_word(world, home, pull):
    home(pull("octocat/hello#7"), pull("octocat/blog#4", deploys=BLOG))
    listed(world)
    text = agreed(world, "green")
    assert lands(text) == ["hello#7"] and 'Say "deploy ' in asks(text)["blog#4"]
    text = agreed(world, "1-2", "--deploy", "blog#4", said="all, and deploy the blog")
    assert set(lands(text)) == {"hello#7", "blog#4"} and not asks(text)


def test_home_yes_is_written_down(world, pile):
    links, commits = (saved(pile[1], key) for key in ("url", "sha"))
    agreed(world, "blog#4", "hello#10", "--deploy", "blog#4", said="the blog, live, and 7")
    kept = json.loads((world.state / "yes.jsonl").read_text())
    assert kept == {
        "at": kept["at"], "session": "here", "list": 1, "said": "the blog, live, and 7",
        "lands": [{"url": links["blog#4"], "sha": commits["blog#4"], "after": []}], "deploys": [links["blog#4"]],
        "asked": [links["hello#10"]]}


def test_home_yes_to_a_finished_draft_lands_it_and_green_leaves_it_out(world, home, pull):
    home(pull("octocat/hello#7"), pull("octocat/notes#5", isDraft=True))
    listed(world)
    assert lands(agreed(world, "green")) == ["hello#7"]
    assert lands(agreed(world, "notes#5")) == ["notes#5"]


@pytest.mark.parametrize("what, told", [
    ("99", "99"), ("1-99", "99"), ("#7", "#7"), ("hello#99", "hello#99"), ("everything", "everything")])
def test_home_yes_to_something_the_list_does_not_have_is_refused(world, pile, what, told):
    assert told in refused(world, "yes", what, "--said", "merge it")
    assert not (world.state / "yes.jsonl").exists()


def test_home_yes_needs_a_list_of_this_session(world, pile, monkeypatch):
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "another")
    none = "No list was shown in this session. Run: software-factory list"
    assert none in refused(world, "yes", "1", "--said", "merge 1")


def test_home_yes_takes_a_url(world, pile):
    assert lands(agreed(world, "https://github.com/octocat/notes/pull/5")) == ["notes#5"]


def test_home_check_and_settings(world, pile):
    well, wrong = check(world)
    assert not wrong and re.search(r"\bpersonal\b.*\b10\b", well)
    assert re.search(r"\breview\b.*\bbig\b.*user\.toml.*octocat/notes", settings(world, "octocat/notes"))


# ---------------------------------------------------------------- a stranger with nothing set up

EVERY_SETTING = ("[groups]", "[on] groups", "[on] leave", "[on] hide", "must_run", "start_ci", "approved_by", "owed_by",
                 "person_checks", "not_ci", "before_merge", "no_reply", "review", "deploys")


@pytest.fixture
def stranger(world, github, monkeypatch):
    """`stranger(*pulls)`: GitHub holds these. A plain terminal: no settings, no pr-flow, no Claude Code folder."""
    world.gh.with_name("pr-flow").unlink()
    for name in ("SOFTWARE_FACTORY_CONFIG", "SOFTWARE_FACTORY_STATE", "CLAUDE_CONFIG_DIR", "DUAL_REVIEW_RUNS",
                 "CLAUDE_CODE_SESSION_ID"):
        monkeypatch.delenv(name)
    world.state = world.tmp / ".local" / "state" / "software-factory"
    return github


def test_stranger_sees_every_repo_and_lands_without_any_settings(world, stranger, pull):
    stranger(pull("octocat/hello#7"), pull("octocat/notes#5", isDraft=True),
             pull("example/hello#2", reviewDecision="REVIEW_REQUIRED", mergeStateStatus="BLOCKED"))
    text, rows = listed(world)
    assert saved(rows, "section") == {"octocat/hello#7": "merge", "notes#5": "drafts", "example/hello#2": "waits"}
    assert re.match(r"3 open PRs · 1 waits? only for your yes · read ", text)
    assert lands(agreed(world, "1-2")) == ["hello#7", "notes#5"]


def test_stranger_without_open_prs_reads_that_there_are_none(world, stranger):
    text, rows = listed(world)
    assert rows == [] and re.match("(0|no) open PRs", text, re.I)


def test_stranger_check_says_what_is_missing_and_what_to_do(world, stranger):
    well, wrong = check(world)
    assert "octocat" in well
    assert "landing needs pr-flow, or merge on GitHub yourself" in wrong and len(wrong.splitlines()) == 1


def test_stranger_settings_show_everything_there_is_and_make_nothing(world, stranger):
    text = settings(world)
    assert [name for name in EVERY_SETTING if name not in text] == []
    assert ".config/software-factory/user.toml" in text and ".config/software-factory/account.toml" in text
    assert not (world.tmp / ".config").exists()


# ---------------------------------------------------------------- what goes wrong on a first day

SIGNED_OUT = {"rc": 4, "err": "To get started with GitHub CLI, please run:  gh auth login\nAlternatively, populate the "
                              "GH_TOKEN environment variable with a GitHub API authentication token.\n"}
EXPIRED = {"rc": 1, "out": '{"message": "Bad credentials", "status": "401"}',
           "err": "gh: Bad credentials (HTTP 401)\n"}
TOO_SLOW = {"rc": 1, "err": "gh: We couldn't respond to your request in time. Sorry about that. Please try "
                            "resubmitting your request and contact us if the problem persists. (HTTP 504)\n"}


@pytest.mark.parametrize("fails, words", [(SIGNED_OUT, "gh auth login"), (EXPIRED, "gh auth login"),
                                          (TOO_SLOW, "again")], ids=["signed out", "expired", "too slow"])
def test_when_github_does_not_answer_nothing_looks_like_an_empty_list(world, home, pull, fails, words):
    home(pull("octocat/hello#7"))
    listed(world)
    before = sorted(world.state.rglob("*"))
    home(pull("octocat/hello#7"), fails=fails)
    assert words in refused(world, "list")
    assert words in refused(world, "yes", "1", "--said", "merge 1")
    assert words in check(world)[1]
    assert sorted(world.state.rglob("*")) == before


@pytest.mark.parametrize("part", ["reviewThreads(", "files(first:100)"])
def test_half_an_answer_is_no_answer(world, home, pull, part):
    seven, went_wrong = pull("octocat/hello#7"), "Something went wrong while executing your query."
    half = {"data": {"search": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": [seven]}},
            "errors": [{"message": went_wrong}]}
    home(seven, fails={"when": part, "rc": 1, "out": json.dumps(half), "err": f"gh: {went_wrong}\n"})
    assert "again" in refused(world, "list")


def test_without_gh_every_command_says_where_to_get_it(world, home, monkeypatch):
    monkeypatch.setenv("SOFTWARE_FACTORY_GH", str(world.tmp / "nowhere" / "gh"))
    assert "https://cli.github.com" in refused(world, "list")
    assert "https://cli.github.com" in refused(world, "yes", "1", "--said", "merge 1")
    assert "https://cli.github.com" in check(world)[1]
    assert "octocat" in settings(world)


@pytest.mark.parametrize("toml, words", [
    ('version = 1\n[groups\npersonal = ["octocat/*"]\n', "read"),
    ('version = 1\n[repo."octocat/hello"]\nreveiw = "big"\n', "reveiw"),
    ('version = 1\n[repo."octocat/hello"]\nreview = "always"\n', "always"),
    ('version = 1\n[groups]\npersonal = ["octocat/*"]\n[on]\ngroups = ["personnal"]\n', "personnal"),
    ("version = 2\n", "written for a newer factory"),
], ids=["no TOML", "no such setting", "no such value", "no such group", "a newer version"])
def test_a_typo_in_the_settings_is_named_and_holds_back_every_yes(world, home, pull, toml, words):
    home(pull("octocat/hello#7"))
    world.settings(user=toml)
    text, rows = listed(world)
    assert re.search(rf"user\.toml.*{words}", text.partition("| # |")[0])
    assert not ok(rows)
    assert "hello#7" in asks(agreed(world, "hello#7"))
    assert re.search(rf"user\.toml.*{words}", check(world)[1])


def test_the_commands_write_nowhere_but_in_their_state_folder(world, company):
    def others():
        mine = (world.state, world.gh.parent)
        return {p: p.read_bytes() for p in world.tmp.rglob("*") if p.is_file() and not {*mine} & {*p.parents}}
    before = others()
    listed(world)
    agreed(world, "1")
    check(world)
    settings(world)
    assert others() == before
