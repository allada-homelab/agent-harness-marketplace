"""Your open pull requests (PRs) from GitHub, and the next action on each: who has to act, and what they do. What is
special about a repo (its checks, who approves, a step before the merge) comes from `facts.of`. It only reads."""
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import NamedTuple
from urllib.parse import quote

import lines
import names
import ship
import tools
from settings import fits, load, scope

SEARCH = """query($q:String!,$endCursor:String){search(query:$q,type:ISSUE,first:100,after:$endCursor){
pageInfo{hasNextPage endCursor} nodes{... on PullRequest{FIELDS}}}}"""
# How PRs may land on the default branch: what the repo allows, and the rules that GitHub shows without admin rights.
LANDING = """mergeCommitAllowed defaultBranchRef{name refUpdateRule{requiresLinearHistory}
    rules(first:100){nodes{type parameters{... on PullRequestParameters{allowedMergeMethods}}}}}"""
# One search each, side by side: GitHub gives up on a question after ten seconds. For 75 PRs each of these takes it five
# to seven, and all of it in two searches eight. A search counts as if it found a hundred PRs with all that is asked of
# each: these take 2, 2 and 26 of the 5,000 points that GitHub gives an hour. With 50 threads the last one takes 56.
PARTS = (
    """url number title state isDraft body createdAt headRefName baseRefName headRefOid isCrossRepository
    additions deletions mergeable mergeStateStatus reviewDecision labels(first:100){nodes{name}}
    baseRepository{nameWithOwner viewerPermission LANDING
    marker:object(expression:"HEAD:.agents/deploys-on-merge"){... on Blob{text}}}""".replace("LANDING", LANDING),
    """url commits(last:1){nodes{commit{oid statusCheckRollup{contexts(first:100){pageInfo{hasNextPage endCursor}
    nodes{CHECK}}}}}}""".replace("CHECK", ship.CHECK),
    """url files(first:100){totalCount nodes{path additions deletions changeType}}
    history:commits(last:100){totalCount nodes{commit{oid committedDate messageHeadline author{name} parents{totalCount}}}}
    first:commits(first:1){nodes{commit{author{name}}}}
    author{login} reviews(last:100){nodes{author{__typename login} body state submittedAt url}}
    comments(last:100){nodes{author{__typename login} body createdAt updatedAt url}}
    reviewThreads(first:20){pageInfo{hasNextPage} nodes{isResolved isOutdated
    comments(last:1){nodes{author{login} body url}}}}""",
)
SESSION = re.compile(r"https://claude\.ai/code/(session_\w+)")
GHOST = {"__typename": "User", "login": "ghost"}   # GitHub's name for an account that is gone
CONFLICT = "conflicts with"
UNSURE = "GitHub is still working out whether it can be merged"
RUNS, NOT_RUN, PUSHED = "still running", "has not run yet", "pushed just now"
NOT_YET = (RUNS, NOT_RUN, PUSHED)   # how an action begins that only takes time


# Reading them

def look_for(what, fields):
    """{url: these fields of that PR} of those that the GitHub search `what` finds."""
    pages = ship.read("api", "graphql", "--paginate", "--slurp", "-f", f"query={SEARCH.replace('FIELDS', fields)}",
                      "-f", f"q=is:pr {what}")
    return {pr["url"]: pr for page in pages for pr in page["data"]["search"]["nodes"]}


def find(where):
    """Your open PRs that the GitHub search `where` finds."""
    with ThreadPoolExecutor() as pool:
        first, *others = pool.map(lambda fields: look_for(f"is:open author:@me archived:false {where}", fields), PARTS)
    # A PR that only some of them saw was opened or closed in between.
    urls = [url for url in first if all(url in part for part in others)]
    return [{key: value for part in (first, *others) for key, value in part[url].items()} for url in urls]


def ask_for(urls, fields):
    """{url: these fields of that PR, open or not}; None for one that GitHub does not show."""
    asked = " ".join(f"p{i}:resource(url:{json.dumps(url)}){{... on PullRequest{{{fields}}}}}"
                     for i, url in enumerate(urls))
    data = ship.read("api", "graphql", "-f", f"query={{{asked}}}")["data"]
    return {url: data[f"p{i}"] for i, url in enumerate(urls)}


def ask_each(urls, fields):
    """The same, without those that GitHub gives no answer for: one that the user may not see fails the question about
    all of them."""
    try:
        return ask_for(urls, fields)
    except ship.Fail:
        if len(urls) == 1:
            return {}
    with ThreadPoolExecutor() as pool:
        return {url: pr for one in pool.map(lambda url: ask_each([url], fields), urls) for url, pr in one.items()}


def author_of(node):
    return (node["commit"]["author"] or {}).get("name") or ""


def add_plain_keys(pr):
    """What one PR alone says, under the names the other scripts use."""
    base, files = pr["baseRepository"], pr["files"]
    pr["repo"], pr["default"] = base["nameWithOwner"], base["defaultBranchRef"]["name"]
    pr["marker"] = None if base["marker"] is None else base["marker"].get("text") or ""
    pr["labels"] = {label["name"] for label in pr["labels"]["nodes"]}
    pr["session"] = (SESSION.findall(pr["body"]) or [None])[-1]
    pr |= lines.read(pr["body"], pr["repo"])
    pr["reviews"], pr["comments"] = pr["reviews"]["nodes"], pr["comments"]["nodes"]
    for said in (pr, *pr["reviews"], *pr["comments"]):
        said["author"] = said["author"] or GHOST
    pr["approval"] = ship.approval_notes(pr)

    pr["paths"], pr["big"] = None, True
    if files and files["totalCount"] == len(files["nodes"]):
        code = [file for file in files["nodes"] if not ship.NOT_COUNTED.search(file["path"])]
        pr["paths"] = [file["path"] for file in files["nodes"]]
        pr["big"] = sum(file["additions"] + file["deletions"] for file in code) > 100

    first, commits = pr["first"]["nodes"], pr["history"]["nodes"]
    pr["first_author"] = author_of(first[0]) if first else ""
    pr["last_author"] = author_of(commits[-1]) if commits else ""
    # Not its merges: two PRs that share one share only what it brought in, such as the newest of the default branch.
    pr["shas"] = [node["commit"]["oid"] for node in commits if node["commit"]["parents"]["totalCount"] < 2]
    pr["pushed"] = commits[-1]["commit"]["committedDate"] if commits else pr["createdAt"]


def read_the_rest(pr):
    """What a search does not say or cuts off: old names of renamed files, commits before the last 100, threads
    after 20, checks after 100."""
    if pr["paths"] and any(file.get("changeType") == "RENAMED" for file in pr["files"]["nodes"]):
        files = ship.read("api", f"repos/{pr['repo']}/pulls/{pr['number']}/files?per_page=100")
        pr["paths"] += [file["previous_filename"] for file in files if "previous_filename" in file]
    if pr["history"]["totalCount"] > len(pr["history"]["nodes"]):   # the PR's own list of commits ends at 250
        pages = ship.read("api", "--paginate", "--slurp",
                          f"repos/{pr['repo']}/compare/{quote(pr['baseRefName'])}...{pr['headRefOid']}?per_page=100")
        pr["shas"] = [c["sha"] for page in pages for c in page["commits"] if len(c["parents"]) < 2]
    if pr["reviewThreads"]["pageInfo"]["hasNextPage"]:
        pr["reviewThreads"]["nodes"] = ship.review_threads(pr)
    if ship.contexts(pr)["pageInfo"]["hasNextPage"]:
        ship.contexts(pr)["nodes"] += ship.more_checks(pr)


def finish(prs):
    """The same PRs with all their plain keys, oldest first."""
    # GitHub works out whether a PR can merge only once somebody asks: the second time it knows.
    unknown = [pr["url"] for pr in prs if pr["state"] == "OPEN" and pr["mergeable"] == "UNKNOWN"]
    now = ask_for(unknown, "mergeable mergeStateStatus") if unknown else {}
    for pr in prs:
        pr.update(now.get(pr["url"]) or {})
        add_plain_keys(pr)
    with ThreadPoolExecutor() as pool:
        list(pool.map(read_the_rest, prs))

    repos = {pr["repo"] for pr in prs}
    for pr in prs:
        pr["ref"] = names.ref(pr["url"], repos)
    # A fork's branch may be called like one of the repo.
    branches = {(pr["repo"], pr["headRefName"]): pr["ref"] for pr in prs
                if pr["state"] == "OPEN" and not pr.get("isCrossRepository")}
    for pr in prs:
        pr["onto"] = None if pr["baseRefName"] == pr["default"] else branches.get((pr["repo"], pr["baseRefName"]))
    return sorted(prs, key=lambda pr: pr["createdAt"])


def settle(prs):
    """The same PRs. `after` keeps only what each still waits for: one that is open or, with `live`, that does not run
    yet. What no program can tell becomes a question."""
    import live   # it reads PRs with this file
    after, repos = [one for pr in prs for one in pr["after"]], {pr["repo"] for pr in prs}
    stands = live.standing(list(dict.fromkeys(one["url"] for one in after))) if after else {}
    landed = [stands[one["url"]][0] for one in after if one["live"] and not stands[one["url"]][1]]
    try:
        runs = live.runs(landed, load(), time.time()) if landed else {}
    except ship.Fail:   # a live check that does not answer
        runs = {}
    for pr in prs:
        named, pr["after"] = pr["after"], []
        for one in named:
            its, why = stands[one["url"]]
            url = its["url"] if its else one["url"]   # as GitHub writes it
            ref = names.ref(url, repos)
            how = runs.get(url, {}).get("state", "unknown") if one["live"] and not why else ""
            if its and its["state"] == "OPEN" or how in live.OWED:
                pr["after"].append({"url": url, "ref": ref, "live": one["live"]})
            elif why:
                pr["asks"].append(f"{one['line']} ({ref}: {why})")
            elif how == "unknown":
                pr["asks"].append(f"{one['line']} (nothing says whether {ref} runs)")
    return prs


def search(settings, group=None):
    """Your open PRs in the repos of a group, or of all groups that are on, oldest first. Raises ship.Fail."""
    patterns = settings.patterns(group)
    found = find(scope(patterns))
    # The search still finds a PR some seconds after its merge.
    return settle(finish([pr for pr in found if pr["state"] == "OPEN"
                          and (not patterns or fits(pr["baseRepository"]["nameWithOwner"], patterns))]))


def reread(urls):
    """{url: that PR as it is now}, also when it is merged or closed meanwhile; without one that GitHub no longer shows.
    Raises ship.Fail."""
    # The other open PRs of those repos too: one of these may be stacked on them.
    found = find(" ".join(f"repo:{repo}" for repo in dict.fromkeys("/".join(url.split("/")[3:5]) for url in urls)))
    if gone := [url for url in urls if url not in {pr["url"] for pr in found}]:
        found += filter(None, ask_for(gone, " ".join(PARTS)).values())
    return {pr["url"]: pr for pr in settle(finish(found)) if pr["url"] in urls}


def reread_alone(urls):
    """The same without the other PRs of those repos, so without a true `onto`: ten PRs take 3 points, and `reread`
    takes 29 (see PARTS)."""
    # Nor with `after`: whoever asks this keeps the order himself.
    return {pr["url"]: {**pr, "after": []} for pr in finish([*filter(None, ask_for(urls, " ".join(PARTS)).values())])}


# The next action

class Action(NamedTuple):
    who: str          # "agent" (Claude can do it), "you", or "others" (people or checks)
    action: str       # the sentence the list shows
    step: str = ""    # when nothing else is left: "draft", "merge", or what goes before it: "person_checks", "before_merge"


def approved(pr, facts):
    """Whether a PR has the approval it needs: the label its repo names, else GitHub's own decision, where none means
    that the repo asks for no review."""
    by = facts["approved_by"]
    return by[6:] in pr["labels"] if by.startswith("label:") else pr["reviewDecision"] in ("APPROVED", None)


def some(names):
    """The first three names, and how many more there are."""
    more = f" and {len(names) - 3} more" if len(names) > 3 else ""
    return f"{', '.join(names[:3])}{more}"


def some_threads(urls):
    """2 review threads: [1](…) [2](…)"""
    return f"{len(urls)} review thread{'s' if urls[1:] else ''}: {' '.join(f'[{n}]({url})' for n, url in enumerate(urls, 1))}"


def told(names):
    """`{what you are told: [the checks it is about]}` as one sentence."""
    return "; ".join(f"{say}: {', '.join(about)}" for say, about in names.items())


def next_action(pr, facts):
    """The Action of the first line that fits."""
    if pr["mergeable"] == "CONFLICTING":
        return Action("agent", f"{CONFLICT} {pr['baseRefName']}")
    checks, failed, pending, missing = ship.checks(pr, facts)
    # These catch every state of the checks that is not green, so all that follows sees green CI.
    fixable = [c for c in failed if ship.aside(facts, c) is None]
    if fixable:
        return Action("agent", f"red: {some(fixable)}")
    if failed:
        yours = {}
        for c in failed:
            yours.setdefault(ship.aside(facts, c), []).append(c)
        return Action("you", told(yours))
    if threads := ship.unanswered(pr["reviewThreads"]["nodes"], pr["author"]["login"]):
        links = " ".join(f"[{n}]({url})" for n, url in enumerate(threads, 1))
        return Action("agent", f"answer {len(threads)} review comment{'s' if threads[1:] else ''}: {links}")
    if people := ship.unanswered_top_level(pr, facts):
        return Action("agent", f"answer what {' and '.join(people)} wrote on it")
    if missing and (start := ship.label_to_start(pr, facts)):
        return Action("agent", f"add the label `{start}`: {some(missing)} has not run")
    # GitHub lists the first check some time after the push.
    just_pushed = not checks and time.time() - datetime.fromisoformat(pr["pushed"]).timestamp() < 300
    if pending:
        return Action("others", f"{RUNS}: {some(pending)}")
    if missing:
        return Action("others", f"{NOT_RUN}: {some(missing)}")
    if just_pushed:
        return Action("others", f"{PUSHED}, its checks have not started")
    state = pr["mergeStateStatus"]
    # GitHub also counts a cancelled check that a newer run replaced, which `checks` has no more.
    if state == "UNSTABLE" and all(c["bucket"] in ("pass", "skipping") for c in ship.rollup_checks(pr)):
        return Action("you", "a workflow that GitHub leaves out of the checks has not passed, it may wait for an approval: "
                             "look at its page")
    asks = lines.asked(pr["asks"]) if pr["asks"] else ""
    if pr["isDraft"]:
        return Action("you", f"a finished draft; {asks}" if asks else "a finished draft", "draft")
    if asks:
        return Action("you", asks)
    if pr["reviewDecision"] == "CHANGES_REQUESTED":
        # What they wrote is answered, or a line above had said so. GitHub waits for their next review.
        if people := ship.against(pr):
            return Action("others", f"waits for {' and '.join(people)} to look again")
        return Action("agent", "a review asks for changes: make what is missing, then ask for a new look")
    ok = approved(pr, facts)
    owed_by = next((c for c in checks if c["name"] == facts["owed_by"]), {})
    review = f"waits for a review{': ' if owed_by.get('description') else ''}{owed_by.get('description') or ''}"
    clear = {}
    for c in checks:
        if c["name"] in facts["person_checks"] and c["bucket"] not in ("pass", "skipping"):
            said = f" ({c['description']})" if c["description"] else ""
            clear.setdefault(facts["person_checks"][c["name"]], []).append(f"{c['name']}{said}")
    if clear:
        return Action("you", told(clear), "person_checks") if ok else Action("you", f"{told(clear)}; {review}")
    if not ok:
        return Action("others", review)
    if pr["baseRepository"]["viewerPermission"] in ("READ", "TRIAGE"):
        return Action("others", "only somebody with write access to the repo can merge it")
    # The one place a PR's code is held to a review: never while it is being built.
    if ship.asks_review(pr, facts) and (changed := tools.unreviewed(pr)):
        return Action("agent", f"changed after its review: review it again ({some(changed)})")
    # All of these are answered, or a line above had said so, but pr-flow lands over none that is open.
    last = [thread["comments"]["nodes"][0] for thread in ship.open_threads(pr["reviewThreads"]["nodes"])]
    if done := [c["url"] for c in last if c["body"].startswith(ship.REPLIED) or "?" not in c["body"]]:
        return Action("agent", f"finish and close {some_threads(done)}")
    if last:
        return Action("others", f"waits for an answer in {some_threads([c['url'] for c in last])}")
    if first := lines.runs_first(pr):
        return Action("others", first)
    first = facts["before_merge"]
    if (first and any(c["name"].startswith(first["when"]) for c in checks)
            and not any(c["name"] == first["unless"] and c["bucket"] == "pass" for c in checks)):
        return Action("you", f"approved and green: {first['say']}", "before_merge")
    if state not in ("CLEAN", "HAS_HOOKS", "UNSTABLE"):
        # The repo's own label is there, yet branch protection still wants a person's approval.
        if pr["reviewDecision"] == "REVIEW_REQUIRED":
            label = facts["approved_by"].partition(":")[2].replace("-", " ")
            return Action("others", f"waits for a review: {label}, but GitHub still wants an approval")
        if state == "UNKNOWN":
            return Action("others", UNSURE)
        if state == "BEHIND":
            return Action("agent", f"GitHub wants the newest {pr['baseRefName']} in it first")
        return Action("you", f"GitHub does not let it merge ({state.lower()}): look at its page")
    return Action("you", "could merge now", "merge")
