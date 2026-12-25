"""Other people's pull requests (PRs) that wait for the user's review, for the sidebar's last part.

  software-factory reviews refresh            look at each of them again; the watcher does it each time it looks
  software-factory reviews announced <url>    the user's approval of this one was said where people had asked for it

The parts say which PRs somebody asked about (`reviews`, parts/README.md), and reads.py hands them to `ingest`.
Everything else comes from GitHub, which this only reads. A PR is not on the list when it is merged or closed, is the
user's own, or is claimed: a person who is not its author has reviewed it or commented on it. Bots claim nothing, nor do
the accounts under `no_reply`. Where the step `review-others` is off, there is no list. What a part named that is off
now is not `listed`, but it stays in the file until the part is on again.

One that the user has reviewed or commented on is `reviewed`. It stays until it is merged or closed, whoever else
reviews it. One that can't be read is `unchecked`, and the next look decides.

- `approved`: the user's last verdict is an approval, given since the last look (one from before the PR was on the list
  is old news). `comments` counts the threads that they started and nobody has resolved. `approvals` gives the watcher a
  line for it until `announced`, or until it is taken back.
- `again`: the newest commit, when its author pushed after the user's last review and that was no approval: it waits
  for the user once more. `rereviews` gives the watcher a line for each such push.
- `pending`: the user has a review there that is not sent, with so many `comments`. GitHub shows it to nobody else.

review-queue.json holds {"checked": <the last look>, "prs": {<url>: {"title", "author", "size", "draft", "status":
"open", "reviewed" or "unchecked", "part": <who named it>, "at": <when somebody asked>, "about": <what the part needs
to answer there>, and "approved", "announced", "again" and "pending" where they hold}}}. `size` leaves out tests,
stories and snapshots."""
import argparse
import json
import re
import time

import facts
import items
import my_prs
import names
import parts
import settings
import ship
import store
import words

OVERLAP = 600   # an approval may have come while the last look was under way
NOT_COUNTED = re.compile(rf"{ship.TESTS}|(^|/)__snapshots__/|(^|/)conftest\.py$")   # few read these line by line
FIELDS = """state isDraft title headRefOid viewerDidAuthor author{login}
reviews(last:100){nodes{viewerDidAuthor author{__typename login} state submittedAt commit{oid}}}
pending:reviews(states:PENDING,last:1){nodes{comments{totalCount}}}
comments(last:100){nodes{viewerDidAuthor author{__typename login}}}
reviewThreads(first:100){nodes{isResolved comments(first:1){nodes{viewerDidAuthor}}}}
files(first:100){pageInfo{hasNextPage} nodes{path additions deletions}}"""


def load():
    return store.load(store.REVIEWS(), lambda: {"checked": None, "prs": {}})


def listed(setup):
    """{url: entry} of the list, without what a part named that is off now."""
    counts = parts.counts(setup)
    return {url: entry for url, entry in load()["prs"].items() if counts(entry["part"])}


def merge(changes, **stamps):
    """Writes `changes` ({url: its entry, or None to take it off}) over the file as it is now, because reads and the
    watcher may both be at it. Gives what the file holds then."""
    q = load()
    q["prs"] = {url: entry for url, entry in {**q["prs"], **changes}.items() if entry}
    q |= stamps
    store.save(store.REVIEWS(), q)
    return q


# What GitHub says

def read(urls):
    """{url: that PR as it is now, or None when it can't be read}."""
    return {**dict.fromkeys(urls), **my_prs.ask_each(urls, FIELDS)}


def look(tracked, checked, now):
    """`tracked` ({url: entry}) as GitHub has it now, with None for each that is to come off the list."""
    setup, repos = settings.load(), {url: names.PULL.match(url)[1] for url in tracked}
    wanted = [url for url in tracked if not words.off("review-others", repos[url], setup)]
    seen, after = read(wanted) if wanted else {}, (checked or now) - OVERLAP
    return {url: fresh(seen[url], entry, after, facts.of(repos[url], setup)["no_reply"]) if url in seen else None
            for url, entry in tracked.items()}


def fresh(pr, entry, after, no_reply):
    """One entry, or None. An approval counts as new when it was given after `after`."""
    if not pr:
        return {**entry, "status": "unchecked"}
    if not (state := status(pr, no_reply)):
        return None
    entry = {k: v for k, v in entry.items() if k not in ("again", "pending")}
    entry |= {"title": pr["title"], "author": (pr["author"] or {}).get("login", ""), "size": size(pr["files"]),
              "draft": pr["isDraft"], "status": state}
    mine = [r for r in pr["reviews"]["nodes"]
            if r["viewerDidAuthor"] and r["state"] in ("COMMENTED", "CHANGES_REQUESTED", "APPROVED")]
    verdict = next((r for r in reversed(mine) if r["state"] != "COMMENTED"), {})
    if verdict.get("state") != "APPROVED":
        entry.pop("approved", None)
        if mine and (mine[-1]["commit"] or {}).get("oid") != pr["headRefOid"]:
            entry["again"] = pr["headRefOid"]
    elif not entry.keys() & {"approved", "announced"} and items.epoch(verdict["submittedAt"]) > after:
        entry["approved"] = {"comments": sum(not thread["isResolved"] and first["viewerDidAuthor"]
                                             for thread in pr["reviewThreads"]["nodes"]
                                             for first in thread["comments"]["nodes"])}
    if held := pr["pending"]["nodes"]:
        entry["pending"] = {"comments": held[0]["comments"]["totalCount"]}
    return entry


def status(pr, no_reply):
    """`open`, `reviewed` (by the user), or None for a PR that is not for this list."""
    if pr["state"] != "OPEN" or pr["viewerDidAuthor"]:
        return None
    # What a pending review says is not said yet.
    said = [r for r in pr["reviews"]["nodes"] if r["state"] != "PENDING"] + pr["comments"]["nodes"]
    if any(one["viewerDidAuthor"] for one in said):
        return "reviewed"
    people = {one["author"]["login"] for one in said if one["author"] and one["author"]["__typename"] != "Bot"}
    return None if people - {(pr["author"] or {}).get("login"), *no_reply} else "open"


def size(files):
    code = [file for file in files["nodes"] if not NOT_COUNTED.search(file["path"])]
    more = " (100+ files)" if files["pageInfo"]["hasNextPage"] else ""
    return f"+{sum(file['additions'] for file in code)}/-{sum(file['deletions'] for file in code)}{more}"


# What the others call

def ingest(part, reviews, now):
    """Puts the PRs that the reader of `part` names on the list, if they belong there. Gives a sentence about it."""
    already, new = listed(settings.load()), {}
    for asked in reviews:
        if asked["pr"] not in already:   # the first one who asked gets the answer
            new.setdefault(asked["pr"], {"title": "", "author": "", "size": "", "draft": False, "part": part,
                                         "at": asked.get("at", now), "about": asked.get("about")})
    new = look(new, load()["checked"], now)
    states = [entry["status"] for entry in merge(new)["prs"].values()]
    return (f"pull requests to review: {sum(map(bool, new.values()))} new, {states.count('open')} open, "
            f"{states.count('reviewed')} reviewed, {states.count('unchecked')} could not be read")


def refresh(now):
    q = load()
    found, meanwhile = look(q["prs"], q["checked"], now), load()["prs"]
    # An entry that somebody changed while GitHub was asked, such as by `announced`, stays as they left it.
    merge({url: entry for url, entry in found.items() if meanwhile.get(url) == q["prs"][url]}, checked=now)


def approvals():
    """{address: line} for each approval of the user that has not been said where people had asked for it."""
    setup = settings.load()
    return {url: f"approved by the user: {name} {e['title']} ({e['author']}) {url}, open threads of theirs: "
                 f"{e['approved']['comments']}, about: {json.dumps(e['about'])}. Do the step `ask`, then run "
                 f"`software-factory reviews announced {url}`"
            for url, name, e in _named(setup)
            if "approved" in e and not words.off("ask", names.PULL.match(url)[1], setup)}


def rereviews():
    """{id: line} for each push after a review of the user that was no approval, but not to a draft, nor while a review
    of theirs is not sent."""
    return {f"{url} {e['again']}": f"pushed since the user's review: {name} {e['title']} ({e['author']}) {url}"
            for url, name, e in _named(settings.load()) if "again" in e and "pending" not in e and not e["draft"]}


def _named(setup):
    prs = listed(setup)
    repos = {names.PULL.match(url)[1] for url in prs}
    return [(url, names.ref(url, repos), entry) for url, entry in prs.items()]


def main(argv):
    p = argparse.ArgumentParser(prog="software-factory reviews", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="what", required=True)
    sub.add_parser("refresh")
    sub.add_parser("announced").add_argument("url")
    a = p.parse_args(argv)
    if a.what == "refresh":
        refresh(time.time())
    elif entry := load()["prs"].get(a.url):
        merge({a.url: {**{k: v for k, v in entry.items() if k != "approved"}, "announced": True}})
    else:
        print(f"{a.url} is not on the list of reviews, so there is nothing to remember")
