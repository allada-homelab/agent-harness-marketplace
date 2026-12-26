"""`software-factory land <number>`: lands what the yes with this number covers, repos side by side.

pr-flow is the only thing that merges into a default branch. This file does what pr-flow, which sees one pull request
(PR), can't: it joins several of a repo in one branch, so that they are checked once, brings a PR up to date when its
green is old, and goes on with the others when one stays behind. It remembers nothing: what has landed, and whether they
were joined before, is read from GitHub, so a start that was cut off is made good by starting it again.

Once everything is paused (`pause all`, pauses.py), it ends before its next merge, the same way."""
import fcntl
import json
import os
import re
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, wait
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote

import check
import facts
import lines
import my_prs
import names
import pauses
import settings
import ship
import yes
from live import repo_of

LOOKS, PAUSE = 30, 2   # how often, and how many seconds apart, GitHub is asked for what it does a moment later
TRIES = 3              # how often pr-flow is started when it ends without a verdict
MOST_FILES = 300       # GitHub's compare lists no more
GLANCE = 1             # seconds between two looks whether everything is paused, while pr-flow runs
LONGEST = 6 * 3600     # seconds that pr-flow waits for the checks: GitHub ends a job after six hours
RUNNING = set()        # the pr-flow of each repo, for `stop`
MARK = "Joined by software-factory land"
LOOK = """url state headRefOid headRefName baseRefName mergeStateStatus reviewDecision
isInMergeQueue autoMergeRequest{enabledAt}
baseRepository{LANDING}
commits(last:20){nodes{commit{oid parents(first:2){nodes{oid}}}}}""".replace("LANDING", my_prs.LANDING)
EARLIER = """query($owner:String!,$name:String!,$branch:String!,$ref:String!,$default:String!){
repository(owner:$owner,name:$name){
ref(qualifiedName:$ref){target{... on Commit{message}} compare(headRef:$default){behindBy}}
pullRequests(headRefName:$branch,last:20){nodes{url state body viewerDidAuthor isCrossRepository}}}}"""
# What pr-flow found that is no fault of the PR's own checks, approvals or conflicts.
WHY = {"green": "no check has reported on it, and nothing says whether one still will: look at it on GitHub",
       "other-base": "it aims at another branch than the default one",
       "brings-others": "it would also land another open pull request, one that your yes does not cover",
       "not-landed": "GitHub calls it merged, but does not show it on the default branch"}
HELD = "everything is paused"
GOES_ON = ("the same command goes on from here. One that lands without asking may first need its checks, and a quarter "
           "of an hour after its last push: `software-factory alone` lists it again then")
CONFIG = """[remote "origin"]
	url = https://github.com/{repo}.git
	promisor = true
	partialclonefilter = blob:none
[credential]
	helper =
	helper = !gh auth git-credential
"""
NO_FILES = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"   # git's own name for a folder without files


class Paused(Exception):
    """Everything is paused, so nothing more happens. Holds the addresses of the PRs that pr-flow was landing then, the
    one that joins them first."""


def go_on():
    if pauses.everything():
        raise Paused()


def patient(ask):
    """The same question or change, made again for a minute while GitHub does not answer: hours of waiting for checks
    may hang on one answer. Only for what may be done twice."""
    def answer(*args):
        for left in reversed(range(LOOKS)):
            try:
                return ask(*args)
            except ship.Fail as e:
                if not left or "try again" not in str(e) or "HTTP 4" in str(e):
                    raise
            time.sleep(PAUSE)
    return answer


glance = patient(lambda urls: my_prs.ask_for(urls, LOOK))
reread, read, change = patient(my_prs.reread_alone), patient(ship.read), patient(ship.run)


def agreed(number):
    """The PRs that the yes with this number lands, as `yes` noted them. `alone`: that no yes named it (alone.py)."""
    note = yes.numbered(number)
    lands = [{**one, "alone": True} if note.get("alone") else one for one in note.get("lands", ())]
    if not lands or "after" not in lands[0]:   # version 0.1.0 noted no order, and gave its notes no number
        raise ship.Fail(f"there is no yes {number} that lands something: `software-factory yes` prints the number")
    return lands


def paths(compared):
    """The files of a compare, a renamed one with both its names."""
    return {file[key] for file in compared["files"] for key in ("filename", "previous_filename") if key in file}


def number_of(url):
    return url.rpartition("/")[2]


def only_merges_on(pr, commit):
    """Whether nothing but merges lies on top of `commit`, up to the PR's newest one."""
    parents = {node["commit"]["oid"]: node["commit"]["parents"]["nodes"] for node in pr["commits"]["nodes"]}
    at = pr["headRefOid"]
    while at != commit and len(parents.get(at, ())) > 1:
        at = parents[at][0]["oid"]
    return at == commit


def stop(number, _):
    """For Ctrl-C, or whoever ends this command: nothing more happens. pr-flow goes first, or it would still merge."""
    for flow in RUNNING.copy():
        flow.terminate()
    try:
        print(f"stopped. What has landed stays, and {GOES_ON}", flush=True)
    finally:   # also when the terminal that would show it is gone
        os._exit(128 + number)   # `exit` would wait for the other repos


class Repo:
    """The PRs of one repo, `prs`: {url: its entry in the note}, lower ones first. `ends`: {url: why it did not land, ""
    when it did} of those that are through, at first those of the rounds before (`land`)."""

    def __init__(self, name, prs, ends, number, mine):
        self.name, self.branch, self.its = name, f"land/{number}", facts.of(name, mine)
        self.wrong = yes.mistake(name, self.its, mine)
        self.prs, self.ends = {one["url"]: one for one in prs}, {**ends}
        self.aimed = {}   # {url: the branch it aimed at} of those that `merge_joined` aimed at the default branch

    def run(self):
        """`ends`, with all its PRs."""
        try:
            if self.wrong:
                raise ship.Fail(self.wrong)
            with self.turn(), tempfile.TemporaryDirectory() as self.folder:
                lower = [other for one in self.prs.values() for other in one["after"]]   # also of other repos
                now = self.look(list(dict.fromkeys([*self.prs, *lower])))
                self.default = next(iter(now.values()))["baseRepository"]["defaultBranchRef"]["name"]
                self.heads = {url: pr["headRefName"] for url, pr in now.items()}
                self.furnish()
                try:
                    failed = len(self.prs) > 1 and self.together(now)
                    for url in self.prs:
                        if url not in self.ends:
                            self.alone(url, failed)
                except Paused as e:
                    self.leave(e.args)
        except ship.Fail as e:
            for url in self.prs:
                self.ends.setdefault(url, str(e))
        its = {url: why for url, why in self.ends.items() if repo_of(url) == self.name}
        landed = [url for url, why in its.items() if not why]
        missed = [f"{names.ref(url)} ({why})" for url, why in its.items() if why]
        said = f"landed {self.refs(landed)}" if landed else "nothing landed"
        self.say(f"{said}. Not landed: {'; '.join(missed)}" if missed else said)
        return self.ends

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

    def short(self, url):
        """Its name inside its repo, on GitHub only: a user reads `names.ref`."""
        return f"#{number_of(url)}"

    def refs(self, urls):
        return yes.words_for([names.ref(url) for url in urls])

    def end(self, url, why=""):
        """One PR is through: it has landed, or stays behind because of `why`."""
        self.ends[url] = why
        self.say(f"{names.ref(url)} did not land ({why}): {url}" if why else f"landed {names.ref(url)}: {url}")

    def leave(self, landing):
        """Says of each PR that is not through how it stands, now that everything is paused. `landing`: what `Paused`
        holds. GitHub goes on with a merge that it was asked for, whatever becomes of pr-flow."""
        def ending(pr):
            if pr["state"] == "MERGED" and pr["baseRefName"] == self.default:
                return ""
            asked = pr["state"] == "OPEN" and (pr["isInMergeQueue"] or pr["autoMergeRequest"])
            return "GitHub was asked to merge it already, so it may still land" if asked else HELD

        left = [url for url in self.prs if url not in self.ends]
        now = self.look_until([*dict.fromkeys([*landing[:1], *left])],
                              lambda pr: pr["url"] not in landing[:1] or ending(pr) != HELD)
        for url in left:
            self.end(url, ending(now[landing[0] if url in landing else url]))

    # GitHub and pr-flow

    def look(self, urls, ask=glance):
        """What GitHub says of each now; with `reread` all that the list knows."""
        now = ask(urls)
        if gone := [url for url in urls if not now.get(url)]:
            raise ship.Fail(f"GitHub does not show {self.refs(gone)} any more")
        return now

    def look_until(self, urls, done):
        """What GitHub says of them once `done` holds for each, or after a minute."""
        for left in reversed(range(LOOKS)):
            now = self.look(urls)
            if not left or all(done(pr) for pr in now.values()):
                return now
            time.sleep(PAUSE)

    def tip(self, branch):
        """The newest commit of a branch."""
        return read("api", f"repos/{self.name}/git/ref/heads/{branch}")["object"]["sha"]

    def compare(self, old, new):
        """What `new` has that `old` lacks; its files are those that changed since the two last had a common commit."""
        return read("api", f"repos/{self.name}/compare/{quote(old)}...{quote(new)}?per_page=1")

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
        go_on()
        with subprocess.Popen(["pr-flow", "watch", url, "--timeout", str(LONGEST), *more], cwd=self.folder,
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              encoding="utf-8", errors="replace") as flow:
            RUNNING.add(flow)
            while True:
                try:
                    out, err = flow.communicate(timeout=GLANCE)
                    break
                except subprocess.TimeoutExpired:
                    if pauses.everything():
                        flow.terminate()
            RUNNING.discard(flow)
        if flow.returncode < 0 or flow.returncode > 128:
            if pauses.everything():
                raise Paused(*(word for word in (url, *more) if "--merge" in more and names.PULL.match(word)))
            raise SystemExit(f"pr-flow was stopped, so nothing more happens: {GOES_ON}")
        verdict = re.search(r"^pr-flow: watch (\S+)[^\n]*\n*\Z", out, re.M)
        if verdict and verdict[1] == "timeout":
            raise ship.Fail(f"GitHub is not through with {url} yet: start the same command again once it is")
        return verdict and verdict[1], err.rpartition("pr-flow: ")[2].partition("\n")[0]

    def lacks(self, url):
        """What stands between this PR and its merge now, in the words of the list, or ""."""
        pr = reread([url]).get(url)
        return self.written(pr) or yes.missing(pr, self.its) if pr and pr["state"] != "MERGED" else ""

    def written(self, pr):
        """What its text asks for since the yes, or "". Of the one that joins them the yes knew nothing. What lands
        without a yes waits for all that somebody wrote on it, also while its checks ran."""
        one = self.prs.get(pr["url"], {})
        said = ship.spoken(pr, self.its, yes.last_named(pr["url"])) if one.get("alone") else ()
        return yes.written(pr, one) or (f"first read {'; '.join(said)}" if said else "")

    def unmet(self, url):
        """What it lacks once its checks are through, in the words of the list, or "". pr-flow knows only what GitHub
        demands: neither the user's own settings nor what somebody wrote below it."""
        for _ in range(LOOKS // 2):   # for a quarter of an hour
            verdict, _ = self.pr_flow(url)
            lacks = self.lacks(url)
            if verdict == "green" and lacks.startswith(my_prs.PUSHED):
                return ""   # the list only goes by the time, and pr-flow has found out that no check will start
            # No verdict: GitHub could not be read for some minutes, and the checks may still run.
            if verdict not in (None, "green", "ci-green-awaiting-review") or not lacks.startswith(my_prs.NOT_YET):
                break
            time.sleep(30 * PAUSE)   # a check of `must_run` may start late, and pr-flow does not know that it has to
        return lacks

    def merge(self, url, commit, *more):
        """Has pr-flow land this commit, once nothing is `unmet`. Returns "" when it has landed, else why not."""
        for _ in range(TRIES):   # one failed read ends it, and so does a merge whose answer got lost
            verdict, refusal = self.pr_flow(url, "--merge", "--head", commit, *more)
            if verdict:
                break
            time.sleep(PAUSE)
        if verdict == "merged":
            return ""
        if verdict is None:
            more = (". Look at what came on top of that, such as a solved conflict: it needs a new yes, or, to land "
                    "without asking, `software-factory packet` in its worktree and then `software-factory alone`")
            return f'pr-flow says "{refusal}"{more if "not just the approved" in refusal else ""}'
        return WHY.get(verdict) or self.lacks(url) or f'pr-flow ended with "{verdict}"'

    def above(self, url, pr):
        """Whether it aims at the branch of one that lands before it."""
        return pr["state"] == "OPEN" and pr["baseRefName"] in {self.heads[one] for one in self.prs[url]["after"]}

    def aim(self, url, branch):
        # Not `gh pr edit`: it also asks for the old project boards, and many versions of gh fail on that.
        change("api", "-X", "PATCH", f"repos/{self.name}/pulls/{number_of(url)}", "-f", f"base={branch}")

    # One by one

    def alone(self, url, failed):
        """Lands one. `failed`: it did not land joined with others, and what is red together may be red after them."""
        go_on()
        one = self.prs[url]
        if below := [lower for lower in one["after"] if self.ends[lower]]:
            return self.end(url, f"it lands only after {self.refs(below)}, which did not land")
        try:
            if one["after"] and self.above(url, self.look([url])[url]):
                self.aim(url, self.default)
            pr = self.look_until([url], lambda pr: pr["state"] != "OPEN" or pr["mergeStateStatus"] != "UNKNOWN")[url]
            if pr["state"] == "OPEN" and only_merges_on(pr, one["sha"]) and self.old(pr, failed):
                self.refresh(url, pr["headRefOid"])
            # Also when it reads "merged": that may have been into another branch. And always the agreed commit: when
            # there is more on top of it, pr-flow finds out whether that is only the default branch.
            why = self.unmet(url) or self.merge(url, one["sha"])
        except ship.Fail as e:
            why = self.lacks(url) or str(e)
        self.end(url, why)

    def old(self, pr, failed):
        """Whether its checks have to run again: a file of it changed on the default branch since the two last had a
        common commit, one that the user calls `shared` left out, or GitHub takes only what is up to date. After joined
        ones that `failed`, any change counts."""
        there = self.compare(pr["headRefOid"], self.default)
        if not there["ahead_by"]:
            return False
        if failed or pr["mergeStateStatus"] == "BEHIND":
            return True
        its = self.compare(self.default, pr["headRefOid"])
        both = paths(there) & paths(its)
        return MOST_FILES in (len(there["files"]), len(its["files"])) or not both <= {*self.its["shared"]}

    def refresh(self, url, newest):
        """Has GitHub merge the default branch into it, on top of its `newest` commit."""
        try:
            ship.run("api", "-X", "PUT", f"repos/{self.name}/pulls/{number_of(url)}/update-branch",
                     "-f", f"expected_head_sha={newest}")
        except ship.Fail:
            if self.look([url])[url]["headRefOid"] == newest:
                raise   # else only the answer got lost
        pr = self.look_until([url], lambda pr: pr["headRefOid"] != newest)[url]
        if pr["headRefOid"] == newest:
            raise ship.Fail(f"GitHub did not bring it up to date with {self.default}: try again in a minute")
        self.say(f"{names.ref(url)} is brought up to date with {self.default}, its checks run again: {url}")

    # Joined

    def together(self, now):
        """Lands several joined, checked once. Returns whether that failed."""
        go_on()
        found = self.earlier() or self.join(now)
        if not found:
            return False
        joined, commit, urls = found
        self.say(f"{self.refs(urls)} are joined, to be checked once: {joined}")
        why = self.merge_joined(joined, commit, urls)
        failed = bool(why) and self.look([joined])[joined]["state"] != "MERGED"
        if failed:
            for url, branch in self.aimed.items():
                self.aim(url, branch)
            change("pr", "close", joined)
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
        """`unmet` and `merge` for the PR that joins these. pr-flow looks at that one only, so what somebody wrote on
        one of these, or did with it, is looked at here, and once more when the checks are through."""
        now = self.look([joined, *urls], reread)
        if now[joined]["state"] == "OPEN":
            if self.old(now[joined], False):   # joined by an earlier start
                return f"{self.default} has changed since they were joined"
            if against := self.against(now, urls):
                return against
            why = self.unmet(joined)
            now = self.look([joined, *urls], reread)
            if against := self.against(now, [joined]):
                # Said of all of them, or closed by somebody: one by one they would land over that.
                raise ship.Fail(f"on the one that joins them, {against}")
            if why := why or self.against(now, urls):
                return why
            for url in urls:
                if self.above(url, now[url]):   # else GitHub would not call it merged
                    self.aimed[url] = now[url]["baseRefName"]
                    self.aim(url, self.default)
        return self.merge(joined, commit, *(word for url in urls for word in ("--with", url)))

    def against(self, now, urls):
        """What somebody has against one of these, or "". Not that it was merged by hand meanwhile."""
        return next((f"{names.ref(url)}: {why}" for url in urls if now[url]["state"] != "MERGED"
                     and (why := self.written(now[url]) or yes.against(now[url], self.its))), "")

    def earlier(self):
        """What `join` gave to a start of this command before this one, or None."""
        owner, name = self.name.split("/")
        there = read("api", "graphql", "-f", f"query={EARLIER}", "-f", f"owner={owner}", "-f", f"name={name}",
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
                self.say(f"{names.ref(url)} conflicts with those before it, so it goes by itself after them: {url}")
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


def say_owed(landed):
    """Says what is still to do after these merges. Nothing does it because the text says so: they agreed to a step only
    as the list showed it."""
    try:
        now = my_prs.ask_for([one["url"] for one in landed], "body") if landed else {}
    except ship.Fail as e:
        return print(f"what the merged ones still need could not be read ({e}): software-factory list")
    for one in landed:
        url = one["url"]
        for step in lines.read(now[url]["body"], repo_of(url))["then"]:
            go = "They agreed to it: do it now, as it stands here" if step in one.get("then", ()) else (
                "Ask them before anybody does it")
            print(f"after the merge of {names.ref(url)}: {lines.code(step)}. {go}. "
                  f"Once it is done: software-factory done {names.full(url)}")


def land(number):
    """Whether all that the yes covers has landed."""
    fine, said = check.pr_flow()
    if not fine:
        raise ship.Fail(said)
    lands, ends = agreed(number), {}
    mine, left = settings.load(), lands
    while left:
        # One that lands after one of another repo goes in the next round. If a repo waited for another one during its
        # `turn`, two landings could wait for each other.
        repos = {}
        for one in left:
            its = repos.get(repo_of(one["url"]), [])
            if {*ends, *(lower["url"] for lower in its)}.issuperset(one["after"]):
                repos[repo_of(one["url"])] = [*its, one]
        with ThreadPoolExecutor(len(repos)) as pool:
            runs = [pool.submit(lambda name: Repo(name, repos[name], ends, number, mine).run(), name) for name in repos]
            # Woken each second for `stop`: Python calls it in this thread only, and another one may get the signal.
            while wait(runs, timeout=1).not_done:
                pass
            for through in [run.result() for run in runs]:
                ends |= through
        left = [one for one in left if one["url"] not in ends]
    if said := pauses.everything():
        print(f"{said}. What has landed stays, and after that {GOES_ON}")
    else:
        say_owed([one for one in lands if not ends[one["url"]]])
    return not any(ends.values())
