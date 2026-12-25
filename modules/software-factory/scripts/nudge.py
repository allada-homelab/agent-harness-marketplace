"""The line at the first session of the day: how many open pull requests wait only for the user's yes.

hooks/hooks.json runs this in the background at the start of a session, because reading GitHub takes seconds. What such
a hook prints reaches Claude with the next turn and is shown to nobody, so the text asks Claude to pass it on."""
import json
import os
import re
import subprocess
import sys
import time

import my_prs
import rows
import sets
import settings


def attended(event):
    """Whether somebody just opened this session to work in it. A resumed one starts with another `source`."""
    return (event["source"] == "startup"
            and "CLAUDE_JOB_DIR" not in os.environ   # only a background session has it
            # "0" in `claude -p`. The docs don't name this variable: without it nothing is said.
            and os.environ.get("CLAUDE_CODE_SESSION_ATTENDED") == "1"
            # Another agent that was started from a Claude Code session inherits its variables, not its id.
            and os.environ.get("CLAUDE_CODE_SESSION_ID") == event["session_id"])


def repo_of(folder):
    """The "owner/name" that the clone around `folder` comes from, or ""."""
    origin = subprocess.run(["git", "-C", folder, "remote", "get-url", "origin"], capture_output=True, text=True).stdout
    found = re.search(r"[:/]([^:/]+/[^:/]+?)(\.git)?/?$", origin.strip())
    return found[1] if found else ""


def switched_off(repo, mine):
    """Whether `repo` is in one of the user's groups, but in none that is on."""
    grouped = any(settings.fits(repo, mine.patterns(group)) for group in mine.groups)
    return grouped and not settings.fits(repo, mine.patterns())


def waiting(mine, now):
    """How many pull requests wait only for the user's yes, as the list counts them."""
    return rows.waiting(rows.build(my_prs.search(mine), mine, sets.sessions(), now))


def main():
    event, now = json.load(sys.stdin), time.time()
    state = settings.state()
    today = state / time.strftime("nudged-%Y-%m-%d", time.localtime(now))
    if not attended(event) or today.exists():
        return
    mine = settings.load()
    if switched_off(repo_of(event["cwd"]), mine):
        return
    n = waiting(mine, now)   # when this fails, the day's line is still to come
    state.mkdir(parents=True, exist_ok=True)
    for earlier in state.glob("nudged-*"):
        if earlier != today:
            earlier.unlink(missing_ok=True)
    try:
        today.touch(exist_ok=False)
    except FileExistsError:   # another session that started at the same time was faster
        return
    if n:
        what, them = ("1 PR waits", "it") if n == 1 else (f"{n} PRs wait", "them")
        line = f'{what} only for your yes: say "show {them}"'
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": (
            "The user's software-factory plugin has one line a day for them. They can't see it here, so it belongs in "
            f"your next reply, word for word:\n{line}\n"
            "When they say it, that is the skill /software-factory:prs.")}}))
