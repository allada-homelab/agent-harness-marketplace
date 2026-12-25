"""What may happen without asking the user: only what a rule under [[alone]] in their settings allows. Some pull
requests wait for their yes whatever a rule says."""
import os
import re
from pathlib import PurePosixPath

import parts
from settings import fits, folder

SECTION = {"land": "merge", "repair": "fix"}   # where the list has the pull requests that a rule can be about
ASKS = re.compile(r"^\W*Asks:", re.M | re.I)   # a line of a pull request's text that the user has to answer first
# The factory's own settings, parts and words, by the names it gives them: they may be those of another computer.
SETTINGS = re.compile(r"(^|/)(user|account|repos|part)\.toml$|(^|/)software-factory/(words|parts)/"
                      r"|^\.agents/deploys-on-merge$")
# Hooks, workflows, and what says who or what may do something.
GUARDS = re.compile(r"(^|/)(\.?(git)?hooks|\.husky)/|(^|/)hooks\.json$|^\.github/(workflows|actions)/"
                    r"|(^|/)[^/]*settings[^/]*\.(json|ya?ml|toml)$|^\.claude/(approvals|classifiers)")


def may(do, what, settings, facts):
    """The user's own sentence that lets `do` happen without asking, or "" when it waits for their yes.

    `what`: for "land" and "repair" one of the user's pull requests as `rows.build` gives it, because what the list says
    about it counts here too; for the others anything with its `repo`. `facts` are those of that repo. The caller still
    has to see that nothing is paused, and Claude reads the sentence beside the change: it may hold an exception."""
    repo = what["repo"]
    mistakes = [m for m in settings.mistakes if m.repos is None or fits(repo, m.repos)]
    if mistakes or facts["wrong"] or parts.wrong(settings):   # nobody knows what that line should have said
        return ""
    if do in SECTION and (what["section"] != SECTION[do] or what["at_work"]):
        return ""
    # A mark is what the user should know before their yes, so it needs one. Only pr-flow, which merges, can tell a repo
    # that has no checks from checks that did not start.
    if do == "land" and (set(what["marks"]) - {"no checks"} or ASKS.search(what["body"])):
        return ""
    return next((rule.said for rule in settings.alone if rule.do == do and fits(repo, rule.repos)
                 and (do != "land" or covers(rule, what["paths"]))), "")


def covers(rule, paths):
    """Whether a rule for "land" covers a change of these files, old names of renamed ones included."""
    if not paths or behind_a_link(paths) or any(map(SETTINGS.search, paths)):   # None: they could not be read whole
        return False
    return not rule.only or all(under(path, rule.only) and not GUARDS.search(path) for path in paths)


def under(path, places):
    """Whether `path` is one of these files or lies in one of these folders."""
    return any(f"{path}/".startswith(f"{place.rstrip('/')}/") for place in places)


def behind_a_link(paths):
    """Whether the user's settings folder has a link to one of these files of a repo, or to a folder it lies in: their
    settings may stand in a repo of their own under any name."""
    top = folder()   # the deepest is parts/<name>/words/<step>.md
    places = [top, *(place for depth in range(1, 5) for place in top.glob("/".join("*" * depth)))]
    linked = {real for place in places if (real := os.path.realpath(place)) != os.path.abspath(place)}
    return any(f"{real}/".endswith(f"/{part}/") for real in linked for path in paths
               for part in (path, *PurePosixPath(path).parents[:-1]))
