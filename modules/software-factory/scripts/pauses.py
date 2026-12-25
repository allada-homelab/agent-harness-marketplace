"""Pauses: items and pull requests (PRs) that the user put aside until a date.

While a pause holds, the watcher says nothing about them, the sidebar folds them into one line, and nobody takes a step
on them. Once its date has come, the user is asked to resume, extend or clear it, until they do. A pause of what is
over, an item that is done or dropped or a PR that is open no more, holds nothing and asks nothing.

**`pause all` stops everything at once** until `pause all --end`: it has no date, and nobody is asked about it later.
Nothing starts and nothing lands (`refuse`), the watcher names no step, a landing that runs ends before its next merge
(land.py), and the workers that run are stopped with the commands they left running (workers.py). Their branches and
worktrees stay, and they keep their places among those that may run at once. Reading and showing go on, and say first
that everything is paused (`everything`).

pauses.json holds {name: {"status": "paused", "until": <epoch seconds>, "note", "set": <when, in epoch seconds>}}, and
under ALL, while everything is paused, only its `set`. Only this file writes it. An item's name is its key. A PR's
always has its owner, `octocat/hello#7`: what the lists show as `hello#7` today may need it tomorrow. `load` gives the
names that they show now."""
import argparse
import re
import time
from datetime import datetime

import asked
import items
import names
import ship
import store
import workers

ALL = "all"
DAY = 24 * 3600
MOST = 90 * DAY   # a pause without an end would be forgotten


def everything():
    """The sentence that says so and how it ends, while everything is paused; else ""."""
    if not (pause := store.load(store.PAUSES()).get(ALL)):
        return ""
    since = datetime.fromtimestamp(pause["set"])
    return f"Everything is paused since {since:%m-%d %H:%M}, until `software-factory pause all --end`"


def refuse():
    """Raises ship.Fail while everything is paused: for what would start or land something."""
    if said := everything():
        raise ship.Fail(f"nothing starts or lands now. {said}, which only the user can ask for")


def kept(repos):
    """What pauses.json holds of items and PRs. Older files have a PR without its owner: it stands for that number in
    each of `repos` that has the name."""
    out = {}
    for name, pause in store.load(store.PAUSES()).items():
        if name == ALL:
            continue
        short, _, number = name.partition("#")
        own = [f"{repo}#{number}" for repo in repos if number and repo.partition("/")[2] == short]
        out |= dict.fromkeys(own or [name], pause)
    return out


def load(known, repos, urls):
    """{name: its pause}, each name as the lists show it now, but for what is over. `known`: the items; `repos`: those
    of the listed PRs; `urls`: the open ones."""
    still_open = {names.full(url) for url in urls}

    def over(name):
        if name in known:
            return items.finished(known[name])
        return bool(re.fullmatch(names.PULL_NAME, name)) and name not in still_open
    return {shown(name, known, repos): pause for name, pause in kept(repos).items() if not over(name)}


def shown(name, known, repos):
    return next(iter(names.find(name, known, repos)), name)


def set_aside(prs, now):
    """{url: [(why, what a yes to it does about that), …]} for each of these PRs, empty where the user did not put it
    aside: it or one of its items is paused, or its line in user.md has a [hold]. Somebody who uses only the list has
    neither file, so nothing more is read for them."""
    if not (store.PAUSES().exists() or store.USER().exists()):
        return {}
    import sidebar   # here, not at the top: sidebar imports this module

    known, repos = items.known(), {pr["repo"] for pr in prs}
    paused = load(known, repos, [pr["url"] for pr in prs])
    until = {name: f"paused until {ends(paused[name]['until'])}" for name in active(paused, now)}
    unread = "its line in user.md can't be read"
    held = {ref: (unread, unread) if one["wrong"] else ("on hold", "it was on hold")
            for one in sidebar.focus_order(store.user(), known, repos) if one["hold"] for ref in one["refs"]}
    found = {}
    for pr in prs:
        ref, its = names.ref(pr["url"], repos), names.tied(pr, known)
        found[pr["url"]] = [
            *([(until[ref], "its pause ends")] if ref in until else []),
            *((f"{key} is {until[key]}", f"{key} stays paused") for key in its if key in until),
            *dict.fromkeys(held[name] for name in (ref, *its) if name in held)]
    return found


def keep(pauses):
    """Saves these pauses of items and PRs, beside that of everything."""
    store.save(store.PAUSES(), {**{name: pause for name, pause in store.load(store.PAUSES()).items() if name == ALL},
                                **pauses})


def end(urls):
    """Ends the pauses of the PRs at `urls`, but none of an item: there may be more to do for it."""
    before = kept({names.PULL.match(url)[1] for url in urls})
    after = {name: pause for name, pause in before.items() if name not in map(names.full, urls)}
    if after != before:
        keep(after)


def active(pauses, now):
    """The names whose pause has not ended."""
    return {name for name, pause in pauses.items() if name == ALL or pause["until"] > now}


def ends(until):
    """The day a pause ends, as month and day."""
    return datetime.fromtimestamp(until).strftime("%m-%d")


def named(words, lists, repos):
    """What pauses.json calls each item and PR that the user's words name. `lists`: {a name that they may use: that}."""
    own = {name.lower(): kept_as for name, kept_as in lists.items()}   # GitHub's links work in any capitals
    found = {word: names.find(word, lists, repos) for word in words}
    for word, its in found.items():
        if not its or any(name.lower() not in own for name in its):
            raise ship.Fail(f"{word!r} is no item on your lists, and none of your open pull requests that the watcher "
                            "has seen, which are written like hello#7. If it was opened since the last look, try "
                            "again in a few minutes")
    return [own[name.lower()] for its in found.values() for name in its]


def stop(now):
    """Pauses everything, then stops what runs. Whether all of it was stopped."""
    held = store.load(store.PAUSES())
    store.save(store.PAUSES(), {ALL: {"set": round(now)}, **held})   # first: what starts from now on is refused
    print(f"{everything()}. A landing that runs ends before its next merge. Branches and worktrees stay.")
    fine = True
    try:
        for well, said in workers.stop_all():
            print(said)
            fine = fine and well
    except ship.Fail as e:
        raise ship.Fail(f"the workers that run were NOT stopped: {e}") from e
    return fine


def go_on():
    held = store.load(store.PAUSES())
    if not held.pop(ALL, None):
        raise ship.Fail("there is no pause of everything to end")
    store.save(store.PAUSES(), held)
    print("Everything goes on. Take up again what waited: `software-factory workers` says who was stopped, "
          "`software-factory sidebar` what may start, `software-factory alone` what may land without asking. A landing "
          "that ended goes on with the same command, but one that nobody asked them about only once `alone` lists it "
          "again.")


def day(text):
    return datetime.strptime(text, "%Y-%m-%d")


def main(argv):
    p = argparse.ArgumentParser(prog="software-factory pause", description=(
        "Puts items and pull requests aside until a date, at most 90 days ahead, and prints every pause there is. "
        "`pause all` stops everything at once, the workers that run too, until `pause all --end`."))
    p.add_argument("names", nargs="*", metavar="name", help="such as EX-12, hello#7 or the name of a set, or `all`; "
                                                              "without one it only prints")
    how = p.add_mutually_exclusive_group()
    how.add_argument("--days", type=float, metavar="N", help="pause for so many days")
    how.add_argument("--until", type=day, metavar="YYYY-MM-DD", help="pause until that day begins")
    how.add_argument("--clear", action="store_true", help="end the pause")
    how.add_argument("--end", action="store_true", help="with `all`: everything goes on")
    p.add_argument("--note", default="", help="why. Notes that begin alike, as in `search work: <why>`, make one line "
                                              "of the sidebar")
    a = p.parse_args(argv)
    dated, now = a.clear or a.days is not None or a.until is not None, time.time()
    if ALL in a.names or a.end:
        if a.names != [ALL] or dated or a.note:
            p.error("it is `pause all`, and `pause all --end`: no other name, no date and no note")
        return go_on() if a.end else 0 if stop(now) else 1
    if bool(a.names) != dated:
        p.error("a name goes with --days, --until or --clear, and each of those with a name")
    known, prs = items.known(), store.load(store.WATCH())
    repos = {names.PULL.match(pr["url"])[1] for pr in prs.values()}
    pauses = kept(repos)
    # Also what is paused: a pause must still end when its item is on no list any more.
    lists = {**{shown(name, known, repos): name for name in pauses}, **{key: key for key in known},
             **{name: names.full(pr["url"]) for name, pr in prs.items()}}
    of_sets = {one["name"]: asked.left(one, known) for one in asked.live()}
    words = [item for word in a.names for item in of_sets.get(word) or [word]]   # a set (asked.py) stands for its items
    if a.clear:
        for name in named(words, lists, repos):
            pauses.pop(name, None)
    elif a.names:
        until = a.until.timestamp() if a.until else now + a.days * DAY
        if not now < until <= now + MOST:
            raise ship.Fail("a pause has to end in the future and at most 90 days from now")
        for name in named(words, lists, repos):
            pauses[name] = {"status": "paused", "until": round(until), "note": a.note, "set": round(now)}
    if a.names:
        keep(pauses)
    if said := everything():
        print(said)
    for name, pause in sorted((shown(name, known, repos), pause) for name, pause in pauses.items()):
        state = "active" if pause["until"] > now else "OVER: resume, extend or clear it"
        print(f"{name} {pause['status']} until {ends(pause['until'])} ({state})"
              f"{': ' + pause['note'] if pause['note'] else ''}")
    if not pauses:
        print("nothing is paused")
    if a.names and not a.clear:
        print("A landing that runs already goes on; `software-factory pause all` stops it")
