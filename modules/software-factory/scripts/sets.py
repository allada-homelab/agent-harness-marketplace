"""Which pull requests (PRs) belong together: the Claude Code sessions open on this computer, who is at work on a PR,
which other PRs its merge would land too, and which PRs the settings leave alone or hide."""
import json
import os
from datetime import datetime
from pathlib import Path

import items
import names
import ship
from settings import fits


def alive(pid):
    try:
        os.kill(pid, 0)
    except OSError:   # "not permitted" too: that number belongs to another user's program now
        return False
    try:   # a container often has nobody who clears away what has ended: Linux still lists it, as Z
        return Path(f"/proc/{pid}/stat").read_bytes().rpartition(b")")[2].split()[0] != b"Z"
    except OSError:   # macOS has no such file
        return True


def sessions():
    """{link id: {"name", "busy", "here"}} of the sessions open on this computer. The link id is what Claude Code writes
    into the text of a PR; `here` is the session this runs in. Raises ship.Fail."""
    found = {}
    folder = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "sessions"
    for path in folder.glob("*.json"):   # keys lie beside them: open nothing else
        try:
            one = json.loads(path.read_text())
            runs = alive(one["pid"])
        except FileNotFoundError:   # closed since the folder was read
            continue
        except (OSError, ValueError, KeyError) as e:
            raise ship.Fail(f"can't tell which Claude Code sessions are open: {path} can't be read ({e}). Try again; "
                            "if that doesn't help, delete that file") from e
        link = one.get("bridgeSessionId")
        if link and runs:
            # Not by its link id: a session in the Claude app doesn't tell its commands that one.
            # Besides `idle` and `busy` there are `waiting` (for the user, in the middle of its work) and `shell` (a
            # command still runs, such as one that watches a PR).
            found[link] = {"name": one.get("name") or link, "busy": one.get("status") != "idle",
                           "here": str(one["pid"]) == os.environ.get("CLAUDE_PID")}
    return found


def at_work(pr, prs, open_sessions, now):
    """Why somebody still seems to be at work on `pr`, in words, or "". `prs` is the whole list, with `pr` in it."""
    link = pr["session"]
    its = open_sessions.get(link, {"busy": False, "here": False})
    if its["here"]:
        return ""
    if its["busy"]:
        return f'session "{its["name"]}" is on it'
    if link:   # also a session on another computer, which only GitHub shows
        together = [p for p in prs if p["session"] == link]
        opened = [(p["createdAt"], "opened", p["ref"]) for p in together]
        pushed = [(p["pushed"], "pushed", p["ref"]) for p in together]
        at, what, ref = max(opened + pushed)
        if len(together) > 1:
            what = f"{ref} was {what}"
    else:
        at, what = pr["pushed"], "pushed"
    minutes = int((now - datetime.fromisoformat(at).timestamp()) // 60)
    if minutes >= 15:
        return ""
    ago = "less than a minute" if minutes < 1 else "1 minute" if minutes == 1 else f"{minutes} minutes"
    return f"{what} {ago} ago"


def claimed(prs, now):
    """{url: who is on it, in words} for each of these PRs that an agent of the factory has a claim on: on the PR, on
    one of its items or on its ask. Empty where nobody can say, such as without switchboard."""
    import sidebar   # here, not at the top: sidebar imports this module, by way of evidence

    known, repos = items.known(), {pr["repo"] for pr in prs}
    try:
        claims = sidebar.claims(now, known, repos)
    except ship.Fail:
        return {}
    at = {name: claim["holder"] for name, claim in claims.items() if sidebar.agent_on(claim)}
    found = {}
    for pr in prs:
        its = (names.ref(pr["url"], repos), *names.tied(pr, known), *names.asks(pr["headRefName"]))
        if who := next((at[name] for name in its if name in at), ""):
            found[pr["url"]] = f'session "{who}" is on it'
    return found


def busy(prs, open_sessions, now):
    """{url: why somebody seems to be at work on it, in words, or ""} for each of `prs`, the whole list."""
    by_claim = claimed(prs, now)
    return {pr["url"]: by_claim.get(pr["url"]) or at_work(pr, prs, open_sessions, now) for pr in prs}


def brings(pr, prs):
    """Refs of the other open PRs whose commits a merge of `pr` would land too, all of them or some. A PR that lies
    whole inside another one brings nothing of it. When each has commits of its own beside the shared ones, both name
    the other: nothing here says whose the shared ones are."""
    if pr["baseRefName"] != pr["default"]:
        return []
    mine = set(pr["shas"])
    others = [(other["ref"], set(other["shas"])) for other in prs if other["url"] != pr["url"]
              and other["repo"] == pr["repo"] and other["state"] == "OPEN" and other["shas"]]
    # Two PRs built on the same third one share only the commits of that one, and it is named already.
    rest = mine.difference(*(theirs for _, theirs in others if theirs <= mine))
    return [ref for ref, theirs in others if theirs <= mine or (theirs & rest and not mine < theirs)]


def _named(pr, entries):
    """Is `pr` meant by one of `entries`: the end of its first commit's author name, or its repo?"""
    return pr["first_author"].endswith(entries) or fits(pr["repo"], entries)


def left_alone(pr, settings):
    """Shown, but never offered."""
    return _named(pr, settings.leave)


def hidden(pr, settings):
    """Not shown, only counted."""
    return _named(pr, settings.hide)
