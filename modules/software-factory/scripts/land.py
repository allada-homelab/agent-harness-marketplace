"""`software-factory land <number>`: lands what the yes with this number covers, repos side by side.

pr-flow is the only thing that merges into a default branch. This file does what pr-flow, which sees one pull request
(PR), can't: it joins several of a repo in one branch, so that they are checked once, brings a PR up to date when its
green is old, and goes on with the others when one stays behind. It remembers nothing: what has landed, and whether they
were joined before, is read from GitHub, so a start that was cut off is made good by starting it again."""
import fcntl
import json
import os
import re
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote

import check
import facts
import my_prs
import settings
import ship
import yes

LOOKS, PAUSE = 30, 2   # how often, and how many seconds apart, GitHub is asked for what it does a moment later
MOST_FILES = 300       # GitHub's compare lists no more
LONGEST = 6 * 3600     # seconds that pr-flow waits for the checks: GitHub ends a job after six hours
RUNNING = set()        # the pr-flow of each repo, for `stop`
MARK = "Joined by software-factory land"
LOOK = """url state headRefOid headRefName baseRefName mergeStateStatus reviewDecision
baseRepository{defaultBranchRef{name}} commits(last:20){nodes{commit{oid parents(first:2){nodes{oid}}}}}"""
EARLIER = """query($owner:String!,$name:String!,$branch:String!,$ref:String!,$default:String!){
repository(owner:$owner,name:$name){
ref(qualifiedName:$ref){target{... on Commit{message}} compare(headRef:$default){behindBy}}
pullRequests(headRefName:$branch,last:20){nodes{url state body viewerDidAuthor isCrossRepository}}}}"""
# What pr-flow found that is no fault of the PR's own checks, approvals or conflicts.
WHY = {"green": "no check has reported on it, and nothing says whether one still will: look at it on GitHub",
       "other-base": "it aims at another branch than the default one",
       "brings-others": "it would also land another open pull request, one that your yes does not cover",
       "not-landed": "GitHub calls it merged, but does not show it on the default branch"}
NOT_YET = ("has not run yet", "still running")   # how my_prs.next_action begins what only takes time
CONFIG = """[remote "origin"]
	url = https://github.com/{repo}.git
	promisor = true
	partialclonefilter = blob:none
[credential]
	helper =
	helper = !gh auth git-credential
"""
NO_FILES = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"   # git's own name for a folder without files


def agreed(number):
    """The PRs that the yes with this number lands, as `yes` noted them."""
    lines = yes.notes().read_text().splitlines() if yes.notes().exists() else []
    lands = json.loads(lines[number - 1])["lands"] if 0 < number <= len(lines) else []
    if not lands or "after" not in lands[0]:   # version 0.1.0 noted no order, and gave its notes no number
        raise ship.Fail(f"there is no yes {number} that lands something: `software-factory yes` prints the number")
    return lands


def paths(compared):
    """The files of a compare, a renamed one with both its names."""
    return {file[key] for file in compared["files"] for key in ("filename", "previous_filename") if key in file}


def number_of(url):
    return url.rpartition("/")[2]


def merges_on(pr, commit):
    """How many merges lie on top of `commit` up to the PR's newest one, or None when something else does."""
    below = {}
    for node in pr["commits"]["nodes"]:
        first, *others = [parent["oid"] for parent in node["commit"]["parents"]["nodes"]] or [None]
        if others:
            below[node["commit"]["oid"]] = first
    at, count = pr["headRefOid"], 0
    while at != commit and at in below:
        at, count = below[at], count + 1
    return count if at == commit else None


def stop(number, _):
    """For Ctrl-C, or whoever ends this command: nothing more happens. pr-flow goes first, or it would still merge."""
    for flow in RUNNING.copy():
        flow.terminate()
    print("stopped. What has landed stays, and the same command goes on from here", flush=True)
    os._exit(128 + number)   # `exit` would wait for the other repos


class Repo:
    """The PRs of one repo, `prs`: {url: its entry in the note}, lower ones first. Each ends in `landed` or in `why`."""

    def __init__(self, name, prs, number, its):
        self.name, self.its, self.branch = name, its, f"land/{number}"
        self.prs = {one["url"]: one for one in prs}
        self.landed, self.why = [], {}

    def run(self):
        """Whether all have landed."""
        try:
            with self.turn(), tempfile.TemporaryDirectory() as self.folder:
                now = self.look(self.prs)
                self.default = next(iter(now.values()))["baseRepository"]["defaultBranchRef"]["name"]
                self.heads = {url: pr["headRefName"] for url, pr in now.items()}
                self.furnish()
                failed = len(self.prs) > 1 and self.together(now)
                for url in self.prs:
                    if url not in self.landed and url not in self.why:
                        self.alone(url, failed)
        except ship.Fail as e:
            for url in self.prs.keys() - self.landed - self.why.keys():
                self.why[url] = str(e)
        missed = [f"{self.ref(url)} ({self.why[url]})" for url in self.prs if url in self.why]
        landed = f"landed {self.refs(self.landed)}" if self.landed else "nothing landed"
        self.say(f"{landed}. Not landed: {'; '.join(missed)}" if missed else landed)
        return not missed

    @contextmanager
    def turn(self):
        """One landing at a time in a repo: this command may be started again while it runs, or for another yes."""
        with open(settings.state() / f"landing-{self.name.replace('/', '-')}", "w") as place:
            try:
                fcntl.flock(place, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                self.say("another landing is on its way in this repo, so this one waits")
                fcntl.flock(place, fcntl.LOCK_EX)
            yield

    # Words

    def say(self, what):
        print(f"{self.name}: {what}\n", end="", flush=True)   # in one piece: the other repos print too

    def ref(self, url):
        return self.name.partition("/")[2] + self.short(url)

    def short(self, url):
        """Its name inside its repo, on GitHub only: a user reads `ref`."""
        return f"#{number_of(url)}"

    def refs(self, urls):
        return yes.words_for([self.ref(url) for url in urls])

    def end(self, url, why=""):
        """One PR is through: it has landed, or stays behind because of `why`."""
        if why:
            self.why[url] = why
            self.say(f"{self.ref(url)} did not land ({why}): {url}")
        else:
            self.landed.append(url)
            self.say(f"landed {self.ref(url)}: {url}")

    # GitHub and pr-flow

    def look(self, urls):
        now = my_prs.ask_for(urls, LOOK)
        if gone := [url for url in urls if not now[url]]:
            raise ship.Fail(f"GitHub does not show {self.refs(gone)} any more")
        return now

    def look_until(self, urls, done):
        """What GitHub says of them once `done` holds for each, or after a minute. A read may fail in between."""
        for left in reversed(range(LOOKS)):
            try:
                now = self.look(urls)
                if not left or all(done(pr) for pr in now.values()):
                    return now
            except ship.Fail:
                if not left:
                    raise
            time.sleep(PAUSE)

    def tip(self, branch):
        """The newest commit of a branch."""
        return ship.read("api", f"repos/{self.name}/git/ref/heads/{branch}")["object"]["sha"]

    def compare(self, old, new):
        """What `new` has that `old` lacks; its files are those that changed since the two last had a common commit."""
        return ship.read("api", f"repos/{self.name}/compare/{quote(old)}...{quote(new)}?per_page=1")

    def furnish(self):
        """Makes `folder` a git repo in which pr-flow can run. It needs one with a commit, and with the PR's own repo as
        `origin`: that is where it asks for the newest commit, and fetches the few it has to compare. This one is empty
        and nobody's, so nothing happens in a clone of the user's."""
        def git(*args):
            p = subprocess.run(["git", "-C", self.folder, *args], check=True, capture_output=True, text=True)
            return p.stdout.strip()
        git("init", "-q", "--template=")
        with open(Path(self.folder) / ".git" / "config", "a") as f:
            f.write(CONFIG.format(repo=self.name))
        git("symbolic-ref", "refs/remotes/origin/HEAD", f"refs/remotes/origin/{self.default}")
        git("update-ref", "HEAD", git("-c", "user.name=software-factory", "-c", "user.email=software-factory@localhost",
                                      "commit-tree", NO_FILES, "-m", "A place for pr-flow"))

    def pr_flow(self, url, *more):
        """How `pr-flow watch` ends: its verdict, or None and why it refused."""
        with subprocess.Popen(["pr-flow", "watch", url, "--timeout", str(LONGEST), *more], cwd=self.folder,
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              encoding="utf-8", errors="replace") as flow:
            RUNNING.add(flow)
            out, err = flow.communicate()
            RUNNING.discard(flow)
        if flow.returncode < 0 or flow.returncode > 128:
            raise SystemExit("pr-flow was stopped, so nothing more happens: the same command goes on from here")
        verdict = re.search(r"^pr-flow: watch (\S+)[^\n]*\n*\Z", out, re.M)
        if verdict and verdict[1] == "timeout":
            raise ship.Fail(f"GitHub is not through with {url} yet: once its checks are, start the same command again")
        return verdict and verdict[1], err.rpartition("pr-flow: ")[2].partition("\n")[0]

    def lacks(self, url):
        """What stands between this PR and its merge now, in the words of the list, or ""."""
        pr = my_prs.reread([url]).get(url)
        return yes.missing(pr, self.its) if pr and pr["state"] != "MERGED" else ""

    def unmet(self, url):
        """What it lacks once its checks are through, also by the user's own settings, or ""."""
        for _ in range(LOOKS // 2):   # for a quarter of an hour
            verdict, _ = self.pr_flow(url)
            lacks = self.lacks(url)
            if verdict not in ("green", "ci-green-awaiting-review") or not lacks.startswith(NOT_YET):
                break
            time.sleep(30 * PAUSE)   # a check of `must_run` may start late, and pr-flow does not know that it has to
        return lacks

    def merge(self, url, commit, *more):
        """Has pr-flow land this commit. Returns "" when it has landed, else why not."""
        own = [self.its[name] for name in ("must_run", "person_checks", "not_ci", "before_merge")]
        # pr-flow knows only what GitHub demands, not the user's own settings.
        if (any(own) or self.its["approved_by"] != "github") and (unmet := self.unmet(url)):
            return unmet
        verdict, refusal = self.pr_flow(url, "--merge", "--head", commit, *more)
        if verdict == "merged":
            return ""
        if verdict is None:
            return f'pr-flow says "{refusal}"'
        return WHY.get(verdict) or self.lacks(url) or f'pr-flow ended with "{verdict}"'

    def aim(self, url, pr):
        """Aims it at the default branch when it aims at that of one that lands before it."""
        if pr["state"] == "OPEN" and pr["baseRefName"] in {self.heads[lower] for lower in self.prs[url]["after"]}:
            # Not `gh pr edit`: it also asks for the old project boards, and many versions of gh fail on that.
            ship.run("api", "-X", "PATCH", f"repos/{self.name}/pulls/{number_of(url)}", "-f", f"base={self.default}")

    # One by one

    def alone(self, url, failed):
        """Lands one. `failed`: it did not land joined with others, and what is red together may be red after them."""
        one = self.prs[url]
        if below := [lower for lower in one["after"] if lower not in self.landed]:
            return self.end(url, f"it builds on {self.refs(below)}, which did not land")
        try:
            if one["after"]:
                self.aim(url, self.look([url])[url])
            pr = self.look_until([url], lambda pr: pr["state"] != "OPEN" or pr["mergeStateStatus"] != "UNKNOWN")[url]
            commit = one["sha"]
            # With another commit than the agreed one, pr-flow finds out whether only the default branch came in.
            if pr["state"] == "OPEN" and merges_on(pr, commit) is not None and self.old(pr, failed):
                commit = self.refresh(url, pr["headRefOid"])
            why = self.merge(url, commit)   # also when it reads "merged": that may have been into another branch
        except ship.Fail as e:
            why = self.lacks(url) or str(e)
        self.end(url, why)

    def old(self, pr, failed):
        """Whether its checks have to run again: a file of it changed on the default branch since the two last had a
        common commit, or GitHub takes only what is up to date. After joined ones that `failed`, any change counts."""
        there = self.compare(pr["headRefOid"], self.default)
        if not there["ahead_by"]:
            return False
        if failed or pr["mergeStateStatus"] == "BEHIND":
            return True
        its = self.compare(self.default, pr["headRefOid"])
        return MOST_FILES in (len(there["files"]), len(its["files"])) or bool(paths(there) & paths(its))

    def refresh(self, url, newest):
        """Has GitHub merge the default branch into it, on top of its `newest` commit. Returns the commit to land."""
        ship.run("api", "-X", "PUT", f"repos/{self.name}/pulls/{number_of(url)}/update-branch",
                 "-f", f"expected_head_sha={newest}")
        pr = self.look_until([url], lambda pr: pr["headRefOid"] != newest)[url]
        if pr["headRefOid"] == newest:
            raise ship.Fail(f"GitHub did not bring it up to date with {self.default}: try again in a minute")
        self.say(f"{self.ref(url)} is brought up to date with {self.default}, its checks run again: {url}")
        commit = self.prs[url]["sha"]
        # Somebody may have pushed just before or after: with the agreed commit, pr-flow looks at what came on top.
        return pr["headRefOid"] if merges_on(pr, commit) == 1 else commit

    # Joined

    def together(self, now):
        """Lands several joined, checked once. Returns whether that failed."""
        found = self.earlier() or self.join(now)
        if not found:
            return False
        joined, commit, urls = found
        self.say(f"{self.refs(urls)} are joined, to be checked once: {joined}")
        why = self.merge_joined(joined, commit, urls)
        failed = bool(why) and self.look_until([joined], lambda pr: True)[joined]["state"] != "MERGED"
        if failed:
            ship.run("pr", "close", joined)
            self.say(f"joined they did not land ({why}). Closed, and now one by one: {joined}")
        else:
            try:
                now = self.look_until(urls, lambda pr: pr["state"] == "MERGED")
            except ship.Fail:
                now = {}   # GitHub can't be read just now, but pr-flow saw them on the default branch
            for url in urls:
                self.end(url, "" if not now or now[url]["state"] == "MERGED" else
                         f"what you agreed to is on {self.default}, but GitHub does not call it merged: see {joined}")
        self.drop(commit)
        return failed

    def merge_joined(self, joined, commit, urls):
        """As `merge`, for the PR that joins these. pr-flow looks at that one only, so what somebody wrote on one of
        these, or did with it, is looked at here, and once more when the checks are through."""
        pr = self.look([joined])[joined]
        if pr["state"] == "OPEN":
            if self.old(pr, False):   # joined by an earlier start
                return f"{self.default} has changed since they were joined"
            if against := self.against(urls):
                return against
            if why := self.unmet(joined) or self.against(urls):
                return why
            for url, pr in self.look(urls).items():
                self.aim(url, pr)     # else GitHub would not call it merged
        return self.merge(joined, commit, *(word for url in urls for word in ("--with", url)))

    def against(self, urls):
        """What somebody has against one of these since the yes, or ""."""
        self.look(urls)   # raises when GitHub does not show one any more
        now = my_prs.reread(urls)
        return next((f"{self.ref(url)}: {why}" for url in urls if (why := yes.against(now[url], self.its))), "")

    def earlier(self):
        """What `join` gave to a start of this command before this one, or None."""
        owner, name = self.name.split("/")
        there = ship.read("api", "graphql", "-f", f"query={EARLIER}", "-f", f"owner={owner}", "-f", f"name={name}",
                          "-f", f"branch={self.branch}", "-f", f"ref=refs/heads/{self.branch}",
                          "-f", f"default={self.default}")["data"]["repository"]
        prs = there["pullRequests"]["nodes"]
        for pr in reversed(prs):
            its = dict(re.findall(r"^- (\S+) at ([0-9a-f]{40})\s*$", pr["body"], re.M))
            commit = re.search(rf"{MARK} at ([0-9a-f]{{40}})", pr["body"])
            # A stranger's fork may have a branch of this name, and any text. Another computer counts its own yeses.
            if (its and commit and pr["viewerDidAuthor"] and not pr["isCrossRepository"]
                    and its.items() <= {url: one["sha"] for url, one in self.prs.items()}.items()):
                return pr["url"], commit[1], [url for url in self.prs if url in its]
        left = there["ref"]   # by a start that was cut off before it opened the pull request
        if (left and not any(pr["state"] == "OPEN" for pr in prs)
                and (not left["compare"]["behindBy"] or MARK in left["target"]["message"])):
            self.drop()
        return None

    def join(self, now):
        """Joins on GitHub what can be. Returns (URL of the joined PR, its commit, URLs of those in it), or None."""
        prs = yes.joined(list(self.prs.values()), now, self.its)
        if not prs:
            return None
        made = False
        try:
            commit = self.tip(self.default)
            ship.run("api", f"repos/{self.name}/git/refs", "-f", f"ref=refs/heads/{self.branch}", "-f", f"sha={commit}")
            made = True
            if found := self.fill(prs, now, commit):
                return found
        except ship.Fail as e:
            self.say(f"they can't be joined, so they go one by one: {e}")
        if made:   # else the branch of this name is somebody else's
            self.drop()
        return None

    def fill(self, prs, now, commit):
        """`join` once its branch is there, at `commit`."""
        urls = []
        for one in prs:
            url = one["url"]
            if any(lower not in urls and now[lower]["state"] != "MERGED" for lower in one["after"]):
                continue   # it would bring along one that is left out
            try:
                text = f"Merge pull request {self.short(url)} from {self.heads[url]}\n\n{MARK}"
                merged = ship.run("api", f"repos/{self.name}/merges", "-f", f"base={self.branch}",
                                  "-f", f"head={one['sha']}", "-f", f"commit_message={text}")
            except ship.Fail as e:
                if "HTTP 409" not in str(e):
                    raise
                self.say(f"{self.ref(url)} conflicts with those before it, so it goes by itself after them: {url}")
                continue
            commit = json.loads(merged)["sha"] if merged.strip() else commit   # no answer: it was in there already
            urls.append(url)
        if len(urls) < 2:
            return None
        title = f"Land {yes.words_for([*map(self.short, urls)])}"
        body = ["These pull requests are joined here, checked once, and land together:", "",
                *(f"- {url} at {self.prs[url]['sha']}" for url in urls), "", f"{MARK} at {commit}"]
        pr = ship.read("api", f"repos/{self.name}/pulls", "-f", f"title={title}", "-f", f"head={self.branch}",
                       "-f", f"base={self.default}", "-f", "body=" + "\n".join(body))
        return pr["html_url"], commit, urls

    def drop(self, commit=""):
        """Deletes the joined branch, with a `commit` only while it is there: since then somebody may have made one of
        this name. GitHub may have deleted it after the merge."""
        try:
            if not commit or self.tip(self.branch) == commit:
                ship.run("api", "-X", "DELETE", f"repos/{self.name}/git/refs/heads/{self.branch}")
        except ship.Fail as e:
            if not re.search("HTTP (404|422)", str(e)):
                self.say(f"the branch {self.branch} could not be deleted: {e}")


def land(number):
    """Whether all that the yes covers has landed."""
    fine, said = check.pr_flow()
    if not fine:
        raise ship.Fail(said)
    mine, repos = settings.load(), {}
    for one in agreed(number):
        repos.setdefault("/".join(one["url"].split("/")[3:5]), []).append(one)
    with ThreadPoolExecutor(len(repos)) as pool:
        ends = list(pool.map(lambda repo: Repo(repo, repos[repo], number, facts.of(repo, mine)).run(), repos))
    return all(ends)
