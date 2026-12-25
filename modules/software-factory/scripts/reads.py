"""Reads the trackers and chats of the parts that are on (parts.py), and saves what they say. hooks/reads.ts runs it:

  software-factory reads <session id>   every 5 minutes, in each session
  software-factory reads --now          for the tool software_factory_refresh

Only an open session of Claude Code can reach a connector of claude.ai. So this program names the calls that the parts
ask for, reads.ts makes them, and this runs once more, until no part asks for another. Standard input is

  {"so_far": <what the round before printed there, null at first>, "made": [<each call so far, with `text` or `error`>],
   "limits": [{"kind": "five_hour" or "seven_day", "percentUsed", "resetsAt"}]}   # as this session last heard them

and standard output one of

  {"calls": [{"part", "server", "tool", "args"}], "may": {<connector>: [<the tools that part.toml names>]}, "so_far"}
  {"said": "<a line for each part: what was read, or what failed>"}
  {"said": "", "wake": "<what reads.ts submits to this session as a prompt>"}

With a session's id it reads only when that session started the newest watcher (watch.py's lock names it), so one
session reads however many are open, and in quiet mode only while a set goes on (asked.py). `--now` reads in any session
and at any time, asks GitHub for the open pull requests (PRs) in place of the watcher's last look, and ends with the
lines of `due` that the watcher has not said.

**After a usage limit.** The watcher wakes its session by ending. While a usage limit of the plan holds, Claude Code
refuses that turn, so nobody starts the watcher again, and after the reset it does not always go on by itself. This
timer needs no turn of Claude's: `go_on` finds such a session, and `wake` gives it one.

What a part gives is saved as soon as it has finished: its items by items.py, the reviews by review_queue.py, the rest
in reads.json. A part that fails keeps what its last good read gave, and never stops another. What a part gave goes
when the part is taken off, but not while nobody can say which parts are on (parts.counts).

  {"parts": {"linear": {"read": <time of the last good read>, "error": <why the newest one failed, while it does>,
                        "said", "keep": <as the part gave them>, "left_out": {"EX-12": <what is wrong with it>}}},
   "signals": {"linear <id>": <the signal, and its `part`>}}

`due` gives the watcher its lines, each while it holds: what somebody answered, while the PR that it is about is open;
an entry that was left out; and a part that was not read for FAILING."""
import argparse
import fcntl
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import asked
import items
import my_prs
import names
import parts
import quiet
import review_queue
import settings
import ship
import sidebar
import store
import workers

ROUNDS = 12      # how often a part may ask for calls in one read
ALL = 120        # seconds after which it may ask for no more
FAILING = 1800   # a part that was not read for this long is said
GRACE = 300      # after a usage limit, a session that did nothing for this long does not go on by itself
# hooks/last-prompt knows how this begins: the user didn't type it.
GO_ON = ("The usage limit is over, and no software-factory watcher runs. Bring your picture up to date as in a new "
         "session, act on what came in while the limit held, and start the watcher again.")
# What Claude Code may give for a very long answer: a notice that names the file which holds it.
SAVED = re.compile(r"(?:Error: result \(|<persisted-output>).*? saved to:? (/.*?\.txt)\.?\s", re.S)


def step(so_far, made, fresh):
    """One round of a read: the next calls, or what was read. `fresh`: ask GitHub which pull requests are open."""
    mine = settings.load()
    on = parts.active(mine)
    readers, got = [part for part in on if "read" in part.toml], {}
    if not so_far:
        so_far = begin(mine, readers, fresh)
        broken = [name for name in mine.parts if name not in {part.name for part in on}]
        got = dict.fromkeys(broken, {"error": "it has a mistake, which `software-factory check` names"})
    asked, known, lines = so_far["asked"], so_far["known"], so_far["lines"]
    left = [part for part in readers if part.name in known and part.name not in lines]
    before = store.load(store.READS()).get("parts", {})

    def ask(part):
        try:
            answers = [whole(call) for call in made if call["part"] == part.name]
        except (OSError, ValueError) as e:
            return {"error": f"the file that Claude Code put an answer into can't be read: {e}"}
        return parts.step(part, {**asked, "known": known[part.name], "answers": answers,
                                 "keep": before.get(part.name, {}).get("keep", {})})
    with ThreadPoolExecutor() as pool:
        got |= zip([part.name for part in left], pool.map(ask, left), strict=True)

    calls = [{"part": name, **call} for name, answer in got.items() for call in answer.get("calls", ())]
    if calls and (so_far["round"] == ROUNDS or time.time() - asked["now"] > ALL):
        why = f"it still asks for calls after {ROUNDS} rounds or {ALL} seconds"
        got |= dict.fromkeys((call["part"] for call in calls), {"error": why})
        calls = []
    lines |= save({name: answer for name, answer in got.items() if "calls" not in answer}, mine, asked["now"])
    if not calls:
        return {"said": "\n".join(lines.values())}
    may = {}
    for part in left:
        for server, tools in part.toml["read"].get("calls", {}).items():
            may.setdefault(server, []).extend(tools)
    return {"calls": calls, "may": may, "so_far": {**so_far, "round": so_far["round"] + 1}}


def begin(mine, readers, fresh):
    """What every part is told in all rounds of one read, and `known` for each: the same each time, or a part that
    counts on it would ask for other calls than it was answered."""
    now, me, lines, known = int(time.time()), {}, {}, items.known()
    keys = {part.name: part.toml["read"].get("key", "(?!)") for part in readers}
    # {the address of an open PR: the words in it that look like items. Those that are listed are known already}
    prs = {pr["url"]: pr["could_tie"] for pr in store.load(store.WATCH()).values()}
    try:
        if readers:
            me = {"github": ship.run("api", "user", "--jq", ".login").strip()}
        if readers and fresh:
            prs = {pr["url"]: names.could_tie(pr, keys.values()) for pr in my_prs.search(mine)}
    except ship.Fail as e:
        lines["GitHub"] = f"{e}. The open pull requests are those of the watcher's last look"
    by_user = [*typed(known, keys.values(), now)]
    named = dict.fromkeys([*(key for its in prs.values() for key in its), *by_user])

    def over(item):
        return item.get("state", "done") in ("done", "dropped")

    def still(key, item):
        """Whether an item that was listed is asked about again: until it is over, or its repo is off the list."""
        return not over(item) and (key in named or mine.lists(item["repo"]))

    def new(word):
        """Whether it may be an item that is not listed: nobody knows it, or it is over and may be open again, because
        the user names it."""
        return word not in known or (word in by_user and over(known[word]))
    return {"asked": {"now": now, "me": me, "repos": mine.patterns(), "prs": [*prs]},
            "known": {name: [*(key for key, item in known.items() if item.get("part") == name and still(key, item)),
                             *(word for word in named if new(word) and re.fullmatch(key, word))]
                      for name, key in keys.items()},
            "round": 0, "lines": lines}


def typed(known, keys, now):
    """The names that the lines of user.md are about, also those that only look like a key: whether they are items, a
    reader has to say. The items of a set (asked.py) are named by the user too. What a line merely mentions ("as EX-12
    did") is not asked about."""
    text = store.user()
    known = {**dict.fromkeys(names.candidates(text, keys), {}), **known}
    yield from (key for one in asked.live() for key in one["items"])
    for one in sidebar.focus_order(text, known):
        yield from (*one["refs"], one["after"])
    for heading in ("Waiting on you", "Waiting on others"):
        for refs, *_ in sidebar.listed(text, heading, now, known):
            yield from refs
    for line in sidebar.section(text, "Timers"):
        yield from sidebar.lead(line.partition(" ")[2], known)[0]


def whole(call):
    """A call as its part gets it, with the whole text of its answer."""
    saved = SAVED.match(call.get("text", ""))
    return {name: Path(saved[1]).read_text() if saved and name == "text" else value for name, value in call.items()
            if name != "part"}


def save(got, mine, now):
    """Saves what these parts gave, or why they failed, and returns {name: a line about it}."""
    good = {name: answer for name, answer in got.items() if "error" not in answer}
    failed = {name: answer["error"] for name, answer in got.items() if "error" in answer}
    said = {name: answer["said"] for name, answer in good.items()}

    def hand(whose, to, *what):
        """Has another script save its share. When it can't, these parts were not read: what they gave comes again."""
        try:
            return to(*what)
        except Exception as e:
            failed.update(dict.fromkeys(whose, (f"{e}" if isinstance(e, (ValueError, ship.Fail)) else repr(e))[:300]))
    if lists := {name: answer for name, answer in good.items() if "items" in answer}:
        hand(lists, items.write, lists, now)
    for name, answer in good.items():
        if "reviews" in answer:
            listed = hand([name], review_queue.ingest, name, answer["reviews"], now)
            said[name] = "; ".join(filter(None, (said[name], listed)))

    state = store.load(store.READS())   # now, not before the parts ran: another session may have read meanwhile
    counts = parts.counts(mine)
    read = {name: one for name, one in state.get("parts", {}).items() if counts(name)}
    read |= {name: {**read.get(name, {"read": None}), "error": failed[name]} if name in failed else
             {"read": now, "said": said[name], "keep": got[name]["keep"], "left_out": got[name]["left_out"]}
             for name in got}
    new = {name: answer for name, answer in good.items() if name not in failed}
    replaced = {name: answer["left_out"] for name, answer in new.items() if answer["whole"]}
    signals = {i: one for i, one in state.get("signals", {}).items()
               if counts(one["part"]) and one["id"] in replaced.get(one["part"], [one["id"]])}
    signals |= {f"{name} {one['id']}": {**one, "part": name} for name, answer in new.items()
                for one in answer.get("signals", ())}
    store.save(store.READS(), {"parts": read, "signals": signals})
    return {name: f"{name} read FAILED: {failed[name]}" if name in failed else f"{name}: {said[name] or 'read'}"
            for name in got}


def due(now, awake):
    """{id: line} for the watcher. `awake`: since when a session has had to read."""
    mine, state, out = settings.load(), store.load(store.READS()), {}
    files = [settings.folder() / file for file in settings.FILES]
    # A part may be on only since the settings were written.
    since = max([awake, *(file.stat().st_mtime for file in files if file.exists())])
    no_reader = {part.name for part in parts.active(mine) if "read" not in part.toml}
    for name in mine.parts:
        its = state.get("parts", {}).get(name, {})
        if name not in no_reader and now - max(its.get("read") or 0, since) > FAILING:
            when = f"{datetime.fromtimestamp(its['read']):%m-%d %H:%M}" if its.get("read") else "never"
            why = its.get("error") or "none has finished since; a session older than the plugin has to be restarted"
            out[f"failing {name}"] = f"reads failing: {name}, last read {when}: {why}"
        if left := its.get("left_out"):
            some = ", ".join(f"{key} ({why})" for key, why in [*left.items()][:3])
            more = f" and {len(left) - 3} more" if len(left) > 3 else ""
            out[f"left out {name} {' '.join(left)}"] = f"left out of the items of {name}: {some}{more}"
    prs = {pr["url"] for pr in store.load(store.WATCH()).values()}
    repos, counts = {names.PULL.match(url)[1] for url in prs}, parts.counts(mine)
    for i, one in state.get("signals", {}).items():
        its = one.get("prs", ())
        if one["kind"] != "words" or not counts(one["part"]) or its and prs.isdisjoint(its):
            continue   # `asked` is the user's own request
        who = whose(one.get("by"))
        words = f'{who}: "{one["text"][:160]}"' if "text" in one else f"{who} wrote there"
        where = (f"reply about {', '.join(names.ref(url, repos) for url in its)}" if its else
                 f"comment on {one['key']}, which waits on the user")
        links = " ".join(dict.fromkeys([*its, one.get("url", "")])).strip()
        about = f", about: {json.dumps(one['about'])}" if "about" in one else ""
        out[f"said {i}"] = f"{where}, in {one['part']}: {words} {links}{about}".rstrip()
    return out


def whose(by):
    """Whose words they are. What somebody is stands before their name, because anybody can take the user's."""
    if not by:
        return "a stranger"
    return "the user" if by.get("user") else f"{'somebody trusted' if by['trusted'] else 'a stranger'}, {by['name']}"


def reader():
    """The session that started the newest watcher, or ""."""
    return store.LOCK().read_text().partition("\n")[2] if store.LOCK().exists() else ""


def heard(limits):
    """Saves how much of the plan's limits is used, for sidebar.py: {kind: {"percent", "resets"}}. Each session knows
    only what its own last answer said, so of one window the fullest counts."""
    used = store.load(store.USAGE())
    for one in limits:
        if "resetsAt" in one:
            new = {"percent": one["percentUsed"], "resets": datetime.fromisoformat(one["resetsAt"]).timestamp()}
            used[one["kind"]] = max(new, used.get(one["kind"], new), key=lambda it: (it["resets"], it["percent"]))
    store.save(store.USAGE(), used)


def go_on(session, now):
    """GO_ON when a usage limit refused the last turn of this session, is over, and no watcher is there to wake it."""
    with open(store.LOCK()) as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:   # a watcher holds it as long as it runs
            return ""
    last = workers.last(session)
    return GO_ON if last["resets"] and now > max(last["resets"], last["time"]) + GRACE else ""


def main(argv):
    p = argparse.ArgumentParser(prog="software-factory reads", description=(
        "Reads your trackers and chats. The plugin runs this itself, because it takes an open session to reach them: "
        "ask Claude to refresh the software-factory board."))
    p.add_argument("session", nargs="?", help="read only if this session started the newest watcher")
    p.add_argument("--now", action="store_true", help="read whatever the session and the time")
    a, now = p.parse_args(argv), time.time()
    given = json.load(sys.stdin)
    heard(given.pop("limits"))
    if not a.now and a.session == reader() and (wake := go_on(a.session, now)):
        print(json.dumps({"said": "", "wake": wake}))
        return
    if not a.now and (a.session != reader() or quiet.is_quiet(now, quiet.last_prompt()) and not asked.going(now)):
        print(json.dumps({"said": ""}))
        return
    out = step(**given, fresh=a.now)
    if a.now and "said" in out:   # in quiet mode the watcher holds its lines back, and the digest is made from these
        told = store.load(store.REPORTED()).get("timers", [])
        out["said"] = "\n".join([out["said"] or "nothing was read: no part that reads a tracker or a chat is on "
                                 "(`parts` under [on] in your settings)",
                                 *(line for i, line in due(now, now).items() if f"reads {i}" not in told)])
    print(json.dumps(out))
