"""Whether the user's merged pull requests (PRs) run yet. Merged is not live: a deploy may start hours later, or fail.

Only a live check knows what runs: the program of the part that `live` names for a repo (parts/README.md). It
gives each PR a state: `waiting`, `failed` (so did the last deploy that carried it), `live`, `none` (nothing to deploy)
or `unknown` (it deploys, but the check can't see all of it run).

Git says what has landed, not the word "merged" on GitHub: a PR landed when the default branch has the commit that
GitHub names as its merge commit, else its own last one. So one that went into another PR's branch has not landed yet,
and one that came in with a joined branch has, also when it reads "closed". Only PRs closed within WINDOW are looked
for: where a branch lands later than that, its own PR stands for those that went into it.

`refresh` runs on each poll of the watcher and keeps live.json:

  {"parts": {"my-deploys": {
      "read", "keep",              when it last answered, and what it wants to be told again
      "failing": {id: {            only while there is any. One is the part's name: it gives no answer at all. The
        "error", "since", "at"}}}},   others are the texts of what it can't read, beside its answers. When it first and
                                   last was so
   "prs": {"https://github.com/octocat/hello/pull/7": {
      "title", "url", "files",     its first 100 files
      "sha", "merged",             the commit of the default branch's own line that brought it in, and when
      "state", "say"}},            the check's answer
   "elsewhere": ["<commit>"],      of closed PRs: the default branch did not have it when it was looked for
   "news": {id: {"at", "line"}}}   what the watcher says: see `changed`. What is already so when a check answers for the
                                   first time is no news

A PR that landed is followed for WINDOW after it was closed, and then until it runs."""
import argparse
import time
from datetime import UTC, datetime

import evidence
import facts
import my_prs
import names
import parts
import settings
import ship
import store
import table

WINDOW = 7 * 24 * 3600
NEWS_FOR = 4 * 24 * 3600   # a weekend's quiet mode fits in it
FAILING = 1800             # a check that has failed for this long is said
SETTLED = 600              # GitHub's answers can differ for a moment after a merge
OWED = ("waiting", "failed")
UNASKED = "its live check has not answered yet"
FIELDS = """url title state baseRefName files(first:100){nodes{path}} mergeCommit{oid committedDate}
commits(last:1){nodes{commit{oid committedDate}}} baseRepository{defaultBranchRef{name}}"""
HISTORY = """query($owner:String!,$name:String!,$from:String!,$since:GitTimestamp!,$after:String){
repository(owner:$owner,name:$name){object(expression:$from){... on Commit{history(first:100,since:$since,after:$after){
pageInfo{hasNextPage endCursor} nodes{oid committedDate parents(first:10){nodes{oid}}}}}}}}"""


def iso(t):
    """As GitHub writes a time, so that the two compare."""
    return datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def repo_of(url):
    return names.PULL.match(url)[1]


def checks(mine):
    """{repo or pattern: the part that the settings name as its live check}."""
    return {name: its["live"] for _, tables in mine.tables for name, its in tables.items()
            if table.is_part(its.get("live"))}


def check_of(repo, mine):
    """The part whose live check covers a repo of the user's list, or None."""
    return facts.of(repo, mine)["live"] if mine.lists(repo) else None


# What has landed

def closed(mine, now):
    """{url: the PR} for the user's PRs of the last days, merged or not, in the repos with a live check."""
    if not (where := checks(mine)):
        return {}
    found = my_prs.look_for(f"is:closed author:@me closed:>={iso(now - WINDOW)[:10]} {settings.scope(where)}", FIELDS)
    return {url: pr for url, pr in found.items() if check_of(repo_of(url), mine)}


def commit_of(pr):
    """The commit that says where a PR went, or None for one without any."""
    own = pr["commits"]["nodes"]
    return pr["mergeCommit"] or (own[0]["commit"] if own else None)


def on_default(repo, commits):
    """Those of `commits` that the repo's default branch has. Asks for the second of each, however long ago."""
    if not commits:
        return set()
    owner, name = repo.split("/")
    asks = " ".join(f'c{one["oid"]}:history(first:100,since:"{one["committedDate"]}",until:"{one["committedDate"]}")'
                    "{nodes{oid}}" for one in commits)
    got = ship.read("api", "graphql", "-f", f'query={{repository(owner:"{owner}",name:"{name}"){{'
                    f'object(expression:"HEAD"){{... on Commit{{{asks}}}}}}}}}')["data"]["repository"]["object"]
    return {one["oid"] for one in commits if one["oid"] in [node["oid"] for node in got[f"c{one['oid']}"]["nodes"]]}


def brought(repo, wanted, since):
    """{commit: the one of the default branch's own line that brought it in}. Reads that branch from its newest commit
    back, until it has seen all of `wanted` or is at `since`."""
    owner, name = repo.split("/")
    seen, start, after = {}, "HEAD", "null"
    while True:
        page = ship.read("api", "graphql", "-f", f"query={HISTORY}", "-f", f"owner={owner}", "-f", f"name={name}",
                         "-f", f"from={start}", "-f", f"since={since}", "-F", f"after={after}",
                         )["data"]["repository"]["object"]["history"]
        if start == "HEAD" and page["nodes"]:
            start = page["nodes"][0]["oid"]   # it may move while the next pages are read
        for commit in page["nodes"]:
            seen[commit["oid"]] = {**commit, "parents": [parent["oid"] for parent in commit["parents"]["nodes"]]}
        after = page["pageInfo"]["endCursor"]
        if wanted <= seen.keys() or not page["pageInfo"]["hasNextPage"]:
            break
    line, sha = [], start
    while sha in seen:
        line.append(seen[sha])
        sha = next(iter(seen[sha]["parents"]), None)   # the first parent is where the branch was before
    found = {}
    for own in reversed(line):   # oldest first: what an older one brought in is not the next one's
        found[own["oid"]] = own
        more = own["parents"][1:]
        while more:
            if (sha := more.pop()) not in found:
                found[sha] = own
                more += seen[sha]["parents"] if sha in seen else []
    return found


def landed(prs, elsewhere, now):
    """({url: the record of each of these PRs that has landed}, the commits of those that have not). Does not look for
    one of `elsewhere` again before something else has landed: a joined branch may bring it in."""
    new, absent, start = {}, [], iso(now - WINDOW)
    for repo in dict.fromkeys(repo_of(pr["url"]) for pr in prs):
        its = [(pr, commit) for pr in prs if repo_of(pr["url"]) == repo and (commit := commit_of(pr))]
        fresh = [commit for _, commit in its if commit["oid"] not in elsewhere]
        # A joined branch may bring in older ones. Only when it did is the branch read back that far.
        old = [commit for commit in fresh if commit["committedDate"] < start]
        there = on_default(repo, old)
        dates = {one["oid"]: one["committedDate"] for one in fresh if one not in old or one["oid"] in there}
        found = brought(repo, dates.keys(), min(start, *dates.values())) if dates else {}
        for pr, commit in its:
            if commit["oid"] in found:
                new[pr["url"]] = record(pr, found[commit["oid"]])
            elif commit["committedDate"] < iso(now - SETTLED):
                absent.append(commit["oid"])
    return new, absent


def record(pr, commit):
    return {"title": pr["title"], "url": pr["url"], "files": [file["path"] for file in pr["files"]["nodes"]],
            "sha": commit["oid"], "merged": commit["committedDate"], "state": "waiting", "say": UNASKED}


# What runs

def ask(part, prs, keep, mine, now):
    """What the live check of a part says about these PRs: ({url: its state and say}, what it wants to keep, [each
    reason why some are not there])."""
    on = next((p for p in parts.active(mine) if p.name == part), None)
    if not on:
        raise ship.Fail(f"{part}: this part is off, or something is wrong with it: `software-factory check` says what")
    merged = [{"pr": pr["url"], "sha": pr["sha"], "at": int(datetime.fromisoformat(pr["merged"]).timestamp()),
               "files": pr["files"]} for pr in prs]
    answer = parts.ask_live(on, merged, keep, now)
    if "calls" in answer:
        raise ship.Fail(f"{part}: its live check asks for a connector, and only a reader can use one")
    if "error" in answer:
        raise ship.Fail(f"{part}: {answer['error']}")
    errors = [f"{part}: {one}" for one in answer.get("errors", ())]
    said = {one["pr"]: {"state": one["state"], "say": one.get("say", one["state"])} for one in answer["live"]}
    for pr in () if errors else prs:
        why = answer["left_out"].get(pr["url"], "it is not in the answer")
        said.setdefault(pr["url"], {"state": "unknown", "say": f"its live check does not say: {why}"})
    return said, answer["keep"], errors


def refresh(now):
    mine, old = settings.load(), store.load(store.LIVE())
    shut = closed(mine, now)
    prs = {url: pr for url, pr in old.get("prs", {}).items()
           if check_of(repo_of(url), mine) and (url in shut or pr["state"] in OWED)}
    new, elsewhere = landed([pr for url, pr in shut.items() if url not in prs], old.get("elsewhere", []), now)
    prs |= new
    news = {i: one for i, one in old.get("news", {}).items() if now - one["at"] < NEWS_FOR}
    repos, by_part, asked = listed(prs), {}, {}
    for url, pr in prs.items():
        by_part.setdefault(check_of(repo_of(url), mine), []).append(pr)
    for part in dict.fromkeys(checks(mine).values()):
        its, was = by_part.get(part, []), old.get("parts", {}).get(part, {})
        said, keep, errors = {}, was.get("keep", {}), []
        try:
            if its:
                said, keep, errors = ask(part, its, keep, mine, now)
            asked[part], failing = {"read": now, "keep": keep}, {error: error for error in errors}
        except ship.Fail as e:
            asked[part], failing = was, {part: str(e)}
        if failing:
            asked[part] = {**asked[part], "failing": {**asked[part].get("failing", {}), **{which: {
                "error": error, "since": was.get("failing", {}).get(which, {}).get("since", now), "at": now}
                for which, error in failing.items()}}}
        told = {}
        for pr in (pr for pr in its if pr["url"] in said):   # one that it could not read stays as it was
            word = changed(pr, said[pr["url"]])
            pr.update(said[pr["url"]])
            if word and "read" in was:
                told.setdefault((word, pr["say"]), []).append(f"{names.ref(pr['url'], repos)} {pr['title'][:60]}")
        for (word, say), titles in told.items():
            news[f"{word} {titles[0]} {now}"] = {"at": now, "line": f"{word}: {', '.join(titles)} · {say}"}
    store.save(store.LIVE(), {"parts": asked, "prs": prs, "elsewhere": elsewhere, "news": news})


def changed(was, now):
    """What there is to tell when a PR's state went from `was` to `now`, or "". Each failed deploy is told, so another
    one is too: its link is in the check's words."""
    if now["state"] == "failed" and now != {key: was[key] for key in now}:
        return "deploy failed"
    if now["state"] == "live" != was["state"]:
        return "live"
    if now["state"] == "unknown" and was["state"] in OWED and was["say"] != UNASKED:
        return "waits no longer"   # what can't be seen of it keeps it from being called live
    return "went back" if (was["state"], now["state"]) == ("live", "waiting") else ""


# For the others

def due():
    """{id: line} for the watcher: the news, and each check that has not answered for FAILING."""
    data = store.load(store.LIVE())
    failing = {f"failing {which}": f"reads failing: whether merged changes run, no answer since "
                                   f"{datetime.fromtimestamp(one['since']):%m-%d %H:%M} from {one['error']}"
               for part in data.get("parts", {}).values() for which, one in part.get("failing", {}).items()
               if one["at"] - one["since"] >= FAILING}
    return {**failing, **{i: one["line"] for i, one in data.get("news", {}).items()}}


def waiting():
    """The user's PRs that landed and do not run yet, as live.json has them."""
    return [pr for pr in store.load(store.LIVE()).get("prs", {}).values() if pr["state"] in OWED]


def listed(prs):
    """The repos of the open and of the merged PRs, which decide whether a name needs its owner."""
    return {repo_of(pr["url"]) for pr in (*prs.values(), *store.load(store.WATCH()).values())}


def words(pr):
    """What its live check said, and how to undo a merge whose deploy failed."""
    undo = f"; to undo the merge: gh pr revert {pr['url']}" if pr["state"] == "failed" else ""
    return f"{pr['say']}{undo}"


def standing(urls):
    """{url: (the PR as GitHub has it, why it has not landed, or "")}, whoever wrote it and whenever it was merged."""
    stands = {}
    for url, pr in {**dict.fromkeys(urls), **my_prs.ask_each(urls, FIELDS)}.items():
        if not pr:
            stands[url] = None, "GitHub does not show it"
            continue
        commit, default = commit_of(pr), pr["baseRepository"]["defaultBranchRef"]["name"]
        if pr["state"] == "OPEN":
            why = "open, not merged"
        elif commit and on_default(repo_of(url), [commit]):
            why = ""
        elif pr["state"] == "CLOSED":
            why = "closed, not merged"
        else:
            why = (f"merged into the branch {pr['baseRefName']}, not into {default}: look at that branch's pull "
                   "request")
        stands[url] = pr, why
    return stands


def runs(prs, mine, now):
    """{url: its state and say} for these of `standing` that have landed, asked now."""
    old, said, asked = store.load(store.LIVE()), {}, {}
    for pr in prs:
        repo = repo_of(pr["url"])
        if part := facts.of(repo, mine)["live"]:
            # Without a walk through weeks of history, the commit that GitHub names has to do for one not followed.
            asked.setdefault(part, []).append(old.get("prs", {}).get(pr["url"]) or record(pr, commit_of(pr)))
        else:
            why = f"merged; {repo} has no live check, so nobody can say whether it runs"
            said[pr["url"]] = {"state": "unknown", "say": why}
    for part, its in asked.items():
        answers, _, errors = ask(part, its, old.get("parts", {}).get(part, {}).get("keep", {}), mine, now)
        said |= {pr["url"]: answers.get(pr["url"], {"state": "unknown", "say": "; ".join(errors)}) for pr in its}
    return said


def named(texts, mine, now):
    """A line for each of these PRs."""
    known = store.load(store.LIVE()).get("prs", {})
    repos = listed(known)
    links = {names.ref(url, repos): url for url in known}
    urls = list(dict.fromkeys(links.get(text) or evidence.link(text) for text in texts))
    stands = standing(urls)
    if unknown := [url for url, (pr, _) in stands.items() if not pr]:
        raise ship.Fail(f"GitHub does not show {unknown[0]}: is the number right, and may you see that repo?")
    said = runs([pr for pr, why in stands.values() if not why], mine, now)
    return [f"{names.ref(url, {*repos, *map(repo_of, urls)})} {pr['title']}: {why or words({**pr, **said[url]})}"
            for url, (pr, why) in stands.items()]


def main(argv):
    p = argparse.ArgumentParser(prog="software-factory live",
                                description="Which of your merged pull requests do not run yet, asked now.")
    p.add_argument("pr", nargs="*", help="only these, anyone's, whenever merged: hello#7, or a link")
    a, mine, now = p.parse_args(argv), settings.load(), time.time()
    if a.pr:
        print("\n".join(named(a.pr, mine, now)))
        return
    if not checks(mine):
        raise ship.Fail("none of your repos has a live check, so nobody can say what runs: the setting is `live`")
    refresh(now)
    data = store.load(store.LIVE())
    repos = listed(data["prs"])
    lines = [f"{names.ref(pr['url'], repos)} {pr['title']}: merged {pr['merged'][:16]}Z, {words(pr)}"
             for pr in waiting()]
    errors = [one["error"] for part in data["parts"].values() for one in part.get("failing", {}).values()]
    if lines or not errors:
        print("\n".join(lines) or "nothing you merged waits for a deploy")
    if errors:
        raise ship.Fail("; ".join(errors))
