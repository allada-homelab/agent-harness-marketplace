"""What may happen without asking the user: only what a rule under [[alone]] in their settings allows, and what they
told a set (asked.py) to do. Some pull requests wait for their yes whatever these say.

`software-factory alone` lists each pull request that may land now without another question, by whose words, and writes
the note by which `software-factory land` lands it. The main session reads those words beside the change first: they may
hold an exception that no command can tell, and then `--leave` gives it back to the user. `land` asks here again before
it goes on (`still`)."""
import argparse
import json
import os
import re
import time
from datetime import datetime
from functools import cache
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
import sidebar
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
PRODUCT = re.compile(r"(^|/)hooks/(.*/)?[^/]+\.(tsx?|jsx?|vue|svelte)$")   # what may be code of an app all the same


class Landing(NamedTuple):
    by: str     # who says so: a rule, or which set
    said: str   # their words, whole
    sha: str    # the commit that these words are about


class Held(NamedTuple):
    why: str         # what it waits for, in words
    read: str        # what the user has to read before they say yes, or "" when it waits for something else
    finished: bool   # whether it is the finished work of a set


def may(do, what, mine, its):
    """The user's own sentence that lets `do` happen without asking, or "" when it waits for their yes.

    `what`: for "land" and "repair" one of the user's pull requests as `rows.look` gives it, because what the list
    says about it counts here too; for the others anything with its `repo`. `mine` are the settings, `its` what
    `facts.of` says of that repo. That a pull request is paused or on hold is among its marks; for "file" and the like
    the caller has to see to that. Claude reads the sentence beside the change: it may hold an exception."""
    return "" if against(do, what, mine, its) else rule_for(do, what, mine)


def rule_for(do, what, mine):
    return next((rule.said for rule in mine.alone if rule.do == do and settings.fits(what["repo"], rule.repos)
                 and (do != "land" or within(rule, what))), "")


def against(do, what, mine, its, of_a_set=False):
    """What keeps `do` from happening without asking although a rule or a set covers it, or "". The finished work
    `of_a_set` may be a draft still, but may touch none of GUARDS: that could widen what happens alone later."""
    # Nobody knows what a line with a mistake should have said.
    if settings.about(what["repo"], mine.mistakes) or its["wrong"] or parts.wrong(mine):
        return "your settings have a mistake about its repo"
    if do in SECTION and what["section"] not in (SECTION[do], "drafts" if of_a_set else ""):
        return "; ".join(what["say"]) or "it is a draft"
    if do in SECTION and what["at_work"]:
        return what["at_work"]
    # Who wrote in a thread, a person or a bot, the list does not know. What a person wrote is the user's to answer.
    if do == "repair" and (ship.open_threads(what["reviewThreads"]["nodes"]) or ship.unanswered_top_level(what, its)):
        return "somebody wrote on it"
    if do != "land":
        return ""
    # A mark is what the user should know before their yes, so it needs one. Only pr-flow, which merges, can tell a repo
    # that has no checks from checks that did not start.
    if marks := [mark for mark in what["marks"] if mark != "no checks"]:
        return "; ".join(marks)
    if guarded(what["paths"]):
        return "it touches what the factory itself goes by, or its files could not all be read"
    if of_a_set and (its_guards := guards(what)):
        return f"it changes {', '.join(its_guards[:3])}: what runs by itself, or what an agent may do"
    return ""


def guarded(paths):
    """Whether a change of these files, old names of renamed ones included, waits for the user whoever says it may land:
    it touches what the factory itself goes by, or the files could not be read whole."""
    return not paths or behind_a_link(paths) or any(map(SETTINGS.search, paths))


def guards(pr):
    """The files of this pull request that run by themselves, or say what an agent may do."""
    found = [path for path in pr["paths"] if GUARDS.search(path)]
    code = [path for path in found if PRODUCT.search(path) and not re.search(r"(^|/)\.", path)]
    if not code:
        return found
    tops = {path[:at.start(1)] for path in code for at in re.finditer(r"(?:^|/)(hooks/)", path)}
    beside = [f"{top}{name}" for top in sorted(tops) for name in ("hooks/hooks.json", "hooks.json")]
    asks = " ".join(f"f{i}:object(expression:{json.dumps(f'HEAD:{path}')}){{oid}}" for i, path in enumerate(beside))
    try:
        repo = my_prs.ask_for([pr["url"]], f"baseRepository{{{asks}}}")[pr["url"]]["baseRepository"]
    except ship.Fail:
        return found
    return found if any(repo.values()) else [path for path in found if path not in code]


def within(rule, pr):
    """Whether a rule for "land" that is kept to some files covers this one. Without `paths` they could not be read."""
    return not rule.only or pr["paths"] is not None and all(
        under(path, rule.only) for path in pr["paths"]) and not guards(pr)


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
    """({address: its Landing} for those of `prs`, all the open ones of the user, that may land now without another
    question, {address: Held} for the others that a rule or a set covers); none while everything is paused. Everything
    is read again each time: nothing is remembered from the last look."""
    if pauses.everything():
        return {}, {}
    known, live, team, busy = items.known(), asked.live(), cache(workers.workers), sets.busy(prs, sets.sessions(), now)
    aside, every, left = pauses.set_aside(prs, now), {pr["url"]: pr for pr in prs}, store.load(store.LEFT())
    asks = {name: line["what"] for refs, line, _, named in sidebar.listed(
        store.user(), "Waiting on you", now, known, {pr["repo"] for pr in prs}) for name in (*refs, *named)}
    found, held = {}, {}
    for pr in prs:
        if sets.hidden(pr, mine):
            continue
        url, its, about = pr["url"], names.tied(pr, known), facts.of(pr["repo"], mine, pr["marker"])
        theirs = [one for one in live if set(one["items"]).intersection(its)]
        seen = rows.look(pr, prs, mine, busy[url], aside.get(url, ()))
        packet = store.load(store.PACKETS()).get(url, "")
        ways = [(Landing(f'They started the set "{one["name"]}" with', one["said"], packet),
                 against("land", seen, mine, about, of_a_set=True) or unfinished(pr, packet, its, one["at"], now, team)
                 or unasked(pr, its, known, mine))
                for one in theirs if one["land"] and set(one["items"]).issuperset(its)]
        if said := rule_for("land", seen, mine):
            ways.append((Landing("Their rule", said, pr["headRefOid"]), against("land", seen, mine, about)))
        if not ways:
            continue
        landing, why = next((way for way in ways if not way[1]), ways[0])
        ask = next((asks[name] for name in (*its, pr["ref"]) if name in asks), "")
        why = why or waits(pr, its, known, theirs, team) or ask and f'you have not answered yet: "{ask}"'
        read = []
        if not why:
            # The same judge as for a yes: what comes along, what it still lacks, and what was pushed since that commit.
            check = yes.Check([url], set(), {}, {url: {**seen, "sha": landing.sha}}, every, mine)
            why = "; ".join(check.asks.get(url, ())) or check.cannot.get(url, "")
        if not why:
            read = [*ship.spoken(pr, about, yes.last_named(url)), *rows.left_with(pr, left)]
            why = f"first read {'; '.join(read)}" if read else ""
        if why:
            held[url] = Held(why, "; ".join(read), bool(theirs) and seen["section"] in ("merge", "drafts"))
        else:
            found[url] = landing
    return found, held


def unfinished(pr, packet, its, began, now, team):
    """Why this is not the finished work, for these items, of a set that began then, or ""."""
    if datetime.fromisoformat(pr["createdAt"]).timestamp() < began:
        return "it is older than the set"
    if not (state := items.load(now)):
        return "your items were not read for two hours"
    records = [state["tickets"].get(key) for key in its]
    if any(items.known()[key] and not record for key, record in zip(its, records)):   # one part of several is silent
        return "its item was not read for two hours"
    if not all(record and (record["landed"] or not record["done"]) for record in records):   # one of its others landed
        return "its item is over"
    if not packet or not any(one["key"] in its for one in team()):
        return "no worker has handed it back as finished"
    return ""


def unasked(pr, its, known, mine):
    """Why the user was not asked, before their yes to the set, whether a merge of this one deploys, or "": the set
    was shown with the repos that its items name, and with no other."""
    shown = {(known[key].get("repo") or "").lower() for key in its}
    if pr["repo"].lower() in shown or pr["marker"] is not None or "deploys" in facts.held(pr["repo"], mine)[0]:
        return ""
    return f"it is not known whether a merge in {pr['repo']} deploys anything, and the set was not shown with that repo"


def waits(pr, its, known, theirs, team):
    """What of its items, its sets or its workers keeps it waiting, or ""."""
    for key in its:
        if known[key].get("trusted") is False:
            return f"someone outside your team wrote {key}"
        if known[key].get("needs_input"):
            return f"{key} waits for your input"
    if only := [one["name"] for one in theirs if not one["land"]]:
        return f'the set "{only[0]}", with the same item, is only to build'
    full = names.full(pr["url"])   # a worker has kept the name that the lists showed when it began
    keys = [*its, full, full.partition("/")[2], *names.asks(pr["headRefName"])]
    for one in (one for one in team() if one["key"] in keys):
        if (state := workers.state(one)) != "returned":
            return f"its worker {one['key']} is not back: {state}"
        if store.load(store.READ()).get(one["key"]) != workers.turn(one):
            return f"nobody has read yet what its worker {one['key']} said last"
    return ""


def leave(name, why, prs):
    """Notes why the main session does not land this one, though their words cover it. It waits for the user until it
    has another commit."""
    if not (pr := next((pr for pr in prs if name in (pr["ref"], pr["url"])), None)):
        raise ship.Fail(f"{name} is no open pull request of yours")
    still_open = {pr["url"] for pr in prs}
    kept = {url: one for url, one in store.load(store.LEFT()).items() if url in still_open}
    store.save(store.LEFT(), {**kept, pr["url"]: {"sha": pr["headRefOid"], "why": " ".join(why.split())}})
    return f"{pr['ref']} waits for the user with this reason, until it has a new commit: {pr['url']}"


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
    found, held = landings(prs, mine, time.time())
    if url not in found:
        why = held[url].why if url in held else "nothing that they said covers it any more"
        raise ship.Fail(f"{names.ref(url)} may not land without asking now: {why}. `software-factory alone` lists it "
                        "again once it may")


def main(argv):
    p = argparse.ArgumentParser(prog="software-factory alone", description=(
        "Lists each of your pull requests that may land now without another question, and by which words of yours."))
    p.add_argument("--leave", nargs=2, metavar=("PR", "WHY"),
                   help="their words cover it, but leave out this change: it waits for them, with this reason")
    a, mine, now = p.parse_args(argv), settings.load(), time.time()
    prs = my_prs.search(mine)
    if a.leave:
        print(leave(*a.leave, prs))
        return
    found, held = landings(prs, mine, now)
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
    if waiting := [f"- {pr['ref']} {pr['title']}: {held[pr['url']].why}: {pr['url']}" for pr in prs
                   if pr["url"] in held and held[pr["url"]].finished]:
        lines += ["", "Finished for a set, but not landing yet:", *waiting]
    print("\n".join(lines))
