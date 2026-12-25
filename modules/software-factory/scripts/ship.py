"""What GitHub says about one pull request (PR): its checks, what people wrote and nobody answered, its approvals, and
whether a review has read its present code. `facts` is what `facts.of` gives for its repo. This file needs no other of
ours, so that each of them can raise `Fail`."""
import json
import os
import re
import subprocess
from pathlib import Path

TESTS = r"(^|/)(tests?|__tests__)/|(^|/)test_[^/]*$|_test\.[^/]*$|\.(spec|test|stories)\.[^/]*$"
PROSE = r"(^|/)\.wiki/|\.md$"
# Files whose lines do not make a PR big: pr-flow's NOT_SIMPLIFIED, copied, because pr-flow can't be imported.
NOT_COUNTED = re.compile(rf"{TESTS}|{PROSE}|\.lock$"
                         r"|(^|/)(package-lock\.json|npm-shrinkwrap\.json|pnpm-lock\.yaml|bun\.lockb|go\.sum)$")
# Files that change nothing that runs, so they need no review.
NOT_RUN = re.compile(rf"{TESTS}|{PROSE}|(^|/)conftest\.py$|(^|/)(__snapshots__|fixtures)/")
# An agent writes from your account, so the reply's wording, not its author, says that something is answered.
REPLIED = ("Fixed in", "Done in", "Not acting:")
# gh's bucket for each state (its pkg/cmd/pr/checks/aggregate.go); any other state, such as QUEUED, is pending.
BUCKETS = {"SUCCESS": "pass", "SKIPPED": "skipping", "NEUTRAL": "skipping", "ERROR": "fail", "FAILURE": "fail",
           "TIMED_OUT": "fail", "ACTION_REQUIRED": "fail", "STARTUP_FAILURE": "fail", "CANCELLED": "cancel"}
GONE = "`gh` is not installed: see https://cli.github.com, then run `gh auth login`"
GH = (2, 50)   # the first gh with every option used here
TOO_OLD = f"your `gh` is too old, {GH[0]}.{GH[1]} or newer is needed: see https://cli.github.com"
RUN_ID = re.compile(r"/actions/runs/(\d+)")
THREADS = """query($owner:String!,$name:String!,$number:Int!,$endCursor:String){repository(owner:$owner,name:$name){
pullRequest(number:$number){reviewThreads(first:100,after:$endCursor){pageInfo{hasNextPage endCursor}
nodes{isResolved isOutdated comments(last:1){nodes{author{login} body url}}}}}}}"""
# What to do about a failed call, by what gh says; the first that fits.
ADVICE = (("rate limit", "GitHub's limit is used up; it lets you read again within the hour"),
          ("auth login|Bad credentials", "run `gh auth login`"),
          ("", "try again in a minute"))


class Fail(Exception):
    """Something could not be read. The text is one line that says what to do."""


def run(*args):
    """What `gh` prints, or Fail."""
    gh = os.environ.get("SOFTWARE_FACTORY_GH", "gh")
    try:
        # "replace": a diff may hold bytes that are no UTF-8.
        p = subprocess.run([gh, *args], stdin=subprocess.DEVNULL, capture_output=True, timeout=60,
                           encoding="utf-8", errors="replace")
    except subprocess.TimeoutExpired:
        raise Fail("GitHub did not answer within a minute: try again") from None
    except OSError as e:
        raise Fail(GONE) from e
    if p.returncode:
        said = " ".join((p.stderr or p.stdout).split())[:300]
        if "unknown flag" in said:
            raise Fail(TOO_OLD)
        advice = next(do for words, do in ADVICE if re.search(words, said))
        raise Fail(f'GitHub could not be read, gh says "{said}": {advice}')
    return p.stdout


def read(*args):
    """The JSON that `gh` prints, or Fail."""
    out = run(*args)
    try:
        return json.loads(out)
    except ValueError as e:
        raise Fail(f"GitHub's answer can't be read, it starts with {out[:80]!r}: try again in a minute") from e


# Checks

def contexts(pr):
    """What the search gave of the checks on the PR's last commit: at most 100, also older runs of the same check."""
    commit = pr["commits"]["nodes"]
    rollup = commit and commit[0]["commit"]["statusCheckRollup"]
    return rollup["contexts"] if rollup else {"pageInfo": {"hasNextPage": False}, "nodes": []}


def rollup_checks(pr):
    """The checks on the PR's last commit, as `gh pr checks` lists them, from the fields of the search."""
    # Like gh, keep the newest per status name, and per check name, workflow and event.
    seen, found = set(), []
    for c in sorted(contexts(pr)["nodes"], key=lambda c: c.get("startedAt") or "", reverse=True):
        its_run = (c.get("checkSuite") or {}).get("workflowRun") or {}
        workflow = (its_run.get("workflow") or {}).get("name", "")
        key = (c["context"],) if c["__typename"] == "StatusContext" else (c["name"], workflow, its_run.get("event", ""))
        if key in seen:
            continue
        seen.add(key)
        state = c.get("state") or (c["conclusion"] if c.get("status") == "COMPLETED" else c.get("status")) or ""
        found.append({"name": c.get("name") or c["context"], "state": state, "bucket": BUCKETS.get(state, "pending"),
                      "description": c.get("description") or "", "link": c.get("detailsUrl") or "",
                      "workflow": workflow})
    return found


def listed_checks(pr):
    """The same from `gh pr checks`, for a PR with more checks than a search gives."""
    return read("pr", "checks", pr["url"], "--json", "name,state,bucket,description,link,workflow")


def every_check(pr):
    """The checks on the PR's last commit, those that were cancelled and repeated too."""
    return pr.get("listed") or rollup_checks(pr)


def newest_runs(pr):
    """{workflow name: (id, how it ended) of its newest run on the PR's last commit}."""
    runs = read("api", f"repos/{pr['repo']}/actions/runs?head_sha={pr['headRefOid']}&per_page=100")["workflow_runs"]
    return {r["name"]: (r["id"], BUCKETS.get((r["conclusion"] or "").upper(), "pending"))
            for r in sorted(runs, key=lambda r: r["id"])}


def aside(facts, name):
    """What you are told about a failed check that is not CI, or None for a CI check."""
    return next((say for start, say in facts["not_ci"].items() if name.startswith(start)), None)


def checks(pr, facts):
    """The checks on the last commit, and those that keep CI from green: failed, pending, missing (of `must_run`)."""
    found = [dict(c) for c in every_check(pr)]
    # A newer run of the workflow (a label or an edited text starts one) cancels the one before it. Its checks may not
    # be listed yet, so the cancelled one is pending until that run ends, then nothing. When that run was cancelled too
    # or has no such check, nobody ran it.
    cancelled = [c for c in found if c["bucket"] == "cancel"]
    newest = newest_runs(pr) if cancelled else {}
    ran = {(c["name"], c["workflow"]) for c in found if c["bucket"] != "cancel"}
    for c in cancelled:
        run_id, end = newest.get(c["workflow"], (0, ""))
        if (m := RUN_ID.search(c["link"])) and run_id > int(m[1]):
            if end == "pending":
                c["bucket"] = "pending"
            elif end != "cancel" and (c["name"], c["workflow"]) in ran:
                c["bucket"] = "replaced"
    found = [c for c in found if c["bucket"] != "replaced"]
    gated = [c for c in found if c["name"] not in facts["person_checks"] and c["name"] != facts["owed_by"]]
    failed = list(dict.fromkeys(
        c["name"] if c["state"] in ("FAILURE", "ERROR") else f"{c['name']} ({c['state'].lower().replace('_', ' ')})"
        for c in gated if c["bucket"] in ("fail", "cancel")))
    # The step you owe before the merge waits for you, so it is not running.
    step = (facts["before_merge"] or {}).get("unless")
    pending = list(dict.fromkeys(
        c["name"] for c in gated if c["bucket"] == "pending" and not (step and c["name"].startswith(step))))
    missing = [name for name in facts["must_run"] if not any(c["name"] == name for c in found)]
    return found, failed, pending, missing


# What people wrote

def review_threads(pr):
    """Every review thread of the PR, for one with more than a search gives."""
    owner, name = pr["repo"].split("/")
    pages = read("api", "graphql", "--paginate", "--slurp", "-f", f"owner={owner}", "-f", f"name={name}",
                 "-F", f"number={pr['number']}", "-f", f"query={THREADS}")
    return [node for page in pages for node in page["data"]["repository"]["pullRequest"]["reviewThreads"]["nodes"]]


def open_threads(threads):
    return [t for t in threads if not t["isResolved"] and not t["isOutdated"]]


def unanswered(threads, author):
    """URLs of the open, current review threads whose last comment is neither a reply nor the PR author's (`author`, a
    login): after either, the reviewer owes the next word. A thread GitHub marks outdated is answered by the code that
    moved past it."""
    last = [t["comments"]["nodes"][0] for t in open_threads(threads)]
    return [c["url"] for c in last
            if not c["body"].startswith(REPLIED) and (c.get("author") or {}).get("login") != author]


def replied(pr, login, at):
    """Whether a PR comment after `at` starts like a reply and names @`login`, not somebody whose name begins so."""
    named = re.compile(rf"@{re.escape(login)}(?![\w-])", re.I)
    return any(c["createdAt"] > at and c["body"].startswith(REPLIED) and named.search(c["body"])
               for c in pr["comments"])


def approvals(pr):
    """{login: their latest approving review}."""
    return {r["author"]["login"]: r for r in sorted(pr["reviews"], key=lambda r: r["submittedAt"] or "")
            if r["state"] == "APPROVED"}


def against(pr):
    """People whose last verdict on the PR is a request for changes."""
    verdicts = {r["author"]["login"]: r for r in sorted(pr["reviews"], key=lambda r: r["submittedAt"] or "")
                if r["state"] in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED") and r["author"]["__typename"] != "Bot"}
    return [f"@{login}" for login, r in verdicts.items() if r["state"] == "CHANGES_REQUESTED"]


def approval_notes(pr):
    """What people wrote in their last approval, each as `@login: "<text>"`: an approval owes no reply, so an ask inside
    one shows nowhere else. Leaves out a bare "lgtm" and one already replied to."""
    notes = {login: " ".join(r["body"].split()).replace("|", "/") for login, r in approvals(pr).items()
             if r["author"]["__typename"] != "Bot" and not replied(pr, login, r["submittedAt"])}
    return [f'@{login}: "{text if len(text) <= 120 else f"{text[:119]}…"}"' for login, text in notes.items()
            if re.search(r"\w", re.sub("lgtm", "", text, flags=re.I))]


def unanswered_top_level(pr, facts):
    """People whose comment on the PR, or whose review text (a comment or a request for changes), has no later reply
    that names them, nor a later approval of theirs. Neither is a thread, so `unanswered` never sees them. Not bots, not
    the PR's author, not a tool that writes from a person's account (`no_reply`)."""
    approved = {login: r["submittedAt"] for login, r in approvals(pr).items()}
    items = [(r, r["submittedAt"]) for r in pr["reviews"] if r["state"] in ("COMMENTED", "CHANGES_REQUESTED")]
    items += [(c, c["createdAt"]) for c in pr["comments"]]
    owed = []
    for item, at in items:
        login = item["author"]["login"]
        if (not item["body"].strip() or item["author"]["__typename"] == "Bot" or login == pr["author"]["login"]
                or login in facts["no_reply"]):
            continue
        if approved.get(login, "") <= at and not replied(pr, login, at):
            owed.append(f"@{login}")
    return list(dict.fromkeys(owed))


# Your own review of the code, by the skill dual-agent-pr-review

def reviews(pr):
    """(folder, the commit it read) of each finished review of the PR, oldest first."""
    runs = Path(os.environ.get("DUAL_REVIEW_RUNS") or Path.home() / ".claude/dual-review/runs")
    found = []
    for about in runs.glob(f"*-pr{pr['number']}-*/pr.json"):
        said = json.loads(about.read_text())
        # final.md is written last.
        if said["url"] == pr["url"] and (about.parent / "final.md").exists():
            found.append((about.parent, said["headRefOid"]))
    return sorted(found, key=lambda run: run[0].name[-15:])   # a folder's name ends in its start, YYYYmmdd-HHMMSS


def code_changes(patch):
    """{path: its added and removed lines} for each file of a diff that changes what runs."""
    files, path, inside = {}, "", False
    for line in patch.splitlines():
        if line.startswith("diff --git "):
            path, inside = line.rpartition(" b/")[2], False
            files[path] = []
        elif line.startswith("@@"):
            inside = True
        elif inside and line[:1] in ("+", "-"):
            files[path].append(line)
    return {path: lines for path, lines in files.items() if not NOT_RUN.search(path)}


def unreviewed(pr):
    """The files whose code differs from what the PR's newest finished review read, or None when none read it. Only
    added and removed lines count, so a rebase or a merge of the base is no change."""
    done = reviews(pr)
    if not done:
        return None
    folder, commit = done[-1]
    if commit == pr["headRefOid"]:
        return []
    was = code_changes((folder / "diff.patch").read_text(encoding="utf-8", errors="replace"))
    try:
        now = code_changes(run("pr", "diff", pr["url"]))
    except Fail as e:
        if "HTTP 406" not in str(e):
            raise
        return sorted(was)   # GitHub shows no diff this large: nobody can say what stayed the same
    return sorted(path for path in was | now if was.get(path) != now.get(path))


def asks_review(pr, facts):
    """Whether the PR's repo asks for a review of a change like this one."""
    code = pr["paths"] is None or any(not NOT_RUN.search(path) for path in pr["paths"])
    return code and (facts["review"] == "each" or facts["review"] == "big" and pr["big"])


def no_review(pr, facts):
    """Whether the PR's repo asks for a review that its present code has not had."""
    return asks_review(pr, facts) and unreviewed(pr) != []
