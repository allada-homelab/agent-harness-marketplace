"""The command line. OWN names the commands whose file reads its own arguments; the others are below."""
import argparse
import signal
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from importlib import import_module

import settings
import ship

# {command: (its file, what that is given before the arguments, what it does)}
OWN = {
    "board": ("board", (), "every item of yours with its pull requests, and whose turn each one is"),
    "needs": ("needs", (), "what waits on you now, numbered"),
    "words": ("words", (), "what to know before a step of the work"),
    "set": ("asked", (), "several items that the user starts with one yes, and how far they are"),
    "start": ("workers", ("start",), "start a worker for an item"),
    "tell": ("workers", ("tell",), "give a worker its next instruction"),
    "report": ("workers", ("report",), "what a worker said last"),
    "workers": ("workers", (), "every worker and its state, or `rm <key>` to end one"),
    "packet": ("packet", (), "whether a draft is finished, with the proof or what is missing"),
    "alone": ("alone", (), "which of your pull requests may land now without asking you, and by which words"),
    "evidence": ("evidence", (), "which reviews and tests a pull request has had, and what is left to fix on it"),
    "live": ("live", (), "which of your merged changes do not run yet"),
    "done": ("owed", (), "tick off a step after a merge, once it is done"),
    "items": ("items", (), "note what happened to an item before its tracker is read again"),
    "pause": ("pauses", (), "put items and pull requests aside until a date, or stop everything with `pause all`"),
    "reviews": ("review_queue", (), "the pull requests of others that wait for your review"),
    "watch": ("watch", (), "wait until something may need a step, and say what"),
    "sidebar": ("sidebar", (), "the same work as JSON, for the pane"),
    "reads": ("reads", (), ""),   # the plugin runs it itself
}


def show(a):
    import my_prs
    import owed
    import rows
    import sets
    mine, now = settings.load(), time.time()
    if a.group and a.group not in mine.groups:
        raise ship.Fail(f"no group is called {a.group!r}; there is {', '.join(mine.groups) or 'none'}")
    with ThreadPoolExecutor() as pool:
        merged = pool.submit(owed.read, now, mine.patterns(a.group))
        prs = my_prs.search(mine, a.group)
    try:
        after, lost = merged.result(), ""
    except ship.Fail as e:
        after, lost = [], f"\n\nWhat is still to do after a merge could not be read: {e}"
    found = rows.build(prs, mine, sets.sessions(), now, a.old, after)
    print(rows.text(found, mine, now) + lost)
    rows.save(found)


def yes(a):
    import pauses
    import yes as answer
    pauses.refuse()
    print(answer.text(answer.read(a.what, a.but, a.deploy, a.said, time.time(), a.answered, a.then)))


def land(a):
    import alone
    import land as lander
    import pauses
    pauses.refuse()
    alone.still(a.number)
    for end in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        if signal.getsignal(end) != signal.SIG_IGN:   # as `nohup` sets it
            signal.signal(end, lander.stop)
    return 0 if lander.land(a.number) else 1


def table(a):
    import table as every
    print(every.text(settings.load(), a.repo))


def check(_):
    import check as checks
    said, well = checks.report()
    print(said)
    return 0 if well else 1


def nudge(_):
    import nudge as line
    line.main()


def main():
    p = argparse.ArgumentParser(prog="software-factory", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("list", help="your open pull requests, and what each one lacks")
    c.add_argument("group", nargs="?", help="a group of repos from your settings (default: those that are on)")
    c.add_argument("--old", action="store_true", help="also those without a push for a week, one by one")
    c.set_defaults(run=show)
    c = sub.add_parser("yes", help="what the user agreed to, checked, and the command that lands it")
    c.add_argument("what", nargs="+", help="a row (4), a range (1-4), a name (hello#7), a URL, or `green`")
    c.add_argument("--but", nargs="+", action="extend", default=[], metavar="WHAT")
    c.add_argument("--deploy", nargs="+", action="extend", default=[], metavar="WHAT",
                   help="those whose deploy the user agreed to")
    c.add_argument("--answered", nargs="+", action="extend", default=[], metavar="WHAT",
                   help="those whose question in the list the user has answered")
    c.add_argument("--then", nargs="+", action="extend", default=[], metavar="WHAT",
                   help="those whose step after the merge the user agreed to")
    c.add_argument("--said", required=True, help="the user's own words")
    c.set_defaults(run=yes)
    c = sub.add_parser("land", help="land what a yes covers; after a stop, the same command goes on")
    c.add_argument("number", type=int, help="the number in the last line of `software-factory yes`")
    c.set_defaults(run=land)
    c = sub.add_parser("settings", help="every setting there is, its value now and its file; with a repo, what holds there")
    c.add_argument("repo", nargs="?", metavar="owner/repo")
    c.set_defaults(run=table)
    sub.add_parser("check", help="what is missing or wrong in the set-up").set_defaults(run=check)
    sub.add_parser("nudge").set_defaults(run=nudge)
    for name, (_, _, about) in OWN.items():
        sub.add_parser(name, **({"help": about} if about else {}))
    name, *rest = sys.argv[1:] or [""]
    try:
        if name in OWN:
            file, first, _ = OWN[name]
            sys.exit(import_module(file).main([*first, *rest]))
        a = p.parse_args()
        sys.exit(a.run(a))
    except ship.Fail as e:
        sys.exit(f"software-factory: {e}")
