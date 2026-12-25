#!/usr/bin/env python3
"""The reader of the part `slack`. It reads the channel in which a team asks for reviews of its pull requests, and gives

- signals: for each message there in which the user links an open pull request of theirs, `asked`, and `words` for each
  reply that somebody else, not a bot, wrote in its thread;
- reviews: each pull request that anybody posted there since the last read. The core leaves out those that are over,
  taken or the user's own.

A check mark on a message counts for nothing here: who approved what is read on GitHub.

The first calls ask who the user is in Slack and what the channel holds since the last read, or since the previous
weekday when that is earlier; at first, and at most, for LOOKBACK. It is read from its newest message back, PAGES pages
at most: what is older in a busier channel is left out, and said. The next calls read the thread of each such message.
`keep` is {"read": <when>, "requests": {<ts of a message>: [<each pull request it links>]}}: a request stays while its
pull request is open, however old the message is. A `ts` is Slack's id of a message in its channel, and its time."""
import json
import re
import sys
from datetime import datetime, timedelta
from typing import NamedTuple

SERVER = "claude.ai Slack"
LOOKBACK = 14 * 86400       # how far back the channel is read at most, and a request is kept with no open pull request
PAGES = 10                  # of 100 messages, one after the other: the core stops a read after 12 rounds
OVERLAP = 600               # a message posted while the last read's pages were read
GONE = "thread_not_found"   # Slack's error for the thread of a message that was deleted
PR_URL = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+/pull/\d+")
UNFURL = re.compile(r"^(?:> )?App notification from ", re.M)   # below it: the preview of a link, which nobody typed
CURSOR = re.compile(r"cursor: `([^`]+)`")


class Stop(Exception):
    """The read can't go on; the text is one line for the user."""


class Message(NamedTuple):
    ts: str
    name: str
    mail: str
    text: str
    prs: list


def since(now):
    """Local midnight of the previous weekday; on a Monday, of last Thursday."""
    t = datetime.fromtimestamp(now)
    back = {1: 4, 7: 2}.get(t.isoweekday(), 1)   # Sunday: from Friday
    return int((t.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=back)).timestamp())


def day(t):
    return f"{datetime.fromtimestamp(t):%m-%d %H:%M}"


def messages(text):
    """The messages in a channel's or a thread's text, a thread's own first. Slack puts "> " before each line that
    somebody typed, so nobody can type the lines this looks for."""
    if not text.startswith("Channel: "):
        raise ValueError(text[:80])
    out = []
    for block in re.split(r"^(?:=== Message from |From: )", text, flags=re.M)[1:]:
        head = block.partition("\n")[0]
        mails = re.findall(r"<([^<>]*)> \(", head)   # the last one: a name may hold one too
        typed = "\n".join(re.findall(r"^> ?(.*)$", UNFURL.split(block)[0], re.M))
        out.append(Message(re.search(r"^Message TS: ([\d.]+)", block, re.M)[1], re.split(r" [<(]", head)[0],
                           mails[-1] if mails else "", typed, list(dict.fromkeys(PR_URL.findall(typed)))))
    return out


def call(tool, **args):
    return {"server": SERVER, "tool": tool, "args": args}


def made(ask, tool):
    """The answer to each call of `tool` so far."""
    return [json.loads(a["text"]) for a in ask["answers"] if a["tool"] == tool and "text" in a]


def threads(ask):
    """{ts: its thread's messages, none when it was deleted} for each thread read so far."""
    return {a["args"]["message_ts"]: messages(json.loads(a["text"])["messages"]) if "text" in a else []
            for a in ask["answers"] if a["tool"] == "slack_read_thread"}


def channel(ask):
    """The channel's messages so far, oldest first."""
    found = [m for page in made(ask, "slack_read_channel") for m in messages(page["messages"])]
    return sorted(found, key=lambda m: float(m.ts))


def start(ask):
    """From when on the channel is read."""
    now = ask["now"]
    return min(since(now), max(ask["keep"].get("read", 0) - OVERLAP, since(now - LOOKBACK)))


def mine(ask):
    """The user's mail address in Slack, which each of their messages carries."""
    found = re.search(r"^\S+@\S+$", made(ask, "slack_read_user_profile")[0]["result"], re.M)
    if not found:
        raise Stop("Slack does not show your mail address, so your messages can't be told from those of others: "
                   "let your Slack profile show it")
    return found[0]


def is_open(prs, ask):
    return not set(prs).isdisjoint(ask["prs"])


def asked(ask):
    """{ts of a message of the user: the pull requests it links}, in what was read of the channel or known from before.
    One with no open pull request stays for LOOKBACK: the list of open ones may lag, and one may reopen."""
    me = mine(ask)
    found = {m.ts: m.prs for m in channel(ask) if m.mail == me and m.prs}
    return {ts: prs for ts, prs in {**ask["keep"].get("requests", {}), **found}.items()
            if is_open(prs, ask) or float(ts) > ask["now"] - LOOKBACK}


def calls(ask):
    """Every call that the answers so far ask for, made or not."""
    place = {"channel_id": ask["settings"]["channel"], "response_format": "detailed"}
    # Without `latest`, Slack gives the oldest page first.
    window = {**place, "oldest": str(start(ask)), "latest": str(ask["now"]), "limit": 100}
    pages = made(ask, "slack_read_channel")
    cursors = [m[1] for page in pages if (m := CURSOR.search(page["pagination_info"]))]
    out = [call("slack_read_user_profile", response_format="concise"), call("slack_read_channel", **window),
           *(call("slack_read_channel", **window, cursor=c) for c in cursors[:PAGES - 1])]
    if len(pages) == PAGES or len(pages) > len(cursors):   # the last page has no cursor
        out += [call("slack_read_thread", **place, message_ts=ts, limit=1000)
                for ts, prs in asked(ask).items() if is_open(prs, ask)]
    return out


def finished(ask):
    now, read, me, place = ask["now"], ask["keep"].get("read", 0), mine(ask), ask["settings"]["channel"]
    requests, signals, seen = {}, [], threads(ask)

    def signal(kind, name, m, prs, ts):
        return {"id": name, "kind": kind, "prs": prs, "text": " ".join(m.text.split())[:160], "at": int(float(m.ts)),
                # Slack can't say who else may push to a repo.
                "by": {"name": m.name, "trusted": m.mail == me, "user": m.mail == me},
                "about": {"channel": place, "ts": ts}}

    for ts, prs in asked(ask).items():
        thread = seen.get(ts)
        if thread is not None:   # what the message says now: it may have been changed, or deleted
            prs = thread[0].prs if thread else []
        if prs:
            requests[ts] = prs
        if thread and is_open(prs, ask):
            signals.append(signal("asked", f"asked {ts}", thread[0], prs, ts))
            signals += [signal("words", f"reply {ts} {m.ts}", m, prs, ts) for m in thread[1:]
                        if m.mail != me and not m.mail.endswith("@slack-bots.com")]
    after, posted = read - OVERLAP if read else since(now), {}
    for m in channel(ask):
        for pr in m.prs if float(m.ts) > after else ():
            posted.setdefault(pr, {"pr": pr, "at": int(float(m.ts)), "about": {"channel": place, "ts": m.ts}})
    kinds = [s["kind"] for s in signals]
    first, last_page = start(ask), made(ask, "slack_read_channel")[-1]
    gap = read if 0 < read < first else first
    until = float(channel(ask)[0].ts) if CURSOR.search(last_page["pagination_info"]) else first
    missed = f", nothing read from {day(gap)} to {day(until)}" if gap < until else ""
    return {"signals": signals, "reviews": [*posted.values()], "whole": not missed,
            "keep": {"read": now, "requests": requests},
            "said": f"your requests for review: {kinds.count('asked')}, replies to them: {kinds.count('words')}, "
                    f"pull requests posted since {day(after)}: {len(posted)}{missed}"}


def answer(ask):
    if not ask["settings"].get("channel"):
        raise Stop('say in which Slack channel your team asks for reviews, by its id: write channel = "C0123ABCD" '
                   "under [part.slack] in your settings")
    for a in ask["answers"]:
        if "error" in a and GONE not in a["error"]:
            raise Stop(f"Slack answered \"{a['error'].strip().splitlines()[0][:150]}\". Check the channel's id under "
                       f"[part.slack] in your settings; if you are signed out, run /mcp and pick {SERVER}")
    have = [call(a["tool"], **a["args"]) for a in ask["answers"]]
    left = [c for c in calls(ask) if c not in have]
    return {"calls": left} if left else finished(ask)


if __name__ == "__main__":
    try:
        out = answer(json.load(sys.stdin))
    except Stop as e:
        out = {"error": str(e)}
    except Exception as e:   # half a read would look like a quiet day
        out = {"error": f"Slack's answer has a form that this version can't read ({e!r:.150}): update the plugin, "
                        "or report it"}
    print(json.dumps(out))
