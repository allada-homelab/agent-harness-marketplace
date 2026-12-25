"""Pauses: items and pull requests (PRs) that the user put aside until a date.

While a pause holds, the watcher says nothing about them, the sidebar folds them into one line, and nobody takes a step
on them. Once its date has come, the user is asked to resume, extend or clear it, until they do.

pauses.json holds {name: {"status": "paused", "until": <epoch seconds>, "note", "set": <when, in epoch seconds>}}. Only
this file writes it. A name is one that names.py gives: `EX-12`, `hello#7`."""
import argparse
import time
from datetime import datetime

import asked
import items
import names
import ship
import store

DAY = 24 * 3600
MOST = 90 * DAY   # a pause without an end would be forgotten


def active(pauses, now):
    """The names whose pause has not ended."""
    return {name for name, pause in pauses.items() if pause["until"] > now}


def ends(until):
    """The day a pause ends, as month and day."""
    return datetime.fromtimestamp(until).strftime("%m-%d")


def named(words, pauses):
    """The items and PRs that the user's words name, as the lists write them. A set (asked.py) names its items."""
    repos = {names.PULL.match(pr["url"])[1] for pr in store.load(store.WATCH()).values()}
    # Also what is paused: a pause must still end when its item is on no list any more.
    known = {**items.known(), **pauses}
    sets = {one["name"]: asked.left(one, items.known()) for one in asked.live()}
    found = {word: sets.get(word) or names.find(word, known, repos) for word in words}
    for word, its in found.items():
        if not its:
            raise ship.Fail(f"{word!r} is no item on your lists, and no pull request, which is written like hello#7")
    return [name for its in found.values() for name in its]


def day(text):
    return datetime.strptime(text, "%Y-%m-%d")


def main(argv):
    p = argparse.ArgumentParser(prog="software-factory pause", description=(
        "Puts items and pull requests aside until a date, at most 90 days ahead, and prints every pause there is."))
    p.add_argument("names", nargs="*", metavar="name", help="such as EX-12, hello#7 or the name of a set; without one "
                                                              "it only prints")
    how = p.add_mutually_exclusive_group()
    how.add_argument("--days", type=float, metavar="N", help="pause for so many days")
    how.add_argument("--until", type=day, metavar="YYYY-MM-DD", help="pause until that day begins")
    how.add_argument("--clear", action="store_true", help="end the pause")
    p.add_argument("--note", default="", help="why. Notes that begin alike, as in `search work: <why>`, make one line "
                                              "of the sidebar")
    a = p.parse_args(argv)
    if bool(a.names) != (a.clear or a.days is not None or a.until is not None):
        p.error("a name goes with --days, --until or --clear, and each of those with a name")
    pauses, now = store.load(store.PAUSES()), time.time()
    if a.clear:
        for name in named(a.names, pauses):
            pauses.pop(name, None)
    elif a.names:
        until = a.until.timestamp() if a.until else now + a.days * DAY
        if not now < until <= now + MOST:
            raise ship.Fail("a pause has to end in the future and at most 90 days from now")
        for name in named(a.names, pauses):
            pauses[name] = {"status": "paused", "until": round(until), "note": a.note, "set": round(now)}
    if a.names:
        store.save(store.PAUSES(), pauses)
    for name, pause in sorted(pauses.items()):
        state = "active" if pause["until"] > now else "OVER: resume, extend or clear it"
        print(f"{name} {pause['status']} until {ends(pause['until'])} ({state})"
              f"{': ' + pause['note'] if pause['note'] else ''}")
    if not pauses:
        print("nothing is paused")
