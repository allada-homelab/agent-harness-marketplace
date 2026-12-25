"""The user's items, as the readers of their parts list them (parts/README.md), and what follows from them: what
to propose for "next up", and when to ask the user to groom.

`write` saves in items.json what a round of reads gave:

  {"written_at": "2026-12-15T17:40:00+00:00",
   "tickets": {"EX-12": {
      "title", "url", "part", "repo", "repo_path", "due", "needs", "group", "mine", "prs", "closes":
                               as its part gives them, null for what it leaves out
      "priority": 2,           1 most urgent to 4, 0 none
      "state", "status",       the item's `state`, and its `word`, the tracker's own name for that
      "trusted": true,         whether the one who wrote its text is
      "groomed", "picked",     its marks; a step that is off for its repo counts as done
      "needs_input": false,    its mark `asks`, unless the user has answered since; for one that landed: their own test
      "blocked_by": ["EX-9"],  the needs that are still open
      "done": false,           it holds up nobody any more: landed, done or dropped
      "landed": false,         merged, but the tracker still wants something
      "rests": true,           only after a merge that `merged` noted: it does not start by itself
      "merged": 1798127000}},  only from such a merge until the next read: when that was
   "pool": ["EX-21"],               the user's items that are up now, not in their order, nobody on them, best first
   "suggested": ["EX-21"],          the first of them, proposed to fill "next up": the user confirms
   "unclear": [],                   the candidates when no due date or priority ranks them
   "lull_since": null,              since when nothing is ready, asked or worked on
   "groom_prompt": null,            or {"at", "not_groomed": 4, "shown_until"}
   "groomed": ["EX-12"],            what `software-factory items groomed` recorded, kept over the reads
   "picked": {"EX-12": "Todo"},     the same for `picked`, with its `status` then: the `asks` that it had there is
                                    answered, and one that comes with another status is a new question
   "done": ["EX-5"]}                each key known to be over, kept over the reads

An item that is done or dropped leaves `tickets` with the next read and stays in `done`, until a read calls it open."""
import argparse
import time
from datetime import UTC, datetime

import asked
import names
import parts
import pauses
import settings
import ship
import store
import words

STALE = 2 * 3600          # a read older than this says nothing about what may start: no tags beat wrong ones
NEXT_UP = 5               # rows "next up" shows at most: suggestions fill it up to this
GROOMED_MIN = 2           # fewer groomed items in "next up" than this: ask to groom
LULL = 2 * 3600           # nothing for the user or an agent this long: ask to groom
PROMPT_EVERY = 20 * 3600  # at most one such question per working day
PROMPT_SHOWN = 24 * 3600  # how long its row stays unless dismissed
OVER = ("landed", "done", "dropped")   # the states of an item that holds up nobody
# What there is before the first read.
BEFORE = {"tickets": {}, "pool": [], "suggested": [], "unclear": [], "groomed": [], "picked": {}, "done": [],
          "lull_since": None, "groom_prompt": None}


def iso(t):
    return datetime.fromtimestamp(t, UTC).isoformat(timespec="seconds")


def epoch(s):
    return datetime.fromisoformat(s).timestamp()


def read():
    """What items.json holds, or None before the first read. The items of a part that is off are not there."""
    state = store.load(store.ITEMS(), lambda: None)
    counts = parts.counts(settings.load())
    return state and _only({**BEFORE, **state}, lambda ticket: counts(ticket["part"]))


def _only(state, wanted):
    """The state with those items that `wanted` takes."""
    tickets = {key: t for key, t in state["tickets"].items() if wanted(t)}
    return {**state, "tickets": tickets, "groom_prompt": state["groom_prompt"] if tickets else _gone(state),
            **{name: [key for key in state[name] if key in tickets] for name in ("pool", "suggested", "unclear")}}


def _gone(state):
    """The question to groom, shown no more: nothing is left to groom. Its `at` still holds the next one back."""
    return (last := state["groom_prompt"]) and {**last, "shown_until": last["at"]}


def load(now):
    """The state that tags and starts go by: without the items of a part whose last good read is older than STALE, and
    None when that holds for all of them."""
    state = read()
    if not state or now - epoch(state["written_at"]) > STALE:
        return None
    old = {name for name, part in store.load(store.READS()).get("parts", {}).items()
           if now - (part.get("read") or 0) > STALE}
    return _only(state, lambda ticket: ticket["part"] not in old)


def known(state=None):
    """{key: its record, {} once it is over} of every item, for `names`: a name stays a name, however old the read.
    `state`: one that is not saved yet."""
    state = state or read() or BEFORE
    return {**{key: {} for key in state["done"]}, **state["tickets"]}


def tags(ticket, hold=False, you=False):
    """A row's tags: one state, in order of what stops it first. `hold` and `you` (the user does this work, so no worker
    starts it) are the user's own words in user.md, so they need no record. `blocked` is the sidebar's, which also reads
    the blockers that user.md names."""
    if hold:
        return ["on hold"]
    if you or not ticket or ticket["done"]:
        return []
    if ticket["needs_input"] or (ticket["groomed"] and not ticket["picked"]):
        return ["needs input"]
    return ["ready"] if ticket["picked"] else ["not groomed"]


def finished(ticket):
    """Whether nothing is left to do for an item that `known` has: a landed one still has to be closed."""
    return not ticket or ticket.get("state") in ("done", "dropped")


def closing(ticket):
    """What is left to do for an item that has landed. One whose tracker asks for more waits for the user's own test."""
    return "merged: it waits for your test" if ticket["needs_input"] else "merged: close it"


def still_needs(ticket, has_pr):
    """The keys of what is open and has to be done first. Its sub-items hold back the start of an item, but not a pull
    request that it has."""
    return [need["key"] for need in ticket["needs"]
            if need["key"] in ticket["blocked_by"] and not (has_pr and need.get("sub"))]


def record(item, part, prev, setup):
    """An item as items.json has it, but for `blocked_by`, which takes all items. `prev`: the state before this read;
    `setup`: the user's settings."""
    def off(step):
        return bool(item.get("repo")) and words.off(step, item["repo"], setup)
    marks, state = item.get("marks") or (), item["state"]
    no_grooming, picked = off("groom"), item["key"] in prev["picked"]
    answered = prev["picked"].get(item["key"]) == item["word"]
    # `picked` and `asks` come after grooming.
    is_groomed = no_grooming or bool(marks) or picked or item["key"] in prev["groomed"]
    given = ("title", "url", "repo", "repo_path", "due", "group", "mine", "closes")
    return {**{name: item.get(name) for name in given},
            "part": part, "priority": item.get("priority") or 0, "prs": item.get("prs") or [],
            "groomed": is_groomed, "picked": "picked" in marks or picked or no_grooming or (is_groomed and off("pick")),
            "needs_input": "asks" in marks and not answered, "needs": item.get("needs") or [],
            "state": state, "status": item["word"], "done": state in OVER, "landed": state == "landed",
            "trusted": item["by"]["trusted"]}


def rank(t):
    """The user's rule for what comes next: due date first, then priority. What a stranger or a bot wrote comes last."""
    return not t["trusted"], t["due"] or "9999", t["priority"] or 5


def up_now(tickets, setup):
    """The items to go on with, the user's own or nobody's, in a repo whose group is on: those of the cycle that is now,
    or every open one of a part that has none."""
    def is_now(t):
        return bool(t["group"]) and t["group"].get("when") == "now"
    grouped = {t["part"] for t in tickets.values() if is_now(t)}
    return {key: t for key, t in tickets.items()
            if t["mine"] is not False and not t["done"] and setup.lists(t["repo"])
            and (is_now(t) or t["part"] not in grouped)}


def suggest(up, taken, need):
    """(pool, suggested, unclear): those of the items `up` that wait for no other one and are not `taken`, by `rank`,
    and the first `need` of them; all unclear when nothing ranks them or a tie straddles the cut."""
    tickets = {key: t for key, t in up.items() if not t["blocked_by"] and key not in taken}
    pool = sorted(tickets, key=lambda key: (rank(tickets[key]), key))
    if need <= 0:
        return pool, [], []
    picks = pool[:need]
    tie = len(pool) > need and rank(tickets[pool[need - 1]]) == rank(tickets[pool[need]])
    if tie or any(rank(tickets[key])[1:] == ("9999", 5) for key in picks):
        return pool, [], pool[:need + 2]
    return pool, picks, []


def asks(state, now):
    """{id: line}: what to put to the user, each while it holds (watch.py prints each id once). A candidate's id holds,
    with no line, while "next up" has no room for it: workers taking and returning items change the room all day, and
    must not ask the user again."""
    def titled(keys):
        return ", ".join(f"{key} {state['tickets'][key]['title']}" for key in keys)
    out, prompt = {}, state["groom_prompt"]
    if prompt and epoch(prompt["shown_until"]) > now:
        out[f"groom {prompt['at']}"] = ("Groom prompt: ask the user to groom their backlog "
                                        f"(up now and not groomed: {prompt['not_groomed']}).")
    unclear = ("Unclear what is next (no due date or priority ranks them, or a tie): "
               f"ask the user to pick from {titled(state['unclear'])}")
    for key in state["pool"]:
        out[f"suggest {key}"] = (f"Suggest (an offer: add to Focus order only on the user's yes): {titled([key])}"
                                 if key in state["suggested"] else "")
        out[f"unclear {key}"] = unclear if key in state["unclear"] else ""
    return out


def write(answers, now):
    """Saves what a round of reads gave, and returns the new state. `answers`: the finished answer of each part that
    lists items. What an answer that is not whole leaves out stays, and so do an entry that could not be used and the
    items of a part that is on and gave no answer. An item that another part lists already is left out, and named in
    `left_out` of the answer."""
    import sidebar   # here, not at the top: sidebar imports this module on every pane refresh

    prev, setup = read() or BEFORE, settings.load()
    kept = {key: t for key, t in prev["tickets"].items()
            if not (its := answers.get(t["part"])) or not its["whole"] or key in its["left_out"]}
    listed = {}
    for part, answer in answers.items():
        for item in answer["items"]:
            other = kept[item["key"]]["part"] if item["key"] in kept else listed.get(item["key"], (part,))[0]
            if other != part:
                answer["left_out"][item["key"]] = f"the part {other} lists it too"
                continue
            was = prev["tickets"].get(item["key"], {})
            if (was.get("state") in ("landed", "done") and item["state"] not in OVER
                    and ("merged" in was or was["status"] == item["word"])):
                item = {**item, "state": "landed",   # see `merged`
                        "marks": [mark for mark in item.get("marks") or () if mark != "asks"]}
            listed[item["key"]] = part, item

    over = {key for key, (_, item) in listed.items() if item["state"] in OVER}
    going = {one["key"] for _, item in listed.values() for one in (item, *(item.get("needs") or ()))
             if one["state"] in ("open", "started")}
    done = {*prev["done"], *over} - (going - over)
    tickets = {key: t for key, t in kept.items() if key not in listed}
    tickets |= {key: record(item, part, prev, setup) for key, (part, item) in listed.items()
                if not finished(item)}
    for key, t in tickets.items():
        was = prev["tickets"].get(key, {})
        if was.get("rests") and ("merged" in was or was["status"] == t["status"]):
            t["rests"] = True
        if was.get("merged", 0) > now:   # this read began before the merge
            t["merged"] = was["merged"]
        t["blocked_by"] = [need["key"] for need in t["needs"] if need["state"] not in OVER and need["key"] not in done]
    state = {"written_at": iso(now), "tickets": tickets, "pool": [], "suggested": [], "unclear": [],
             "lull_since": prev["lull_since"], "groom_prompt": prev["groom_prompt"],
             "groomed": prev["groomed"], "picked": prev["picked"], "done": sorted(done)}

    # The sidebar, drawn from this state before any suggestion, says what "next up" shows and whether anything is
    # moving; suggestions fill "next up", the user's own items first, up to NEXT_UP rows.
    view = sidebar.current(now, state)
    order = sidebar.focus_order(store.user(), known(state))
    paused = pauses.active(store.load(store.PAUSES()), now) | {key for one in asked.live() for key in one["items"]}
    up = up_now(tickets, setup)
    # A worker is on it, asks the user something or is gone; or it has an open PR.
    at_work = [row["key"].split() for part in ("agents", "asks", "stalled") for row in view[part]]
    at_work += [pr["tickets"] for pr in store.load(store.WATCH()).values()]
    taken = {*paused, *(key for keys in (*at_work, *(one["refs"] for one in order)) for key in keys)}
    pool, suggested, unclear = suggest(up, taken, NEXT_UP - len(view["next"]))
    state.update(pool=pool, suggested=suggested, unclear=unclear)
    lull = not (view["ready"] or view["focus"] or view["agents"])
    state["lull_since"] = (state["lull_since"] or iso(now)) if lull else None
    shown = {row["key"] for row in view["next"]}
    groomed = sum(1 for one in order if shown.intersection(one["refs"])
                  and any(tickets.get(ref, {}).get("groomed") for ref in one["refs"]))
    lulled = lull and now - epoch(state["lull_since"]) >= LULL
    last = state["groom_prompt"]
    bare = sum(1 for key, t in up.items() if not t["groomed"] and key not in paused)
    if not bare:
        state["groom_prompt"] = _gone(state)
    elif (groomed < GROOMED_MIN or lulled) and not (last and now - epoch(last["at"]) < PROMPT_EVERY):
        state["groom_prompt"] = {"at": iso(now), "not_groomed": bare, "shown_until": iso(now + PROMPT_SHOWN)}
    elif last:
        state["groom_prompt"] = {**last, "not_groomed": bare}
    store.save(store.ITEMS(), state)
    return state


def _end(state, key, how):
    """Saves that an item is over, `how` as in OVER. Returns those it no longer holds up."""
    freed = [other for other, t in state["tickets"].items() if key in t["blocked_by"]]
    for t in state["tickets"].values():
        t["blocked_by"] = [other for other in t["blocked_by"] if other != key]
    state["done"] = sorted({*state["done"], key})
    if key in state["tickets"]:
        ticket = state["tickets"][key]
        if how == "done" and ticket.get("state") != "landed":   # one that landed keeps its word: see `merged`
            ticket["status"] = "Done"
        ticket.update(done=True, landed=how == "landed", state=how, needs_input=False)
    store.save(store.ITEMS(), state)
    return freed


def done(key):
    """An item is done in its tracker: says so here at once, not only with the next read. `written_at` stays, because
    that is when the trackers were read."""
    state = read()
    if not state:
        return "no items have been read yet: nothing to update"
    return f"{key} done; no longer blocks: {', '.join(_end(state, key, 'done')) or 'none'}"


def merged(its, finished):
    """A PR of the items `its` has merged. From now on none of them starts by itself, and those that it `finished`
    (`names.finishes`) count as landed, whatever their tracker says, until its word is another one than in the first
    read after this: the merge itself often moves them."""
    for key in its:
        if (state := read()) and key in state["tickets"]:
            state["tickets"][key].update(rests=True, merged=time.time())
            if key in finished:
                _end(state, key, "landed")
            else:
                store.save(store.ITEMS(), state)


def mark(how, key):
    """Notes that an item is `groomed` or `picked`, which its tracker may have no mark for."""
    state = read()
    if not state:
        raise ship.Fail("no items have been read yet, so none can be marked: `software-factory check` may say why")
    ticket = state["tickets"].get(key, {"status": ""})
    ticket["groomed"] = True
    if how == "groomed":
        state["groomed"] = sorted({*state["groomed"], key})
    else:
        ticket.update(picked=True, needs_input=False)
        state["picked"] = {**state["picked"], key: ticket["status"]}
    store.save(store.ITEMS(), state)
    # an ask without an item has a name of its own, which no tracker would give
    unlisted = key not in state["tickets"] and words.trackers_of(key, None, settings.load())
    return f"{key} {how}" + (", but no open item on your lists is called so: is the key right?" if unlisted else "")


def dismiss():
    """Hides the question to groom when the user grooms or puts it off. Its `at` still holds the next one back."""
    state = read()
    if not state or not state["groom_prompt"]:
        return "no groom prompt"
    state["groom_prompt"]["shown_until"] = iso(time.time())
    store.save(store.ITEMS(), state)
    return "groom prompt dismissed"


def main(argv):
    p = argparse.ArgumentParser(prog="software-factory items",
                                description="Notes what happened to an item, before the next read of its tracker.")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name, about in (("groomed", "its brief is written"), ("done", "it is done in its tracker"),
                        ("picked", "the user picked its approach or answered it; for a tracker without that mark")):
        sub.add_parser(name, help=about).add_argument("key", help="as its tracker writes it, such as EX-12")
    sub.add_parser("dismiss", help="hide the question to groom the backlog")
    a = p.parse_args(argv)
    if a.cmd == "dismiss":
        print(dismiss())
    else:
        every = known()
        key = next(iter(names.meant(a.key, every)), None)
        key = key or {one.lower(): one for one in every}.get(a.key.lower(), a.key)   # ex-12 is EX-12
        if a.cmd == "done" and key not in every and not words.trackers_of(key, None, settings.load()):
            raise ship.Fail(f"{key} is no item of a tracker: when an ask is over, delete its file, its lines in user.md "
                            f"and each `[after {key}]` there")
        print(done(key) if a.cmd == "done" else mark(a.cmd, key))
