"""What may happen without asking the user: only what a rule under [[alone]] in their settings allows, and what they
told a set (asked.py) to do. Some pull requests wait for their yes whatever these say.

`software-factory alone` lists each pull request that may land now without another question, by whose words, and writes
the note by which `software-factory land` lands it. The main session reads those words beside the change first: they may
hold an exception that no command can tell. `land` asks here again before it goes on (`still`)."""
import argparse
import json
import os
import re
import time
from datetime import datetime
from pathlib import PurePosixPath
from typing import NamedTuple

import asked
import facts
import items
import my_prs
import names
import parts
import pauses
import rows
import sets
import settings
import ship
import store
import workers
import yes

SECTION = {"land": "merge", "repair": "fix"}   # where the list has the pull requests that a rule can be about
# The factory's own settings, parts and words, by the names it gives them: they may be those of another computer.
SETTINGS = re.compile(r"(^|/)(user|account|repos|part)\.toml$|(^|/)software-factory/(words|parts)/"
                      r"|^\.agents/deploys-on-merge$")
# Hooks, workflows, and what says who or what may do something.
GUARDS = re.compile(r"(^|/)(\.?(git)?hooks|\.husky)/|(^|/)(hooks\.json|\.pre-commit-config\.ya?ml|\.?lefthook\.ya?ml)$"
                    r"|^\.github/(workflows|actions)/|^\.circleci/|(^|/)(CODEOWNERS|\.mcp\.json)$"
                    r"|(^|/)[^/]*settings[^/]*\.(json|ya?ml|toml)$|(^|/)\.(codex|claude/agents)/"
                    r"|^\.claude/(approvals|classifiers)")


class Landing(NamedTuple):
    by: str     # who says so: a rule, or which set
    said: str   # their words, whole
    sha: str    # the commit that these words are about


def may(do, what, mine, its, asked_for=""):
    """The user's own sentence that lets `do` happen without asking, or "" when it waits for their yes.

    `what`: for "land" and "repair" one of the user's pull requests as `rows.look` gives it, because what the list
    says about it counts here too; for the others anything with its `repo`. `mine` are the settings, `its` what
    `facts.of` says of that repo. `asked_for`: for "land", their words for the set whose finished work this is; they
    stand in for a rule, and cover a finished draft too, but none of GUARDS: that could widen what happens alone
    later. That a pull request is paused or on hold is among its marks; for "file" and the like the caller has to see
    to that. Claude reads the sentence beside the change: it may hold an exception."""
    repo = what["repo"]
    # Nobody knows what a line with a mistake should have said.
    if settings.about(repo, mine.mistakes) or its["wrong"] or parts.wrong(mine):
        return ""
    if do in SECTION and (what["section"] not in (SECTION[do], "drafts" if asked_for else "") or what["at_work"]):
        return ""
    # Who wrote in a thread, a person or a bot, the list does not know. What a person wrote is the user's to answer.
    if do == "repair" and (ship.open_threads(what["reviewThreads"]["nodes"]) or ship.unanswered_top_level(what, its)):
        return ""
    # A mark is what the user should know before their yes, so it needs one. Only pr-flow, which merges, can tell a repo
    # that has no checks from checks that did not start.
    if do == "land" and (set(what["marks"]) - {"no checks"} or guarded(what["paths"])
                         or asked_for and any(map(GUARDS.search, what["paths"]))):
        return ""
    return asked_for or next((rule.said for rule in mine.alone if rule.do == do and settings.fits(repo, rule.repos)
                              and (do != "land" or within(rule, what["paths"]))), "")


def guarded(paths):
    """Whether a change of these files, old names of renamed ones included, waits for the user whoever says it may land:
    it touches what the factory itself goes by, or the files could not be read whole."""
    return not paths or behind_a_link(paths) or any(map(SETTINGS.search, paths))


def within(rule, paths):
    """Whether a rule for "land" that is kept to some files covers a change of these."""
    return not rule.only or all(under(path, rule.only) and not GUARDS.search(path) for path in paths)


def under(path, places):
    """Whether `path` is one of these files or lies in one of these folders."""
    return any(f"{path}/".startswith(f"{place.rstrip('/')}/") for place in places)


def behind_a_link(paths):
    """Whether the user's settings folder has a link to one of these files of a repo, or to a folder it lies in: their
    settings may stand in a repo of their own under any name."""
    top = settings.folder()   # the deepest is parts/<name>/words/<step>.md
    places = [top, *(place for depth in range(1, 5) for place in top.glob("/".join("*" * depth)))]
    linked = {real for place in places if (real := os.path.realpath(place)) != os.path.abspath(place)}
    return any(f"{real}/".endswith(f"/{part}/") for real in linked for path in paths
               for part in (path, *PurePosixPath(path).parents[:-1]))


def landings(prs, mine, now):
    """{address: its Landing} for those of `prs`, all the open ones of the user, that may land now without another
    question; none while everything is paused. Everything is read again each time: nothing is remembered from the last
    look."""
    if pauses.everything():
        return {}
    known, sessions, live = items.known(), sets.sessions(), asked.live()
    aside, every, found = pauses.set_aside(prs, now), {pr["url"]: pr for pr in prs}, {}
    for pr in prs:
        its = names.tied(pr, known)
        theirs = [one for one in live if set(one["items"]).intersection(its)]
        if (sets.hidden(pr, mine)
                or any(known[key].get("needs_input") or known[key].get("trusted") is False for key in its)
                or not all(one["land"] for one in theirs)):   # told only to build: each comes back to them
            continue
        one = next((one for one in theirs if set(one["items"]).issuperset(its)), None)
        about = facts.of(pr["repo"], mine, pr["marker"])
        seen = rows.look(pr, prs, mine, sessions, aside.get(pr["url"], ()), now)
        landing = Landing("Their rule", may("land", seen, mine, about), pr["headRefOid"])
        if (one and (said := may("land", seen, mine, about, one["said"]))
                and (sha := handed_back(pr, its, one["at"], now))):
            landing = Landing(f'They started the set "{one["name"]}" with', said, sha)
        # The same judge as for a yes: what comes along, what it still lacks, and what was pushed since that commit.
        listed = {pr["url"]: {**seen, "sha": landing.sha}}
        if landing.said and yes.Check([pr["url"]], set(), {}, listed, every, mine).lands:
            found[pr["url"]] = landing
    return found


def handed_back(pr, its, began, now):
    """The commit at which a worker handed back this pull request, for these items of a set that began then, as
    finished; "" when it is not the finished work of that set."""
    commit, state = store.load(store.PACKETS()).get(pr["url"], ""), items.load(now)   # None: read too long ago
    if not commit or not state or datetime.fromisoformat(pr["createdAt"]).timestamp() < began:
        return ""
    records = [state["tickets"].get(key) for key in its]
    if not all(record and not record["done"] for record in records):
        return ""
    turns = {workers.state(worker) for worker in workers.workers() if worker["key"] in its}
    return commit if turns == {"returned"} else ""


def still(number):
    """Raises ship.Fail when the note with this number is one of `software-factory alone`, and what it names may not
    land without asking any more."""
    lines = yes.notes().read_text(encoding="utf-8").splitlines() if yes.notes().exists() else []
    note = json.loads(lines[number - 1]) if 0 < number <= len(lines) else {}
    if not note.get("alone"):
        return
    url, mine = note["lands"][0]["url"], settings.load()
    if my_prs.reread([url]).get(url, {"state": "OPEN"})["state"] != "OPEN":
        return   # what is left to do after its merge, or that it was closed, `land` says
    prs = my_prs.search(mine)
    if url not in landings(prs, mine, time.time()):
        raise ship.Fail(f"{names.ref(url)} may not land without asking any more. `software-factory alone` lists what "
                        "may; this one waits for the user")


def main(argv):
    argparse.ArgumentParser(prog="software-factory alone", description=(
        "Lists each of your pull requests that may land now without another question, and by which words of yours.")
    ).parse_args(argv)
    mine, now = settings.load(), time.time()
    prs = my_prs.search(mine)
    found = landings(prs, mine, now)
    lines = ["May land now without asking. For each, first read the user's words beside the change. What their words "
             "leave out waits for them."] if found else [pauses.everything() or "Nothing may land now without asking."]
    for pr in prs:
        if one := found.get(pr["url"]):
            number = yes.note({"at": now, "session": os.environ.get("CLAUDE_CODE_SESSION_ID", ""), "said": one.said,
                               "lands": [{"url": pr["url"], "sha": one.sha, "after": [], "holds": pr["holds"]}],
                               "deploys": [], "asked": [],
                               "alone": True})
            lines += ["", f"{pr['ref']} {pr['title']}: {pr['url']}", f'  {one.by}: "{one.said}"',
                      f"  See the change: gh pr diff {pr['url']}", f"  software-factory land {number}"]
    print("\n".join(lines))
