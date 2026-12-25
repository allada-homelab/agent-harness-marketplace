"""A small GitHub for the tests of `land`. Run as a program it is the `gh` that land.py and the real pr-flow call;
imported, `Hub` is one of its repos. The branches are in a real git repo, so every join and every conflict is git's own;
a JSON file beside it holds what only GitHub knows.

What it copies from GitHub, because `land` builds on it: a PR reads "merged" by itself once its base branch holds its
newest commit; one whose branch is deleted is closed; an update of a branch names the commit it expects."""
import fcntl
import json
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import unquote

NOW, HOUR_AGO = (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - ago)) for ago in (0, 3600))
WHO = ["-c", "user.name=Octo Cat", "-c", "user.email=octocat@example.com"]


class Refused(Exception):
    """What gh prints when GitHub says no."""


def put(file, value):
    """Writes it in one go: another process may read the file at this moment."""
    new = Path(f"{file}.new")
    new.write_text(json.dumps(value))
    new.replace(file)


class Hub:
    """One repo. As a context it is locked, and what changed in `st` is written at the end."""

    def __init__(self, root, name):
        self.name, self.dir, self.file = name, Path(root) / f"{name}.git", Path(root) / f"{name}.json"
        self.dead = False

    def __enter__(self):
        self.lock = open(f"{self.file}.lock", "w")
        fcntl.flock(self.lock, fcntl.LOCK_EX)
        self.st = json.loads(self.file.read_text())
        self.sync()
        return self

    def __exit__(self, *_):
        self.sync()
        put(self.file, self.st)
        self.lock.close()
        if self.dead:
            for process in {os.getppid(), os.getpgrp()}:   # pr-flow, and `land`, which leads the group
                os.kill(process, signal.SIGKILL)

    def create(self, **over):
        """`fails`: the sets of files with which the check `test` is red. `late`: {a check: how many reads it takes
        until it has passed; in the last of them it runs, before that it is not there}. `strict`: takes only what is
        up to date. `tidy`: deletes the branch of what it merged. `kill`: `land`, and the pr-flow it runs, die with
        their n-th write from now. `unknown`: how many reads until GitHub knows whether a PR can be merged. `deaf`:
        never calls a PR merged by itself. `pushed`: files somebody pushes right after an update, `instead`: right
        before it, so that GitHub gives it up; `brought`: a branch that somebody merges into it at that moment. `runs`:
        the check `slow` runs until this is changed. `no_ci`: no commit gets a check, and each was made just now.
        `queue`: a merge only puts a PR into the merge queue, where it stays.
        `then`: {number: what somebody does with that PR while the joined one is checked}."""
        self.dir.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "init", "-q", "--bare", str(self.dir)], check=True)
        for key in ("uploadpack.allowFilter", "uploadpack.allowAnySHA1InWant"):   # as GitHub does
            self.git("config", key, "true")
        self.file.write_text(json.dumps({
            "default": "main", "methods": ["merge", "squash", "rebase"], "fails": [], "late": {}, "strict": False,
            "tidy": False, "kill": 0, "unknown": 0, "deaf": False, "pushed": None, "instead": None,
            "brought": "", "runs": False, "no_ci": False, "queue": False, "then": {}, "prs": {}, "log": [], **over}))
        return self

    # git

    def git(self, *args, ok=(0,), stdin=None, env=None):
        p = subprocess.run(["git", "-C", str(self.dir), *WHO, *args], input=stdin, capture_output=True, text=True,
                           env={**os.environ, **(env or {})})
        if p.returncode not in ok:
            raise RuntimeError(f"git {' '.join(args)}: {p.stderr}")
        return p.stdout.strip() if p.returncode == 0 else ""

    def fixed(self, *args):
        """What git says of some commits, "" for no. It never changes, so it is asked once."""
        known, asked = self.st.setdefault("known", {}), " ".join(args)
        if asked not in known:
            known[asked] = self.git(*args, ok=(0, 1))
        return known[asked]

    def tip(self, branch):
        file = self.dir / "refs/heads" / branch
        return file.read_text().strip() if file.exists() else ""

    def holds(self, big, small):
        return self.fixed("merge-base", big, small) == small

    def files(self, commit):
        return self.fixed("ls-tree", "-r", "--name-only", commit).splitlines()

    def commit(self, branch, files, onto="", text="Work"):
        """One more commit on a branch, which starts at `onto` when it is new. A file of None is deleted."""
        parent = self.tip(branch) or (onto and self.git("rev-parse", onto))
        env = {"GIT_INDEX_FILE": str(self.dir / "test-index")}
        self.git("read-tree", *([parent] if parent else ["--empty"]), env=env)
        lines = [f"0 {'0' * 40}\t{path}" if body is None else
                 f"100644 {self.git('hash-object', '-w', '--stdin', stdin=body)}\t{path}"
                 for path, body in files.items()]
        self.git("update-index", "--index-info", stdin="\n".join(lines) + "\n", env=env)
        tree = self.git("write-tree", env=env)
        made = self.git("commit-tree", tree, *(["-p", parent] if parent else []), "-m", text)
        self.git("update-ref", f"refs/heads/{branch}", made)
        return made

    def join(self, into, commit, text, parents=2):
        """git's merge of `commit` into the tip `into`: the new commit, or "" for a conflict."""
        tree = self.git("merge-tree", "--write-tree", into, commit, ok=(0, 1))
        args = [word for parent in (into, commit)[:parents] for word in ("-p", parent)]
        return tree and self.git("commit-tree", tree, *args, "-m", text)

    # What GitHub knows

    def sync(self):
        for pr in self.st["prs"].values():
            if pr["state"] == "OPEN":
                pr["sha"] = self.tip(("fork/" if pr["fork"] else "") + pr["head"])
                if not pr["sha"] or not self.tip(pr["base"]):
                    pr["state"] = "CLOSED"
                elif self.holds(self.tip(pr["base"]), pr["sha"]) and not self.st["deaf"]:
                    pr["state"], pr["merged"] = "MERGED", self.tip(pr["base"])

    def open(self, number, head, base="main", **over):
        pr = {"head": head, "base": base, "state": "OPEN", "title": f"Work {number}", "body": "", "draft": False,
              "author": "octocat", "fork": False, "decision": None, "merged": None, "was": [], "threads": [],
              "comments": [], "queued": False, **over}
        self.st["prs"][str(number)] = pr
        self.sync()
        return self.url(number)

    def url(self, number):
        return f"https://github.com/{self.name}/pull/{number}"

    def write(self, *what):
        """One line in the log of what was changed; the caller may die right after GitHub did it."""
        self.st["log"].append(" ".join(map(str, what)))
        self.st["kill"] -= 1
        self.dead = self.st["kill"] == 0

    def checks(self, sha, reading=False):
        """[(name, whether it passed, None while it runs)] on a commit."""
        if self.st["no_ci"]:
            return []
        there = set(self.files(sha))
        found = [("test", not any(there.issuperset(bad) for bad in self.st["fails"]))]
        for name, reads in self.st["late"].items():
            if reads <= 0:
                found.append((name, True))
            elif reading:
                self.st["late"][name] -= 1
                found += [(name, None)] if reads == 1 else []
        found += [("slow", None)] if self.st["runs"] else []
        return found

    def standing(self, pr):
        base = self.tip(pr["base"]) or pr["sha"]
        if pr["state"] == "OPEN" and not self.fixed("merge-tree", "--write-tree", base, pr["sha"]):
            return "CONFLICTING", "DIRTY"
        if self.st["strict"] and not self.holds(pr["sha"], base):
            return "MERGEABLE", "BEHIND"
        return "MERGEABLE", "BLOCKED" if pr["decision"] == "REVIEW_REQUIRED" else "CLEAN"

    def commits(self, pr, contexts, last):
        """The `last` commits of a PR, with the checks of the newest one."""
        below = [f"^{base}"] if (base := self.tip(pr["base"])) and not self.holds(base, pr["sha"]) else []
        newest = self.fixed("rev-list", "--topo-order", "--parents", "-n", str(last if below else 1), pr["sha"], *below)
        found = [line.split() for line in reversed(newest.splitlines())]
        rollup = {"contexts": {"pageInfo": {"hasNextPage": False}, "nodes": contexts}}
        return {"nodes": [{"commit": {"oid": oid, "parents": {"nodes": [{"oid": parent} for parent in parents[:2]]},
                                      "statusCheckRollup": rollup}} for oid, *parents in found]}

    def node(self, number, reading=False, last=1):
        """One PR with every field that GraphQL is asked for."""
        pr, sha = self.st["prs"][number], self.st["prs"][number]["sha"]
        mergeable, state = self.standing(pr)
        base = self.fixed("merge-base", self.tip(pr["base"]) or sha, sha)
        changed = self.fixed("diff", "--name-only", base, sha).splitlines()
        parents = self.fixed("rev-list", "--parents", "-n", "1", sha).split()[1:]
        contexts = [{"__typename": "CheckRun", "name": name, "status": "IN_PROGRESS" if good is None else "COMPLETED",
                     "conclusion": {True: "SUCCESS", False: "FAILURE"}.get(good), "startedAt": HOUR_AGO,
                     "detailsUrl": "", "checkSuite": {"workflowRun": None}}
                    for name, good in self.checks(sha, reading)]
        return {
            "url": self.url(number), "number": int(number), "title": pr["title"], "body": pr["body"],
            "state": pr["state"], "isDraft": pr["draft"], "isCrossRepository": pr["fork"],
            "viewerDidAuthor": pr["author"] == "octocat", "headRefName": pr["head"], "headRefOid": sha,
            "isInMergeQueue": pr["queued"], "autoMergeRequest": None, "baseRefName": pr["base"],
            "createdAt": HOUR_AGO, "mergeable": mergeable, "mergeStateStatus": state,
            "reviewDecision": pr["decision"], "additions": 1, "deletions": 0, "author": {"login": pr["author"]},
            "labels": {"nodes": []}, "reviews": {"nodes": []}, "comments": {"nodes": pr["comments"]},
            "baseRepository": {"nameWithOwner": self.name, "viewerPermission": "ADMIN", "marker": None,
                               "mergeCommitAllowed": "merge" in self.st["methods"],
                               "defaultBranchRef": {"name": self.st["default"], "refUpdateRule": None,
                                                    "rules": {"nodes": []}}},
            "reviewThreads": {"pageInfo": {"hasNextPage": False}, "nodes": pr["threads"]},
            "files": {"totalCount": len(changed),
                      "nodes": [{"path": path, "additions": 1, "deletions": 0} for path in changed]},
            "commits": self.commits(pr, contexts, last),
            "history": {"totalCount": 1, "nodes": [{"commit": {
                "oid": sha, "committedDate": NOW if self.st["no_ci"] else HOUR_AGO, "messageHeadline": "Work",
                "author": {"name": "Octo Cat"},
                "parents": {"totalCount": len(parents)}}}]},
            "first": {"nodes": [{"commit": {"author": {"name": "Octo Cat"}}}]}}

    # What gh is asked

    def aim(self, pr, base):
        pr["was"].append(pr["base"])
        pr["base"] = base

    def land(self, number, method):
        """GitHub's own merge of a PR into its base."""
        pr = self.st["prs"][number]
        mergeable, state = self.standing(pr)
        base = self.tip(pr["base"])
        if method not in self.st["methods"]:
            raise Refused(f"GraphQL: {method} merges are not allowed on this repository. (mergePullRequest)")
        if mergeable != "MERGEABLE" or state != "CLEAN" or pr["draft"] or pr["state"] != "OPEN":
            raise Refused(f"GraphQL: Pull Request is not mergeable: {state} (mergePullRequest)")
        made = self.join(base, pr["sha"], f"Merge pull request #{number}", parents=2 if method == "merge" else 1)
        self.git("update-ref", f"refs/heads/{pr['base']}", made)
        pr["state"], pr["merged"] = "MERGED", made
        if self.st["tidy"]:
            for other in self.st["prs"].values():
                if other["base"] == pr["head"]:
                    self.aim(other, pr["base"])
            self.git("update-ref", "-d", f"refs/heads/{pr['head']}")

    def rest(self, method, path, given):
        """GitHub's REST API, below repos/<owner>/<name>/."""
        if m := re.fullmatch(r"compare/(.+?)\.\.\.([^?]+)\?per_page=1", path):
            old, new = (self.tip(unquote(name)) or unquote(name) for name in m.groups())
            common = self.git("merge-base", old, new)
            files = []
            for line in self.git("diff", "-M", "--name-status", common, new).splitlines():
                kind, *names = line.split("\t")
                files.append({"filename": names[-1], **({"previous_filename": names[0]} if kind[0] == "R" else {})})
            return {"ahead_by": len(self.git("rev-list", f"{old}..{new}").split()), "files": files[:300]}
        if m := re.fullmatch(r"git/ref/heads/(.+)", path):
            return {"object": {"sha": self.tip(m[1])}}
        if path == "git/refs":
            if self.git("rev-parse", "-q", "--verify", given["ref"], ok=(0, 1)):
                raise Refused("gh: Reference already exists (HTTP 422)")
            self.git("update-ref", given["ref"], given["sha"])
            return self.write("branch", given["ref"].removeprefix("refs/heads/")) or {}
        if m := re.fullmatch(r"git/refs/heads/(.+)", path):
            if not self.tip(m[1]):
                raise Refused("gh: Reference does not exist (HTTP 422)")
            self.git("update-ref", "-d", f"refs/heads/{m[1]}")
            return self.write("delete", m[1])
        if path == "merges":
            if given["base"] == self.st["default"]:
                raise AssertionError("only pr-flow merges into the default branch")
            base = self.tip(given["base"])
            if self.holds(base, given["head"]):
                return None
            made = self.join(base, given["head"], given["commit_message"])
            if not made:
                raise Refused("gh: Merge conflict (HTTP 409)")
            self.git("update-ref", f"refs/heads/{given['base']}", made)
            self.write("join", next(n for n, pr in self.st["prs"].items() if pr["sha"] == given["head"]))
            return {"sha": made}
        if path == "pulls":
            number = str(max(map(int, self.st["prs"]), default=0) + 1)
            url = self.open(number, given["head"], given["base"], title=given["title"], body=given["body"])
            for other, change in self.st["then"].items():
                self.st["prs"][other].update(change)
            self.write("open", number, given["title"])
            return {"html_url": url}
        if (m := re.fullmatch(r"pulls/(\d+)/update-branch", path)) and method == "PUT":
            pr = self.st["prs"][m[1]]
            if given["expected_head_sha"] != pr["sha"]:
                raise Refused("gh: expected head sha didn’t match current head ref. (HTTP 422)")
            if self.st["instead"]:
                self.commit(pr["head"], self.st["instead"])
                return {"message": "Updating pull request branch."}
            if self.st["brought"]:
                made = self.join(pr["sha"], self.tip(self.st["brought"]), f"Merge branch '{self.st['brought']}'")
                self.git("update-ref", f"refs/heads/{pr['head']}", made)
                return {"message": "Updating pull request branch."}
            made = self.join(pr["sha"], self.tip(pr["base"]), f"Merge branch '{pr['base']}' into {pr['head']}")
            if not made:
                raise Refused("gh: merge conflict between base and head (HTTP 422)")
            self.git("update-ref", f"refs/heads/{pr['head']}", made)
            if self.st["pushed"]:
                self.commit(pr["head"], self.st["pushed"])
            self.write("update", m[1])
            return {"message": "Updating pull request branch."}
        if (m := re.fullmatch(r"pulls/(\d+)", path)) and method == "PATCH":
            if "body" in given:
                self.st["prs"][m[1]]["body"] = given["body"]
                self.write("text", m[1])
                return {}
            self.aim(self.st["prs"][m[1]], given["base"])
            self.write("aim", m[1])
            return {}
        raise AssertionError(f"the stand-in does not know {method} {path}")


def option(args, name):
    return args[args.index(name) + 1] if name in args else None


def graphql(root, given):
    query = given["query"]
    if "search(" in query:   # my_prs.look_for: the open or the merged PRs of some repos
        nodes = []
        every = [str(f.relative_to(root))[:-5] for f in Path(root).glob("*/*.json")]
        for name in re.findall(r"repo:(\S+)", given["q"]) or every:
            with Hub(root, name) as hub:
                nodes += [hub.node(n) for n, pr in hub.st["prs"].items()
                          if f"is:{pr['state'].lower()}" in given["q"] and pr["author"] == "octocat"]
        return [{"data": {"search": {"nodes": nodes}}}]
    if "resource(url:" in query:   # my_prs.ask_for
        data = {}
        for key, name, number in re.findall(r'(p\d+):resource\(url:"https://github\.com/([^"]+)/pull/(\d+)"', query):
            with Hub(root, name) as hub:
                last = 20 if "commits(last:20)" in query else 1
                data[key] = hub.node(number, "statusCheckRollup" in query, last) if number in hub.st["prs"] else None
                if data[key] and hub.st["unknown"] > 0 and "mergeStateStatus" in query:
                    data[key]["mergeStateStatus"] = "UNKNOWN"
                    hub.st["unknown"] -= 1
        return {"data": data}
    if "BASE_REF_CHANGED_EVENT" in query:   # pr-flow's: the branches it targeted before
        with Hub(root, f"{given['o']}/{given['r']}") as hub:
            events = [{"was": base} for base in hub.st["prs"][given["n"]]["was"]]
        return {"data": {"repository": {"pullRequest": {"timelineItems": {"nodes": events}}}}}
    if "HEAD_REF_FORCE_PUSHED_EVENT" in query:   # pr-flow's: what a branch held. Here nobody force-pushes
        with Hub(root, f"{given['o']}/{given['r']}") as hub:
            prs = [{**hub.node(n), "timelineItems": {"nodes": []}}
                   for n, pr in hub.st["prs"].items() if pr["head"] == given["b"]]
        return {"data": {"repository": {"pullRequests": {"nodes": prs}}}}
    if "pullRequests(headRefName:" in query:   # land.py's EARLIER
        with Hub(root, f"{given['owner']}/{given['name']}") as hub:
            tip, main, ref = hub.tip(given["branch"]), hub.tip(given["default"]), None
            if tip:
                own = len(hub.git("rev-list", f"{main}..{tip}").split())
                ref = {"target": {"message": hub.git("log", "-1", "--format=%B", tip)}, "compare": {"behindBy": own}}
            prs = [hub.node(n) for n, pr in hub.st["prs"].items() if pr["head"] == given["branch"]]
        return {"data": {"repository": {"ref": ref, "pullRequests": {"nodes": prs}}}}
    if "reviewThreads(" in query:   # pr-flow's
        with Hub(root, f"{given['o']}/{given['r']}") as hub:
            threads = [{"id": "T", "path": "a.py", "line": 1, "originalLine": 1, **thread}
                       for thread in hub.st["prs"][given["n"]]["threads"]]
        there = {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": threads}
        return {"data": {"repository": {"pullRequest": {"reviewThreads": there}}}}
    if "isInMergeQueue" in query:
        with Hub(root, f"{given['o']}/{given['r']}") as hub:
            pr = hub.st["prs"][given["n"]]
        return {"data": {"repository": {"pullRequest": {
            "state": pr["state"], "isInMergeQueue": pr["queued"], "mergeQueueEntry": None, "autoMergeRequest": None}}}}
    if "allowedMergeMethods" in query:   # pr-flow's: here no branch has rules of its own
        with Hub(root, f"{given['o']}/{given['r']}") as hub:
            allowed = {f"{method}{'Merge' if method != 'merge' else 'Commit'}Allowed": method in hub.st["methods"]
                       for method in ("merge", "squash", "rebase")}
        return {"data": {"repository": {**allowed, "ref": None}}}
    if "history(first:10)" in query:
        return {"data": {"repository": {"ref": {"target": {"history": {"nodes": []}}}}}}
    raise AssertionError(f"the stand-in does not know this question: {query}")


def api(root, args):
    if args[1:] == ["user", "--jq", ".login"]:
        return "octocat"
    fields = [args[i + 1] for i, word in enumerate(args) if word in ("-f", "-F")]
    given, jq = dict(field.split("=", 1) for field in fields), option(args, "--jq")
    path = next(word for word in args[1:] if word == "graphql" or word.startswith("repos/"))
    if path == "graphql":
        return graphql(root, given)
    _, owner, name, rest = path.split("/", 3)
    with Hub(root, f"{owner}/{name}") as hub:
        if rest.startswith(("branches/", "rules/branches/")):
            return ""   # no check is required
        if rest.startswith("actions/runs?"):
            return str(int(not hub.st["no_ci"])) if jq == ".total_count" else []
        if rest.startswith("compare/") and jq:   # pr-flow's
            branch, sha = rest.removeprefix("compare/").partition("?")[0].split("...")
            tip = hub.tip(unquote(branch)) or branch
            if jq == ".status":
                return "behind" if hub.holds(tip, sha) else "diverged"
            return hub.git(*(["merge-base", tip, sha] if "merge_base" in jq else ["rev-list", f"{tip}..{sha}"]))
        out = hub.rest(option(args, "-X") or ("POST" if fields else "GET"), rest, given)
        return "" if out is None else out


def lost(root, asked):
    """"before" or "after" when this call is one that `lose` in test_software_factory_land.py named: GitHub does not
    answer it, and has not done or has done what it asks for. Else ""."""
    place = Path(root) / "lose.json"
    if not place.exists():
        return ""
    with open(f"{place}.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        one = json.loads(place.read_text())
        log = [line for file in Path(root).glob("*/*.json") for line in json.loads(file.read_text())["log"]]
        if (one["times"] <= 0 or not re.search(one["call"], asked, re.S)
                or not any(line.startswith(one["since"]) for line in ["", *log])):
            return ""
        one["skip"] -= 1
        one["times"] -= one["skip"] < 0
        put(place, one)
    return one["when"] if one["skip"] < 0 else ""


def program(root, args):
    if args[0] == "api":
        return api(root, args)
    if args[0] == "event":
        raise Refused("unknown command")
    if args[:2] == ["repo", "view"]:
        with Hub(root, args[2]) as hub:
            return hub.st["default"]
    if args[:2] == ["run", "view"]:
        return ""
    if args[:2] == ["pr", "list"]:
        here = ["git", "config", "--get", "remote.origin.url"]   # without -R, gh goes by the folder it runs in
        repo = option(args, "-R") or subprocess.run(here, check=True, capture_output=True, text=True).stdout.strip()
        with Hub(root, repo.removeprefix("https://github.com/").removesuffix(".git")) as hub:
            found = [hub.node(n) for n, pr in hub.st["prs"].items() if pr["state"] == option(args, "--state").upper()
                     and pr["base"] == (option(args, "--base") or pr["base"])]
        return "\n".join(pr["url"] for pr in found) if "--jq" in args else found
    name, number = re.fullmatch(r"https://github\.com/([^/]+/[^/]+)/pull/(\d+)", args[2]).groups()
    with Hub(root, name) as hub:
        pr, verb = hub.st["prs"][number], args[1]
        if verb == "view":
            if "--jq" in args:
                return pr["merged"] or ""
            node = hub.node(number)
            checks = node["commits"]["nodes"][0]["commit"]["statusCheckRollup"]["contexts"]["nodes"]
            return {**node, "statusCheckRollup": [{**check, "workflowName": "CI"} for check in checks]}
        if verb == "merge":
            if pr["sha"] != option(args, "--match-head-commit"):
                raise Refused("GraphQL: Head branch was modified. Review and try the merge again. (mergePullRequest)")
            if hub.st["queue"]:
                pr["queued"], verb = True, "queue"
            else:
                hub.land(number, next(m for m in ("merge", "squash", "rebase") if f"--{m}" in args))
        elif verb == "ready":
            pr["draft"] = False
        elif verb == "close":
            if pr["state"] == "MERGED":
                raise Refused("X Pull request can't be closed because it was already merged")
            pr["state"] = "CLOSED"
        else:
            raise AssertionError(f"the stand-in does not know {args}")
        hub.write(verb, number)
    return ""


if __name__ == "__main__":
    with open(Path(os.environ["HUB"]) / "asked.jsonl", "a") as f:
        f.write(json.dumps(sys.argv[1:]) + "\n")
    when = lost(os.environ["HUB"], " ".join(sys.argv[1:]))
    if when == "before":
        sys.exit("HTTP 502: Bad Gateway")
    try:
        answer = program(os.environ["HUB"], sys.argv[1:])
    except Refused as e:
        sys.exit(str(e))
    if when == "after":
        sys.exit("HTTP 502: Bad Gateway")
    print(answer if isinstance(answer, str) else json.dumps(answer))
