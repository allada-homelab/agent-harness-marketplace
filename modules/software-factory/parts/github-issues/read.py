"""The reader of the part `github-issues`: the open issues in the user's repos that are assigned to the user or to
nobody, and every issue in `known`, whatever its state and whoever's it is. When the settings name no repos: those in
the repos that the user owns, and those assigned to the user anywhere.

In a public repo anybody can write an issue. There one that nobody is assigned to is listed only when the user wrote
it; `said` counts the others. An archived repo has no work, so its issues are never listed.

A line of an issue's text that says what comes first, `Requires: #12`, counts as GitHub's own "blocked by" does. Whoever
wrote it, it can only hold the issue back.

A milestone never says `when`: GitHub does not know which one is the present one."""
import json
import re
import subprocess
import sys
from fnmatch import fnmatchcase

OWNERS = 15   # a search for more of them finds nothing, without an error
OPEN = "is:issue is:open archived:false"
FIND = "search(type:ISSUE_ADVANCED,query:"   # the plain ISSUE finds nothing when there are brackets, without an error
STARTED = ("In progress", "In review")   # two of GitHub's own statuses, which nobody can rename
PRIORITIES = {"Urgent": 1, "High": 2, "Medium": 3, "Low": 4}   # GitHub's own field, as every owner has it at first
ONE = "number state stateReason status{name} repository{nameWithOwner isArchived isInOrganization viewerPermission}"
EITHER = f"... on Issue{{{ONE}}} ... on PullRequest{{number state repository{{nameWithOwner}}}}"
ISSUE = """fragment I on Issue{ONE title url body authorAssociation viewerDidAuthor author{__typename login}
assignedActors(first:10){nodes{... on User{isViewer}}} milestone{title dueOn}
issueFieldValues(first:25){nodes{... on IssueFieldDateValue{value field{... on IssueFieldDate{name}}}
... on IssueFieldSingleSelectValue{value:name field{... on IssueFieldSingleSelect{name}}}}}
blockedBy(first:50){nodes{ONE}} issueDependenciesSummary{blockedBy}
subIssues(first:100){nodes{ONE}} subIssuesSummary{total completed}
closedByPullRequestsReferences(first:20,includeClosedPrs:true){nodes{url}}
comments(last:100){nodes{viewerDidAuthor body}}}""".replace("ONE", ONE)
# A line that says what comes first. It may be a list item or bold, and not a quote, code or ticked off.
FIRST = re.compile(r"^[^\w>`\n]*(?:\d+[.)][^\w>`\n]*)?(?:Requires|Depends on|Blocked by)[*_]*:(.*)", re.I | re.M)
NAME = re.compile(r"(?<![\w/.-])([\w.-]+/[\w.-]+)?#(\d{1,9})(?!\w)")
# What to do when GitHub gives no answer, by what it says; the first that fits.
ADVICE = (("resolve to a Repository", "mend that name under [groups] in your settings, or run `gh auth login` with an "
                                      "account that may see the repo"),
          ("rate limit", "GitHub's limit is used up, it lets you read again within the hour"),
          ("auth login|Bad credentials", "run `gh auth login`"),
          ("doesn't exist on type", "GitHub has changed, update the plugin or report it"),
          ("", "it is read again in a few minutes; `gh auth status` says whether you are signed in"))


class Fail(Exception):
    """Something could not be read. The text is one line that says what to do."""


def ask_github(query, **variables):
    """The data that GitHub answers. What stands under k0, k1 … was asked by a `known` key: it is null for one that is
    gone, or that the user may not see."""
    try:
        ran = subprocess.run(["gh", "api", "graphql", "--input", "-"], capture_output=True, encoding="utf-8",
                             input=json.dumps({"query": query, "variables": variables}))
    except FileNotFoundError:
        raise Fail("`gh` is not installed: see https://cli.github.com, then run `gh auth login`") from None
    try:
        answer = json.loads(ran.stdout)
    except ValueError:   # when nobody is signed in it prints none, when GitHub is down perhaps a web page
        answer = {}
    wrong = [e["message"] for e in answer.get("errors", ())
             if not (e.get("type") in ("NOT_FOUND", "FORBIDDEN") and re.match(r"k\d", str(e["path"][0])))]
    if wrong or not answer.get("data"):
        said = " ".join((wrong or [ran.stderr])[0].split())[:200]
        raise Fail(f'GitHub said "{said}": {next(do for words, do in ADVICE if re.search(words, said))}')
    return answer["data"]


def repository(name):
    owner, name = map(json.dumps, name.split("/"))
    return f"repository(owner:{owner},name:{name})"


def ask_for(names, fields, fragments=""):
    """{key: these fields of that issue or pull request}, without those that the user may not see."""
    asks = " ".join(f"k{i}:{repository(repo)}{{it:issueOrPullRequest(number:{number}){{{fields}}}}}"
                    for i, (repo, number) in enumerate(name.split("#") for name in names))
    got = ask_github(f"{{{asks}}} {fragments}")
    return {name: got[f"k{i}"]["it"] for i, name in enumerate(names) if got[f"k{i}"]}


def key(issue):
    return f"{issue['repository']['nameWithOwner']}#{issue['number']}"


def word(issue):
    return (issue.get("status") or {}).get("name") or issue["state"].capitalize()


def state(issue):
    if issue["state"] == "OPEN":
        return "started" if word(issue) in STARTED else "open"
    return "dropped" if issue.get("stateReason") in ("NOT_PLANNED", "DUPLICATE") else "done"


def by(issue):
    """Trusted is an author who may push: the user, where they may; in a repo of a person its owner and all whom they
    invited. In a repo of an organisation a MEMBER or a COLLABORATOR may be one who can only read."""
    author, repo = issue["author"], issue["repository"]
    if not author:
        return {"name": "ghost", "trusted": False}   # GitHub's name for an account that is gone
    if issue["viewerDidAuthor"]:
        may_push = repo["viewerPermission"] in ("ADMIN", "MAINTAIN", "WRITE")
    else:
        may_push = not repo["isInOrganization"] and issue["authorAssociation"] in ("OWNER", "COLLABORATOR")
    return {"name": author["login"], "trusted": may_push and author["__typename"] == "User"}


def first(seen, still_open):
    """These issues as needs. GitHub leaves out those that the user may not see, but counts how many are open."""
    found = [{"key": key(one), "state": state(one)} for one in seen]
    if (hidden := still_open - sum(one["state"] == "OPEN" for one in seen)) > 0:
        found.append({"key": f"{hidden} that GitHub does not show you", "state": "unknown"})
    return found


def in_text(issue):
    """The keys that its text says come first."""
    found = [f"{repo or issue['repository']['nameWithOwner']}#{number}"
             for line in FIRST.findall(issue["body"]) for repo, number in NAME.findall(line)]
    return [name for name in dict.fromkeys(found) if name != key(issue)]


def needs(issue, seen):
    """What blocks it, and its sub-issues that do not. `seen`: {key: the issue or pull request} of what texts name."""
    subs = issue["subIssuesSummary"]
    blockers = first(issue["blockedBy"]["nodes"], issue["issueDependenciesSummary"]["blockedBy"])
    named = [{"key": key(one), "state": state(one)} if (one := seen.get(name)) else {"key": name, "state": "unknown"}
             for name in in_text(issue)]
    blockers += [one for one in named if one not in blockers]
    return [*blockers, *({**one, "sub": True}
                         for one in first(issue["subIssues"]["nodes"], subs["total"] - subs["completed"])
                         if one not in blockers)]


def marks(issue):
    """What the first lines of the factory's own notes say, as words/note.md writes them. Only comments of the user's
    count: anybody can write one that looks the same."""
    first = [c["body"].partition("\n")[0].strip() for c in issue["comments"]["nodes"] if c["viewerDidAuthor"]]
    briefs = [line for line in first if line.startswith("**Factory brief**")]
    return [mark for mark, on in (("groomed", briefs), ("picked", any("Picked: " in line for line in briefs)),
                                  ("asks", "**Factory status** · asks" in first)) if on]


def item(issue, seen):
    assigned = [actor.get("isViewer", False) for actor in issue["assignedActors"]["nodes"]]   # an app is no viewer
    fields = {one["field"]["name"]: one["value"] for one in issue["issueFieldValues"]["nodes"] if one}
    milestone = issue["milestone"] or {}
    group = {"name": milestone.get("title"), "ends": (milestone.get("dueOn") or "")[:10]}
    out = {"key": key(issue), "title": issue["title"], "url": issue["url"], "state": state(issue), "word": word(issue),
           "by": by(issue), "repo": issue["repository"]["nameWithOwner"], "mine": any(assigned) if assigned else None,
           "marks": marks(issue), "needs": needs(issue, seen),
           "prs": [pr["url"] for pr in issue["closedByPullRequestsReferences"]["nodes"]],
           "priority": PRIORITIES.get(fields.get("Priority")), "due": fields.get("Target date"),
           "group": {name: value for name, value in group.items() if value} or None}
    return {name: value for name, value in out.items() if value is not None}


def search(owners, repos):
    """The query for a page of the issues to list. It also asks for each owner and repo by itself, because a search
    leaves out one that it can't find, without an error."""
    where = " OR ".join([*(f"org:{owner}" for owner in owners), *(f"repo:{repo}" for repo in repos)])
    here = f"({where})" if where else "user:@me"
    mine = f"{here} assignee:@me" if where else "assignee:@me"
    wanted = f"{OPEN} (({mine}) OR ({here} no:assignee (-is:public OR author:@me)))"
    others = f"{OPEN} {here} no:assignee is:public -author:@me"
    asks = [f"o{i}:repositoryOwner(login:{json.dumps(owner)}){{login}}" for i, owner in enumerate(owners)]
    asks += [f"r{i}:{repository(repo)}{{nameWithOwner hasIssuesEnabled}}" for i, repo in enumerate(repos)]
    return (f"query($after:String){{{' '.join(asks)} others:{FIND}{json.dumps(others)},first:1){{issueCount}} "
            f"found:{FIND}{json.dumps(wanted)},first:100,after:$after)"
            f"{{issueCount pageInfo{{hasNextPage endCursor}} nodes{{...I}}}}}} {ISSUE}")


def read(patterns, known):
    if "*/*" in patterns:
        patterns = []
    owners = list(dict.fromkeys(p.split("/")[0] for p in patterns if "*" in p))
    repos = [p for p in patterns if "*" not in p]
    if len(owners) > OWNERS:
        return {"error": f"your [groups] have patterns for {len(owners)} owners, and GitHub searches {OWNERS} at most: "
                         "name the repos of some of them one by one"}
    found, query, page = {}, search(owners, repos), {"hasNextPage": True, "endCursor": None}
    while page["hasNextPage"]:
        got = ask_github(query, after=page["endCursor"])
        found |= {key(issue): issue for issue in got["found"]["nodes"]}
        page = got["found"]["pageInfo"]
    for i, owner in enumerate(owners):
        if not got[f"o{i}"]:
            return {"error": f"GitHub knows no {owner}: mend that name under [groups] in your settings"}
    for i, repo in enumerate(repos):
        if (now := got[f"r{i}"]["nameWithOwner"]).lower() != repo.lower():   # a search does not know the old name
            return {"error": f"{repo} is called {now} now: write that under [groups] in your settings"}

    issues = {name: issue for name, issue in found.items() if not patterns   # a search does not know `octocat/he*`
              or any(fnmatchcase(name.partition("#")[0].lower(), p.lower()) for p in patterns)}
    said, total = [f"{len(issues)} open"], got["found"]["issueCount"]
    if len(found) < total:
        said.append(f"only {len(found)} of {total} could be read")   # a search gives 1000 at most
    if others := got["others"]["issueCount"]:
        said.append(f"not listed: {others} that others wrote in public repos")
    if off := [repo for i, repo in enumerate(repos) if not got[f"r{i}"]["hasIssuesEnabled"]]:
        said.append(f"issues are switched off in {', '.join(off)}")

    if more := [name for name in dict.fromkeys(known) if name not in issues]:
        its = ask_for(more, "...I", ISSUE).values()
        issues |= {key(one): one for one in its if one and not one["repository"]["isArchived"]}   # a pull request is {}
    named = dict.fromkeys(name for issue in issues.values() for name in in_text(issue) if name not in issues)
    seen = issues | (ask_for([*named], EITHER) if named else {})
    return {"items": [item(issue, seen) for issue in issues.values()], "whole": len(found) >= total,
            "said": "; ".join(said)}


def main(ask):
    try:
        return read(ask["repos"], ask["known"])
    except Fail as e:
        return {"error": f"{e}"}
    except (LookupError, TypeError, ValueError, AttributeError) as e:   # half a list would look like a quiet day
        return {"error": f"GitHub's answer has a form that this version can't read ({e!r:.150}): update the plugin, "
                         "or report it"}


if __name__ == "__main__":
    print(json.dumps(main(json.load(sys.stdin))))
