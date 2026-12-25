"""scripts/live.py: which merged pull requests git finds on the default branch, what their live check is asked, what is
news, and what `software-factory live` prints.

GitHub is a fake `gh` whose commits are those of a real git repo, so that what brought a commit in is git's word. The
live check is a real part, whose program answers what a test wrote down."""
import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

MINUTE, HOUR, DAY = 60, 3600, 86400
GH = """#!{python}
import json, os, re, subprocess, sys
from pathlib import Path
here = Path(__file__).parent
hub, args = json.loads((here / "hub.json").read_text()), sys.argv[1:]
given, UTC = {}, "--date=format-local:%Y-%m-%dT%H:%M:%SZ"
for flag, value in zip(args, args[1:]):
    if flag in ("-f", "-F"):
        name, _, value = value.partition("=")
        given[name] = None if flag == "-F" and value == "null" else value
query = given.get("query", "")
os.environ["TZ"] = "UTC"
def git(*a): return subprocess.run(["git", "-C", hub["git"], *a], capture_output=True, text=True, check=True)
def answer(about, out):
    with open(here / "asked.jsonl", "a") as f: f.write(json.dumps(about) + "\\n")
    print(out if isinstance(out, str) else json.dumps(out)); sys.exit()
if hub["down"]:
    sys.exit("gh: HTTP 502")
if "search(" in query:
    since = re.search(r"closed:>=(\\S+)", given["q"])[1]
    found = [pr for pr in hub["prs"] if pr["closedAt"][:10] >= since and pr["state"] != "OPEN"]
    answer(["search", given["q"]], [{"data": {"search": {"nodes": found}}}])
if "after:$after" in query:
    assert "first:100" in query and "since:$since" in query
    start = git("rev-parse", given["from"]).stdout.strip()
    rows = git("log", "--format=%H %cd %P", UTC, f"--since={given['since']}", start).stdout.splitlines()
    at = int(given["after"].split()[1]) if given["after"] else 0
    nodes = [{"oid": sha, "committedDate": when, "parents": {"nodes": [{"oid": p} for p in parents]}}
             for sha, when, *parents in map(str.split, rows[at:at + hub["page"]])]
    end = at + hub["page"]
    history = {"nodes": nodes, "pageInfo": {"hasNextPage": end < len(rows), "endCursor": f"{start} {end}"}}
    answer(["history", len(nodes)], {"data": {"repository": {"object": {"history": history}}}})
if "resource(" in query:
    prs = {p["url"]: p for p in hub["prs"]}
    asked = re.findall(r'(p\\d+):resource\\(url:"([^"]+)"', query)
    if any("/secret/" in url for _, url in asked):
        sys.exit("gh: Resource protected by organization SAML enforcement")
    answer(["prs"], {"data": {alias: prs.get(url) for alias, url in asked}})
if 'object(expression:"HEAD")' in query:
    looks = re.findall(r'(c\\w+):history\\(first:100,since:"(.*?)",until:"(.*?)"\\)', query)
    found = {name: git("rev-list", "HEAD", f"--since={since}", f"--until={until}").stdout.split()
             for name, since, until in looks}
    answer(["old", len(found)], {"data": {"repository": {"object": {
        name: {"nodes": [{"oid": sha} for sha in its]} for name, its in found.items()}}}})
sys.exit(f"the fake gh has no answer for {args}")
"""
CHECK = """import json, sys
from pathlib import Path
asked = json.load(sys.stdin)
with open("asked.jsonl", "a") as f: f.write(json.dumps(asked) + "\\n")
said = json.loads(Path("says.json").read_text())
if "live" not in said: print(json.dumps(said)); sys.exit()
known = [pr for pr in asked["merged"] if pr["pr"] in said["live"]]
said["live"] = [{"pr": pr["pr"], **said["live"][pr["pr"]]} for pr in known]
print(json.dumps({**said, "keep": {"looks": len(known)}}))
"""
PART = """contract = 1
about = "what runs"
[live]
run = ["python3", "live.py"]
"""
USER = """version = 1
[groups]
mine = ["octocat/*"]
[on]
parts = ["my-deploys"]
[repo."octocat/hello"]
live = "my-deploys"
"""


def when(t):
    return datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def url(number, repo="octocat/hello"):
    return f"https://github.com/{repo}/pull/{number}"


class Hub:
    """GitHub with one git repo behind every name. `now` is the time of a test; a poll later is a later `now`."""

    def __init__(self, world):
        self.now, self.prs, self.world, self.git_dir = world.now, {}, world, world.tmp / "hub.git"
        self.page, self.down, self.count = 100, False, 0
        world.gh.write_text(GH.replace("{python}", sys.executable))
        self.git("init", "-q", "--bare", "-b", "main", str(self.git_dir))
        self.tree = self.git("hash-object", "-w", "-t", "tree", "/dev/null")
        self.main = None
        self.push(self.commit(ago=30 * DAY))

    def git(self, *args, **env):
        ran = subprocess.run(["git", *args], cwd=self.git_dir if self.git_dir.exists() else None, text=True,
                             capture_output=True, check=True, env={**os.environ, **env})
        return ran.stdout.strip()

    def commit(self, *parents, ago=0):
        """A new commit on these, `ago` seconds before now."""
        who = {f"GIT_{role}_{what}": value for role in ("AUTHOR", "COMMITTER")
               for what, value in (("NAME", "mona"), ("EMAIL", "mona@example.com"), ("DATE", when(self.now - ago)))}
        above = [arg for parent in parents for arg in ("-p", parent)]
        self.count += 1   # its text makes it another one than its neighbours of the same second
        return self.git("commit-tree", self.tree, "-m", f"commit {self.count}", *above, **who)

    def push(self, sha):
        self.main = sha
        self.git("update-ref", "refs/heads/main", sha)
        return sha

    def squash(self, ago=0):
        """A change that lands as one commit of its own on the default branch."""
        return self.push(self.commit(self.main, ago=ago))

    def pr(self, number, merge=None, head=None, state="MERGED", base="main", files=("app/a.py",), ago=0,
           repo="octocat/hello"):
        """What GitHub says of a PR: `merge` is what it names as the merge commit, `head` the PR's own last commit."""
        def its(sha):
            return {"oid": sha, "committedDate": when(int(self.git("show", "-s", "--format=%ct", sha)))}
        self.prs[url(number, repo)] = {   # the fields that live.py asks for, and `closedAt` for the search
            "url": url(number, repo), "title": f"PR {number}", "state": state, "baseRefName": base,
            "closedAt": when(self.now - ago), "files": {"nodes": [{"path": path} for path in files]},
            "mergeCommit": merge and its(merge), "commits": {"nodes": [{"commit": its(head)}] if head else []},
            "baseRepository": {"defaultBranchRef": {"name": "main"}}}

    def land(self, *numbers, ago=0, **more):
        for number in numbers:
            self.pr(number, self.squash(ago), ago=ago, **more)

    def serve(self):
        (self.world.gh.parent / "hub.json").write_text(json.dumps(
            {"git": str(self.git_dir), "prs": [*self.prs.values()], "page": self.page, "down": self.down}))


@pytest.fixture
def hub(world):
    return Hub(world)


@pytest.fixture
def factory(load, world, hub, capsys, monkeypatch):
    """`says({7: (state, say)})`: what the live check answers from now on. `poll()`: a look, and the lines the watcher
    would print now that it has not printed yet. `command("hello#7")`: `software-factory live hello#7`."""
    world.settings(user=USER)
    monkeypatch.setattr("time.time", lambda: hub.now)
    live, store, ship = load("live"), load("store"), load("ship")
    told, states = [], {}

    def part(name="my-deploys"):
        folder = world.config / "parts" / name
        if not folder.exists():
            folder.mkdir(parents=True)
            (folder / "part.toml").write_text(PART)
            (folder / "live.py").write_text(CHECK)
        return folder

    def answer(said, name="my-deploys"):
        (part(name) / "says.json").write_text(json.dumps(said))

    def says(said, repo="octocat/hello", name="my-deploys", **more):
        states.setdefault(name, {}).update({url(n, repo): {"state": s, "say": say} for n, (s, say) in said.items()})
        answer({"live": states[name], **more}, name)

    def asked(name="my-deploys"):
        file = part(name) / "asked.jsonl"
        return [json.loads(line) for line in file.read_text().splitlines()] if file.exists() else []

    def look():
        hub.serve()
        live.refresh(hub.now)
        lines = live.due()
        told[:] = [i for i in told if i in lines]
        new = [i for i in lines if i not in told]
        told.extend(new)
        return [lines[i] for i in new]

    def command(*args):
        hub.serve()
        try:
            live.main(list(args))
            error = ""
        except ship.Fail as e:
            error = str(e)
        return SimpleNamespace(lines=capsys.readouterr().out.splitlines(), error=error)

    def github():
        path = world.gh.parent / "asked.jsonl"
        found = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
        path.unlink(missing_ok=True)
        return found

    says({})
    return SimpleNamespace(says=says, answer=answer, asked=asked, poll=look, command=command, github=github, live=live,
                           state=lambda: store.load(store.LIVE()), later=lambda s: setattr(hub, "now", hub.now + s),
                           waiting=lambda: {pr["url"].rpartition("/")[2]: pr["say"] for pr in live.waiting()})


# What is news

def test_what_is_so_at_the_first_look_is_no_news(factory, hub):
    hub.land(1, 2, 3, 4, ago=HOUR)
    factory.says({1: ("live", "live (server)"), 2: ("waiting", "not live (server)"), 3: ("failed", "a failed deploy"),
                  4: ("none", "nothing to deploy")})
    assert factory.poll() == []
    assert factory.waiting() == {"2": "not live (server)", "3": "a failed deploy"}


def test_what_goes_live_is_told_once_in_one_line(factory, hub):
    hub.land(1, 2, 3)
    factory.says({n: ("waiting", "not live (server)") for n in (1, 2, 3)})
    factory.poll()
    factory.says({n: ("live", "live (server)") for n in (1, 2)})
    assert factory.poll() == ["live: hello#1 PR 1, hello#2 PR 2 · live (server)"]
    factory.later(5 * MINUTE)
    assert factory.poll() == [] and factory.waiting() == {"3": "not live (server)"}


def test_a_pr_that_landed_and_ran_between_two_looks_is_told(factory, hub):
    """Also when it is the first one since the check is on: that look had nothing to ask about."""
    assert factory.poll() == [] and factory.asked() == []
    hub.land(1)
    factory.says({1: ("live", "live (server)")})
    assert factory.poll() == ["live: hello#1 PR 1 · live (server)"]


def test_other_words_about_one_that_still_waits_are_no_news(factory, hub):
    hub.land(1)
    factory.says({1: ("waiting", "not live (server); not live (site)")})
    factory.poll()
    factory.says({1: ("waiting", "live (server); not live (site)")})
    assert factory.poll() == [] and factory.waiting() == {"1": "live (server); not live (site)"}


def test_a_failed_deploy_is_told_once_and_the_next_one_too(factory, hub):
    hub.land(1, 2)
    factory.says({1: ("waiting", "not live"), 2: ("live", "live")})
    factory.poll()
    factory.says({1: ("failed", "failed deploy https://ci.example/8")})
    assert factory.poll() == ["deploy failed: hello#1 PR 1 · failed deploy https://ci.example/8"]
    factory.later(5 * MINUTE)
    assert factory.poll() == []
    factory.says({1: ("failed", "failed deploy https://ci.example/9")})
    assert factory.poll() == ["deploy failed: hello#1 PR 1 · failed deploy https://ci.example/9"]


def test_production_that_goes_back_is_told_and_so_is_its_return(factory, hub):
    hub.land(1, 2, 3)
    factory.says({1: ("live", "live"), 2: ("live", "live"), 3: ("waiting", "not live")})
    factory.poll()
    factory.says({2: ("waiting", "not live")})
    assert factory.poll() == ["went back: hello#2 PR 2 · not live"]
    assert factory.waiting() == {"2": "not live", "3": "not live"}
    factory.later(5 * MINUTE)
    factory.says({2: ("live", "live")})
    assert factory.poll() == ["live: hello#2 PR 2 · live"]


def test_one_that_runs_as_far_as_can_be_seen_leaves_the_list_with_a_word(factory, hub):
    hub.land(1)
    factory.says({1: ("waiting", "not live (server); the site can't be seen")})
    factory.poll()
    hub.land(2)   # its deploy is over before the first look
    factory.says({n: ("unknown", "live (server); the site can't be seen") for n in (1, 2)})
    assert factory.poll() == ["waits no longer: hello#1 PR 1, hello#2 PR 2 · live (server); the site can't be seen"]
    assert factory.waiting() == {}
    factory.later(5 * MINUTE)
    assert factory.poll() == []


def test_news_is_kept_for_four_days(factory, hub):
    hub.land(1)
    factory.says({1: ("waiting", "not live")})
    factory.poll()
    factory.says({1: ("live", "live")})
    factory.poll()
    factory.later(4 * DAY - MINUTE)
    factory.poll()
    assert list(factory.live.due().values()) == ["live: hello#1 PR 1 · live"]
    factory.later(MINUTE)
    factory.poll()
    assert factory.live.due() == {}


def test_a_pr_is_followed_for_a_week_and_then_until_it_runs(factory, hub):
    hub.land(1, 2, 3)
    factory.says({1: ("waiting", "not live"), 2: ("live", "live"), 3: ("unknown", "can't be seen")})
    factory.poll()
    factory.later(9 * DAY)
    factory.poll()
    assert list(factory.state()["prs"]) == [url(1)]
    factory.says({1: ("live", "live")})
    assert factory.poll() == ["live: hello#1 PR 1 · live"]
    factory.poll()
    assert factory.state()["prs"] == {}


# What the check is asked

def test_the_check_is_told_what_landed_where_and_what_it_kept(factory, hub):
    sha = hub.squash(ago=HOUR)
    hub.pr(1, sha, files=("app/a.py", "docs/b.md"), ago=HOUR)
    factory.says({1: ("waiting", "not live")})
    factory.poll()
    factory.poll()
    first, second = factory.asked()
    assert first == {"contract": 1, "now": hub.now, "settings": {}, "keep": {}, "answers": [], "merged": [
        {"pr": url(1), "sha": sha, "at": hub.now - HOUR, "files": ["app/a.py", "docs/b.md"]}]}
    assert second == {**first, "keep": {"looks": 1}}


def test_one_that_the_check_leaves_out_is_unknown_and_nobody_waits_for_it(factory, hub):
    hub.land(1, 2)
    factory.says({2: ("running", "live (server)")})   # no state of the contract
    factory.poll()
    assert [(pr["state"], pr["say"]) for pr in factory.state()["prs"].values()] == [
        ("unknown", "its live check does not say: it is not in the answer"),
        ("unknown", 'its live check does not say: its `state` is "running"')]
    assert factory.waiting() == {}


def test_only_the_users_repos_with_a_live_check_are_looked_at(factory, hub, world):
    world.settings(user=USER + '[repo."octocat/notes"]\nreview = "big"\n[repo."example/app"]\nlive = "my-deploys"\n')
    hub.land(1)
    hub.land(2, repo="octocat/notes")
    hub.land(3, repo="example/app")   # its group is not on
    factory.poll()
    (kind, query), *_ = factory.github()
    assert kind == "search" and set(query.split()) == {
        "is:pr", "is:closed", "author:@me", "closed:>=2026-12-17", "repo:octocat/hello", "repo:example/app"}
    assert list(factory.state()["prs"]) == [url(1)]


def test_without_a_live_check_nobody_is_asked_and_what_was_followed_goes(factory, hub, world):
    hub.land(1)
    factory.says({1: ("waiting", "not live")})
    factory.poll()
    factory.github()
    world.settings(user="version = 1\n")
    assert factory.poll() == [] and factory.github() == [] and factory.waiting() == {}
    assert factory.command().error.startswith("none of your repos has a live check")


# When the check does not answer

def test_a_check_that_fails_leaves_what_it_said_last_and_is_told_after_half_an_hour(factory, hub):
    hub.land(1, 2)
    factory.says({1: ("waiting", "not live"), 2: ("live", "live")})
    factory.poll()
    factory.answer({"error": "production does not answer"})
    assert factory.poll() == []
    factory.later(29 * MINUTE)
    assert factory.poll() == [] and factory.waiting() == {"1": "not live"}
    factory.later(MINUTE)
    line, = factory.poll()
    since = datetime.fromtimestamp(hub.now - 30 * MINUTE)
    assert line == (f"reads failing: whether merged changes run, no answer since {since:%m-%d %H:%M} from my-deploys: "
                    "production does not answer")
    factory.later(5 * MINUTE)
    assert factory.poll() == []
    factory.says({1: ("live", "live")})
    assert factory.poll() == ["live: hello#1 PR 1 · live"] and "failing" not in factory.state()["parts"]["my-deploys"]
    factory.answer({"error": "production does not answer"})
    factory.later(5 * MINUTE)
    assert factory.poll() == []


def test_a_pr_that_landed_while_the_check_fails_waits_and_is_no_news_later(factory, hub):
    factory.answer({"error": "production does not answer"})
    hub.land(1)
    assert factory.poll() == [] and factory.waiting() == {"1": "its live check has not answered yet"}
    factory.says({1: ("live", "live")})
    assert factory.poll() == []   # the first answer of this check


def test_one_check_that_fails_does_not_stop_another(factory, hub, world):
    world.settings(user=USER.replace('"]\n[repo', '", "other"]\n[repo') + '[repo."octocat/blog"]\nlive = "other"\n')
    hub.land(1)
    hub.land(2, repo="octocat/blog")
    factory.says({1: ("waiting", "not live")})
    factory.says({2: ("waiting", "not live")}, "octocat/blog", "other")
    factory.poll()
    factory.answer({"error": "production does not answer"})
    factory.says({2: ("live", "live")}, "octocat/blog", "other")
    assert factory.poll() == ["live: blog#2 PR 2 · live"]
    assert [[pr["pr"] for pr in ask["merged"]] for ask in factory.asked("other")] == [[url(2, "octocat/blog")]] * 2


PARTLY = {"error": "octocat/notes: none of its workflows have a step `Prove it`"}


def test_what_a_check_can_not_read_stays_as_it_was_and_its_answers_count(factory, hub):
    hub.land(1, 2)
    factory.says({1: ("waiting", "not live"), 2: ("failed", "a failed deploy")})
    factory.poll()
    factory.answer({"live": {url(1): {"state": "live", "say": "live"}}, **PARTLY})
    assert factory.poll() == ["live: hello#1 PR 1 · live"] and factory.waiting() == {"2": "a failed deploy"}


def test_what_a_check_can_not_read_is_told_after_half_an_hour_and_goes_when_it_can(factory, hub):
    hub.land(1)
    since = datetime.fromtimestamp(hub.now)
    factory.says({1: ("waiting", "not live")}, **PARTLY)
    assert factory.poll() == []
    factory.later(29 * MINUTE)
    assert factory.poll() == []
    factory.later(MINUTE)
    assert factory.poll() == [f"reads failing: whether merged changes run, no answer since {since:%m-%d %H:%M} from "
                              f"my-deploys: {PARTLY['error']}"]
    factory.says({})
    assert factory.poll() == [] and factory.state()["parts"]["my-deploys"].keys() == {"read", "keep"}


def test_each_thing_that_a_check_can_not_read_is_told_once_whatever_comes_and_goes_beside_it(factory, hub):
    hub.land(1)
    long = [f"octocat/{repo}: {'none of its workflows have such a step, ' * 8}" for repo in ("notes", "blog", "docs")]
    lines = [" ".join(one.split()) for one in long]
    factory.says({1: ("waiting", "not live")}, error=long[:2])
    factory.poll()
    factory.later(30 * MINUTE)
    first, second = factory.poll()
    assert first.endswith(f"from my-deploys: {lines[0]}") and second.endswith(f"from my-deploys: {lines[1]}")
    factory.says({}, error=long)
    assert factory.poll() == []
    factory.later(30 * MINUTE)
    third, = factory.poll()
    assert third.endswith(f"from my-deploys: {lines[2]}")
    factory.says({}, error=long[1:])   # the first is mended
    assert factory.poll() == []
    factory.later(HOUR)
    assert factory.poll() == []
    assert factory.command().error == "; ".join(f"my-deploys: {one}" for one in lines[1:])


def test_a_check_that_gives_no_answer_is_told_also_while_it_could_not_read_all_before(factory, hub):
    hub.land(1)
    factory.says({1: ("waiting", "not live")}, **PARTLY)
    factory.poll()
    factory.later(HOUR)
    factory.poll()
    factory.answer({"error": "production does not answer"})
    assert factory.poll() == []
    factory.later(30 * MINUTE)
    line, = factory.poll()
    assert line.endswith("from my-deploys: production does not answer")
    factory.says({}, **PARTLY)
    assert factory.poll() == []   # that one is not new


def test_a_check_that_is_off_or_wants_a_connector_says_so(factory, hub, world):
    hub.land(1)
    factory.answer({"calls": [{"server": "Example", "tool": "ListRuns", "args": {}}]})
    with open(world.config / "parts/my-deploys/part.toml", "a") as f:
        f.write('[read]\nrun = ["python3", "read.py"]\ngives = ["signals"]\ncalls = {"Example" = ["ListRuns"]}\n')
    assert factory.command().error == (
        "my-deploys: its live check asks for a connector, and only a reader can use one")
    world.settings(user=USER.replace('["my-deploys"]', "[]"))
    assert "`software-factory check` says what" in factory.command().error


def test_github_that_does_not_answer_leaves_everything_as_it_was(factory, hub, load):
    hub.land(1)
    factory.says({1: ("waiting", "not live")})
    factory.poll()
    before, hub.down = factory.state(), True
    with pytest.raises(load("ship").Fail):
        factory.poll()
    assert factory.state() == before


# What has landed, and with which commit

def own_line(hub, sha):
    """git's word for it: the first commit of the default branch's own line that has `sha`."""
    line = hub.git("rev-list", "--first-parent", "--reverse", "main").split()
    return next(own for own in line if hub.git("rev-list", own).split().count(sha))


def test_each_way_to_land_gives_the_commit_of_the_default_branchs_own_line(factory, hub):
    fork, two = hub.main, hub.commit(hub.main, ago=20 * DAY)
    hub.land(1, ago=5 * HOUR)                                                # squashed
    merge = hub.push(hub.commit(hub.main, two, ago=4 * HOUR))                # by a merge commit
    hub.pr(2, merge, two)
    hub.squash(ago=3 * HOUR)
    last = hub.squash(ago=3 * HOUR)                                          # rebased: its last commit counts
    hub.pr(3, last, hub.commit(fork, ago=6 * HOUR))
    # Joined: 4 and 5 were merged into one branch, and GitHub names those merges, which are not on main's own line. 6
    # was closed by hand. 7 was built on 5's branch and merged into it. 10 is a closed copy of 7, so weeks old and deep.
    four, five, six = (hub.commit(fork, ago=10 * DAY) for _ in range(3))
    seven = hub.commit(five, ago=10 * DAY)
    into_five = hub.commit(five, seven, ago=9 * DAY)
    joined = []
    for head in (four, into_five, six):
        joined.append(hub.commit(joined[-1] if joined else hub.main, head, ago=2 * HOUR))
    landing = hub.push(hub.commit(hub.main, joined[-1], ago=HOUR))
    hub.pr(4, joined[0], four)
    hub.pr(5, joined[1], into_five)
    hub.pr(6, None, six, state="CLOSED")
    hub.pr(7, into_five, seven, base="feat/5")
    hub.pr(8, landing, joined[-1])
    hub.pr(10, None, seven, state="CLOSED")
    # Built on that same branch and joined after it: only what is new in it came with this one.
    nine = hub.push(hub.commit(hub.main, hub.commit(joined[-1], ago=MINUTE)))
    hub.pr(9, nine)
    hub.squash()
    factory.poll()
    got = {pr["pr"].rpartition("/")[2]: pr["sha"] for pr in factory.asked()[0]["merged"]}
    together = dict.fromkeys(["4", "5", "6", "7", "8", "10"], landing)
    assert got == {"1": got["1"], "2": merge, "3": last, **together, "9": nine}
    named = {link: pr["mergeCommit"] or pr["commits"]["nodes"][0]["commit"] for link, pr in hub.prs.items()}
    assert got == {link.rpartition("/")[2]: own_line(hub, commit["oid"]) for link, commit in named.items()}
    factory.command(url(4))
    assert [pr["sha"] for pr in factory.asked()[-1]["merged"]] == [landing]


def test_one_that_did_not_reach_the_default_branch_is_not_followed(factory, hub):
    branch = hub.commit(hub.main, ago=HOUR)
    hub.pr(1, hub.commit(branch, hub.commit(branch), ago=MINUTE), base="feat/x")
    hub.pr(2, None, hub.commit(hub.main), state="CLOSED")
    hub.pr(3, None, state="CLOSED")   # emptied, then closed
    hub.squash()
    assert factory.poll() == [] and factory.state()["prs"] == {} and factory.asked() == []


def test_the_branch_is_read_again_only_when_there_is_one_to_look_for(factory, hub):
    abandoned = hub.commit(hub.main, ago=DAY)
    hub.pr(1, None, abandoned, state="CLOSED")
    hub.land(2)
    factory.poll()
    assert [call[0] for call in factory.github()] == ["search", "history"]
    factory.poll()
    assert [call[0] for call in factory.github()] == ["search"]
    # Closed first, then brought in by the branch that joined it.
    hub.pr(3, hub.push(hub.commit(hub.main, abandoned)))
    factory.poll()
    assert set(factory.state()["prs"]) == {url(1), url(2), url(3)} and factory.state()["elsewhere"] == []


def test_one_merged_a_moment_ago_is_looked_for_until_the_branch_shows_it(factory, hub):
    behind, sha = hub.main, hub.squash()
    hub.pr(1, sha)
    hub.push(behind)
    factory.poll()
    assert factory.state()["prs"] == {} == factory.live.due()
    hub.push(sha)
    factory.poll()
    assert list(factory.state()["prs"]) == [url(1)]


def test_the_branch_is_read_back_only_as_far_as_needed_and_never_past_a_week(factory, hub):
    for days in range(12, 0, -1):
        hub.squash(ago=days * DAY + HOUR)
    hub.page = 2
    hub.pr(1, hub.git("rev-parse", "main~2"))
    factory.poll()
    assert factory.github()[1:] == [["history", 2], ["history", 2]]
    assert factory.state()["prs"][url(1)]["merged"].startswith("2026-12-21")
    hub.pr(2, None, hub.commit(hub.main, ago=HOUR), state="CLOSED")
    factory.poll()
    assert factory.github()[1:] == [["history", 2]] * 3
    hub.pr(3, None, hub.commit(hub.main, ago=20 * DAY), state="CLOSED")   # an old one is asked about, once
    factory.poll()
    factory.poll()
    assert [call[0] for call in factory.github()] == ["search", "old", "search"]


def test_one_merged_on_the_day_that_leaves_the_window_does_not_cost_a_read_each_time(factory, hub):
    """The search counts whole days, so it still finds that one."""
    hub.land(1, ago=7 * DAY + HOUR)
    factory.says({1: ("waiting", "not live")})
    factory.poll()
    assert factory.waiting() == {"1": "not live"}
    factory.github()
    factory.poll()
    assert [call[0] for call in factory.github()] == ["search"]


# software-factory live

def test_without_a_name_it_lists_what_waits(factory, hub):
    assert factory.command() == SimpleNamespace(lines=["nothing you merged waits for a deploy"], error="")
    hub.land(1, 2, 3, ago=HOUR)
    factory.says({1: ("live", "live"), 2: ("waiting", "not live (server)"), 3: ("failed", "failed deploy")})
    assert factory.command().lines == [
        "hello#2 PR 2: merged 2026-12-24T14:43Z, not live (server)",
        "hello#3 PR 3: merged 2026-12-24T14:43Z, failed deploy; to undo the merge: gh pr revert " + url(3)]


def test_a_check_that_does_not_answer_is_an_error_beside_what_was_known(factory, hub):
    hub.land(1, ago=HOUR)
    factory.answer({"error": "production does not answer"})
    out = factory.command()
    assert out.error == "my-deploys: production does not answer" and len(out.lines) == 1
    factory.says({1: ("live", "live")})
    factory.command()
    factory.answer({"error": "production does not answer"})
    assert factory.command() == SimpleNamespace(lines=[], error="my-deploys: production does not answer")
    assert factory.command("hello#1") == SimpleNamespace(lines=[], error="my-deploys: production does not answer")


def test_what_a_check_can_not_read_is_an_error_beside_its_answers(factory, hub):
    hub.land(1, 2, ago=HOUR)
    factory.says({1: ("waiting", "not live")}, **PARTLY)
    out = factory.command()
    assert [line.split(":")[0] for line in out.lines] == ["hello#1 PR 1", "hello#2 PR 2"]
    assert out.error == f"my-deploys: {PARTLY['error']}"
    assert factory.command("hello#1", "hello#2").lines == [
        "hello#1 PR 1: not live", f"hello#2 PR 2: my-deploys: {PARTLY['error']}"]


def test_named_ones_whoever_wrote_them_and_whenever_they_were_merged(factory, hub):
    hub.land(1, ago=60 * DAY)
    hub.land(2)
    branch = hub.commit(hub.main)
    hub.pr(3, hub.commit(branch, hub.commit(branch)), base="feat/x")
    hub.pr(4, None, branch, state="OPEN")
    hub.pr(5, None, branch, state="CLOSED")
    hub.land(6, repo="octocat/notes")
    hub.land(7)
    factory.says({1: ("live", "live (server)"), 2: ("waiting", "not live (server)"), 7: ("none", "nothing to deploy")})
    factory.poll()
    out = factory.command("hello#2", *(url(n) for n in (1, 3, 4, 5)), "octocat/notes#6", "octocat/hello#7", url(2))
    assert out == SimpleNamespace(error="", lines=[
        "hello#2 PR 2: not live (server)", "hello#1 PR 1: live (server)",
        "hello#3 PR 3: merged into the branch feat/x, not into main: look at that branch's pull request",
        "hello#4 PR 4: open, not merged", "hello#5 PR 5: closed, not merged",
        "notes#6 PR 6: merged; octocat/notes has no live check, so nobody can say whether it runs",
        "hello#7 PR 7: nothing to deploy"])


def test_others_can_ask_how_one_stands_and_whether_it_runs(factory, hub, load):
    """For a line `After:` in the text of another one."""
    hub.land(1)
    hub.pr(4, None, hub.main, state="OPEN")
    factory.says({1: ("waiting", "not live (server)")})
    hub.serve()
    live, mine = load("live"), load("settings").load()
    standing = live.standing([url(1), url(4), url(5), url(6, "octocat/secret")])
    assert [why for _, why in standing.values()] == ["", "open, not merged", *["GitHub does not show it"] * 2]
    assert live.runs([standing[url(1)][0]], mine, hub.now) == {url(1): {"state": "waiting", "say": "not live (server)"}}


def test_a_name_that_leads_to_no_pull_request_is_refused(factory, hub):
    for name, said in (("7", "7 is none of"), ("#7", "#7 is none of"), ("hello#7", "hello#7 is none of"),
                       (url(7), f"GitHub does not show {url(7)}")):
        out = factory.command(name)
        assert out.lines == [] and out.error.startswith(said)


def test_a_name_has_its_owner_when_two_listed_repos_share_it(factory, hub, world, load):
    store = load("store")
    store.save(store.WATCH(), {"example/hello#4": {"url": url(4, "example/hello")}})
    hub.land(1)
    factory.poll()
    factory.says({1: ("live", "live")})
    assert factory.poll() == ["live: octocat/hello#1 PR 1 · live"]
    assert factory.command("octocat/hello#1").lines == ["octocat/hello#1 PR 1: live"]
