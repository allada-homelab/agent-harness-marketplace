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
import session
import sets
import settings


def attended(event):
    """Whether somebody just opened this session to work in it. A resumed one starts with another `source`."""
    # Another agent that was started from a Claude Code session inherits its variables, not its id.
    if event["source"] != "startup" or os.environ.get("CLAUDE_CODE_SESSION_ID") != event["session_id"]:
        return False
    kind = session.kind()   # where it can't be told, nothing is said
    return kind == "terminal" or kind == "app" and begun(event["transcript_path"])


def begun(transcript):
    """Whether an app session has its first prompt. The user begins one with a prompt, and seconds later its transcript
    is there. But `claude remote-control` also opens an empty one when it starts, maybe with nobody at the computer:
    that one must not use up the day's line."""
    for _ in range(30):
        if os.path.exists(transcript):
            return True
        time.sleep(1)
    return False


def repo_of(folder):
    """The "owner/name" that the clone around `folder` comes from, or ""."""
    origin = subprocess.run(["git", "-C", folder, "remote", "get-url", "origin"], capture_output=True, text=True).stdout
    found = re.search(r"[:/]([^:/]+/[^:/]+?)(\.git)?/?$", origin.strip())
    return found[1] if found else ""


def switched_off(repo, mine):
    """Whether `repo` is in one of the user's groups, but in none that is on."""
    grouped = any(settings.fits(repo, mine.patterns(group)) for group in mine.groups)
    return grouped and not settings.fits(repo, mine.patterns())


def main():
    event, now = json.load(sys.stdin), time.time()
    state = settings.state()
    today = state / time.strftime("nudged-%Y-%m-%d", time.localtime(now))
    if today.exists() or not attended(event):
        return
    mine = settings.load()
    if switched_off(repo_of(event["cwd"]), mine):
        return
    # When this fails, the day's line is still to come.
    n = rows.waiting(rows.build(my_prs.search(mine), mine, sets.sessions(), now))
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
