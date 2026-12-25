"""The command line: `list`, `yes`, `land`, `settings`, `check`, and `nudge` for the session-start hook."""
import argparse
import os
import shutil
import sys
import time

import settings
import ship

GONE = "`gh` is not installed: see https://cli.github.com, then run `gh auth login`"


def show(a):
    import my_prs
    import rows
    import sets
    mine, now = settings.load(), time.time()
    if a.group and a.group not in mine.groups:
        raise ship.Fail(f"no group is called {a.group!r}; there is {', '.join(mine.groups) or 'none'}")
    prs = my_prs.search(mine, a.group)
    found = rows.build(prs, mine, sets.sessions(), now, a.old)
    print(rows.text(found, mine, now))
    print(f"\nlist {rows.save(found, a.group, now)} saved")


def yes(a):
    import yes as answer
    print(answer.text(answer.read(a.what, a.but, a.deploy, a.said, time.time())))


def land(a):
    import land as lander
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
    c.add_argument("--but", nargs="+", default=[], metavar="WHAT")
    c.add_argument("--deploy", nargs="+", default=[], metavar="WHAT", help="those whose deploy the user agreed to")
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
    a = p.parse_args()
    if a.cmd in ("list", "yes", "land") and not shutil.which(os.environ.get("SOFTWARE_FACTORY_GH", "gh")):
        sys.exit(f"software-factory: {GONE}")
    try:
        sys.exit(a.run(a))
    except ship.Fail as e:
        sys.exit(f"software-factory: {e}")
