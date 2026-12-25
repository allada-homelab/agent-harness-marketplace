"""What is still to do after a merge: the steps `Then:` in the text of your merged pull requests (lines.py). A step is
owed until it is ticked off in that text, so every session on every computer sees the same. Nothing here runs a step.

owed.json keeps down what GitHub is asked: `looked`, when each account that `gh` was signed in to last asked for its
merged ones, and the `urls` of those with a step that is still to do."""
import argparse
from concurrent.futures import ThreadPoolExecutor

import evidence
import lines
import my_prs
import names
import rows
import ship
import store
from live import iso, repo_of
from settings import fits

FIELDS = "url title createdAt additions deletions body"
WEEK = 7 * 24 * 3600   # what one search is about: GitHub shows a thousand PRs of it, and `ship.run` waits a minute
FIRST = 4 * WEEK       # how far back the first look of an account goes on a computer
LATE = 3600            # a search finds a change only some time after it


def steps(pr):
    return lines.read(pr["body"], repo_of(pr["url"]))["then"]


def read(now, patterns):
    """Your merged PRs with a step to do, `then`, in the repos that fit `patterns` (none: in all), oldest first. Raises
    ship.Fail."""
    before, me = {"looked": {}, "urls": [], **store.load(store.OWED())}, ship.login()
    last, end, spans = before["looked"].get(me), now, []
    since = last - LATE if last else now - FIRST
    while end > since:
        spans.append(f"{iso(max(since, end - WEEK))}..{iso(end)}")
        end -= WEEK
    with ThreadPoolExecutor() as pool:
        known = pool.submit(my_prs.ask_each, before["urls"], FIELDS) if before["urls"] else None
        found = pool.map(lambda span: my_prs.look_for(
            f"is:merged author:@me archived:false in:body then updated:{span}", FIELDS), spans)
        every = known.result() if known else {}
        for some in found:
            every |= some
    owing = [{**pr, "then": to_do} for pr in every.values() if pr and (to_do := steps(pr))]
    hidden = [url for url in before["urls"] if not every.get(url)]   # `gh` may be signed in to another account today
    store.save(store.OWED(), {"looked": {**before["looked"], me: now}, "urls": [*(pr["url"] for pr in owing), *hidden]})
    return sorted((pr for pr in owing if not patterns or fits(repo_of(pr["url"]), patterns)),
                  key=lambda pr: pr["createdAt"])


def named(what):
    """The PR that `what` names, and which of its steps: "" when only the PR is named."""
    listed = {str(row["n"]): row["prs"][0] for row in rows.shown() or () if row["section"] == "owed"}
    if what.isdigit():
        if what not in listed:
            raise ship.Fail(f"{what} is no step of the last list")
        return listed[what]["url"], listed[what]["step"]
    return {pr["ref"]: pr["url"] for pr in listed.values()}.get(what) or evidence.link(what), ""


def done(what):
    """Ticks a step off in the text of its PR, and says so."""
    url, step = named(what)
    pr, ref = my_prs.ask_for([url], FIELDS)[url], names.ref(url)
    if not pr:
        raise ship.Fail(f"GitHub does not show {url}")
    to_do = steps(pr)
    if step and step not in to_do:
        raise ship.Fail(f"{ref} does not say {lines.code(step)} any more")
    if not to_do:
        raise ship.Fail(f"nothing is still to do after {ref}")
    if not step and to_do[1:]:
        raise ship.Fail(f"{ref} has {len(to_do)} steps: `software-factory list` numbers them")
    step = step or to_do[0]
    ship.run("api", "-X", "PATCH", f"repos/{repo_of(url)}/pulls/{url.rpartition('/')[2]}",
             "-f", f"body={lines.tick(pr['body'], step)}")
    return f"ticked off in {ref}: {lines.code(step)}"


def main(argv):
    p = argparse.ArgumentParser(prog="software-factory done",
                                description="Tick off a step after a merge in the text of its pull request.")
    p.add_argument("what", help="its row in the list (4), or its pull request: octocat/hello#7, or a link")
    print(done(p.parse_args(argv).what))
