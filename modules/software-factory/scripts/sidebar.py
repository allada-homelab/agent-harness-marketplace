"""What `software-factory sidebar` prints: the user's work as one JSON, for the pane beside the chat
(hooks/sidebar.tsx), the watcher, and the list of asks that ends a reply (needs.py). Each item and each pull request
(PR) is one row, in the part for whoever acts next:

- `paused`: that everything is, since when and how it ends (pauses.py), else "". Then nothing is `stalled` and nothing
  is in `start`.
- `ready`: a PR that only the user's last step keeps from landing: approved and green, or green but for a check that
  only a person can clear.
- `focus`: what only the user can do. First what holds up a finished PR (`is_finished`): their part of it, or a question
  about it. Then the other asks: a "Waiting on you" line, a worker's question (a claim whose purpose is `factory:
  question · <q>`), a pause that ended, an item in their order tagged `needs input` ("give your input"). Last the offer
  to groom the backlog. Each of these in their Focus order, then the rest by age. Past the first FOCUS, an ask in their
  order shows on its line in `next` ("your turn: …"); one off their order, or whose item another row shows, stays here,
  so no ask is hidden. Before all that come a watcher that stopped and the lines of user.md and the settings that can't
  be read. With no ask and nothing in `next` that can start, one row names the ends of the chains of blockers that are
  the user's: `nothing can start · EX-32: needs input · EX-29: not groomed`.
- `asks`: those of `focus` and those that moved to `next`, whole and in the same order, for needs.py and items.py.
- `yours`: the work they do themselves: each `[you]` item of the Focus order that no other part shows, with its next
  step from the soonest line of `## Timers` that names it. It is never tagged `ready` or `not groomed`: no worker
  starts it.
- `agents`: somebody is on it: a claim at an agent's stage or `factory: checking`, or a session in a clone of the PR's
  repo that has its branch open. Such a session may be idle, so a PR that waits for the user stays with them. A task's
  claim, on no item or PR, is a row of its own. A PR whose next step an agent owes, with nobody on it yet, is here too,
  `queued · <age>`, until STALL_AFTER. So is each other session that says what it does and has no claim: on the first
  item or PR that it names, else on the PR of its branch, else as a row of its own.
- `stalled`: an agent owes the PR's next step, or held the item at an agent's stage, and nobody has been on it for
  STALL_AFTER; each with a prompt, and with `set` when it is of one. Not on their `[hold]`: that stays in `next`.
- `start`: {"build": rows, "groom": rows}, the workers to start now. Each free place (`Target <kind> agents: <n>` less
  the items claimed at that stage) takes the next row that `may_start`: first those of a set (asked.py), which the user
  started with a yes, so also in quiet mode (quiet.py) and, without a target, up to MOST; then those of the Focus
  order, in the day only and not while there is `enough`. Workers that run finish. Never an item that a line of
  "Waiting on you" or "Waiting on others" is about, or whose PR is paused: its row in `next` says so. Never one of a part
  whose newest read failed: it may be done or somebody else's by now. Nothing at all when the watcher last looked over
  STALE_WATCHER ago, or when that look missed a PR: its item would look free.
- `sets`: one row for each set that goes on: how many of its items are done, at work, waiting or the user's. `items` has
  them one by one, {key, title, url, how, what, by}. Of these, `next` shows only what stands in the Focus order too.
- `next`: the rest of the Focus order, in order: what nobody holds and what waits for the user's go (`[hold]`), but no
  line whose items are all done, unless one still has an open PR; its dates are not in `coming` either. Due
  within DUE_SOON days sets `warn`. Then the items that items.py suggests, tagged `suggested`, until the user confirms
  them.
- `waiting`: on others: a PR's review or its checks, and the lines of "Waiting on others".
- `folds`: only what the user chose to hide, [{id, label, rows}]: low priority (with any step an agent owes) and
  paused. Every other open PR is one row in a part above; `current` checks that before it returns.
- `coming`: at most COMING rows, soonest first: the lines of `## Timers`, and the `[due]` and `[planned]` dates of the
  Focus order; a timer wins over a tag with its name and date. `age` is the time in words (`in 3h50m`, `Thu`,
  `Fri–Sun`). One that has passed is `now`, with `warn`, for PASSED_FOR, or until its last day ends.
- `pulse`: [{text, warn}], one dim line: when the watcher last looked, the items at a worker's stage against the
  targets, the worktrees in the user's clones, how many merged PRs do not run yet, why nothing starts by itself, and
  since when it is quiet.
- `reviews`: teammates' PRs that wait for the user's review, from review_queue.py's file: the oldest first, then those
  that could not be read (`warn`), then those they reviewed (`done`). One that they did not approve is back among the
  first once its author pushes. `lines` is how many lines it changes, for the pane's other order. `drafted`: the user's
  unsent review of it has comments; `approvable`: it has none. No key without that file. `reviewsNote`: a chat that
  such PRs come from was read long ago.
- `tagsNote`: some items were read too long ago to say what may start, so their rows have no tags.
- `links`: the address of each item and PR that a row names, under its name as written there.

A row is {key, title, what, why, age, url}, and where it has them `detail` (shown when it is opened), `who`, `meta`,
`prompt`, `warn`, `tags`, `blocked` and `choices`, the buttons of a question about points, [{label, prompt}].

`tags` is its state, from items.py: `not groomed`, `needs input`, `ready`, `on hold` (the user's `[hold]`), or
`blocked`, which goes with `blocked`: `blocked by <name> (<state>), …`. What blocks a row: its item's open needs, an
`[after X]` while X is open, and the other items and PRs that a "Waiting on others" line names. A PR whose part for the
user waits on a blocked item is no ask: it is the item's one row where the item goes, `then: <their part>` in its
detail; when the item shows elsewhere or its row is another PR's, the PR is a blocked row of its own in `next`.

It reads the factory's own files, switchboard's and the settings, and nothing on the network. A line of "Waiting on
you" or "Waiting on others" is about the names it starts with and the PR its last link leads to. One whose PR is open is
left to the PR's row: "Waiting on others" moves that to `waiting` in the line's words, unless the PR is the user's to
land or answer. A line about a PR that is open no more is dropped: of "Waiting on you" also when only its words name
that PR, of "Waiting on others" only when it starts with it."""
import argparse
import json
import re
import time
from datetime import date, datetime, timedelta
from glob import glob

import asked
import items
import live
import names
import parts
import pauses
import quiet
import review_queue
import settings
import store
import tools

AGENT_STAGES = {1, 3, 5, 6, 9}
STAGES = {1: "grooming", 2: "waiting on your pick", 3: "building", 4: "testing", 5: "finishing",
          6: "asking for review", 7: "in review", 8: "merging", 9: "closing out"}
DOING = {"checking": "checking worker result"}                # the words of a claim that has no stage number
WORKER_STAGES = {"build": 3, "groom": 1}                      # the claims that count toward the user's targets
START_TAGS = {"build": ["ready"], "groom": ["not groomed"]}   # the rows that each kind of worker starts on
MOST = 5                    # workers at once for what the user asked for, where they gave no target
LIMITS = {"seven_day": (90, "the week"), "five_hour": (85, "the five hours")}   # of the user's plan: the percent used
MANY = 12                   # finished PRs that wait for the user's yes
SHIP = ("merge", "before_merge", "person_checks")             # my_prs.Action's steps with only the user's own left
FAULT, FINISHED, OTHER, OFFER = range(4)                      # the asks in `focus`: these kinds in this order
GROOM = "groom the backlog"                                   # how the words of the one OFFER begin
FOCUS = 3                   # asks in `focus` before those in the user's order move to their line in `next`
DUE_SOON = 2                # days
STALE_WATCHER = 20 * 60     # the watcher asks GitHub every 5 minutes, every 15 in quiet mode
LATE_WATCHER = 40 * 60      # the pulse warns only past a quiet wait and a long turn
COMING = 5
PASSED_FOR = 24 * 3600
STALL_AFTER = 15 * 60       # an agent's step owed this long with nobody on it is stalled
LAPSED_WITHIN = 24 * 3600   # a claim that ran out longer ago is history, no stall
READY = "ready to start"    # what a row says when nothing stops it; dropped beside a blocker
UNPLACED = "no rule of the sidebar placed it: report this"
WHEN = re.compile(r"(\d{4}-\d\d-\d\d)(?:T(\d\d:\d\d)Z|\.\.((?:(?:\d{4}-)?\d\d-)?\d\d))?")
TAG = re.compile(r"\s*\[([^\[\]]*)\](?!\()")                  # but not the words of a Markdown link
TARGET = re.compile(r"(?:- )?Target (build|groom) agents:\s*(\d+)\b.*")
SINCE = re.compile(r"\s*\(since ([\d-]+)\)")
POINTS = re.compile(r"\s*\[points ([\d,\s]+)\]")


def age(seconds):
    m = max(0, int(seconds // 60))
    return "" if m == 0 else f"{m}m" if m < 60 else f"{m // 60}h" if m < 48 * 60 else f"{m // 1440}d"


# Claims

def claims(now, known, repos):
    """{name of an item or PR, or a task's own: the claim on it}: what `tools.claims` says, its `kind` (`ticket`, `pr`
    or `task`), and the parts of its purpose, `factory: <stage or doing> · <title>`."""
    found = {}
    for resource, claim in tools.claims(now).items():
        kind, _, name = resource.partition(":")
        if kind != "task":
            name = names.shown(name, known, repos)
        stage = re.search(r"factory: (\d)", claim["purpose"])
        doing_now, _, title = claim["purpose"].removeprefix("factory:").partition(" · ")
        found[name] = {**claim, "kind": kind, "stage": int(stage[1]) if stage else None, "doing": doing_now.strip(),
                       "title": short(title)}
    return found


def agent_on(claim):
    """Whether somebody works on it now: a live claim at an agent's stage or without one (`factory: checking`). Look
    first whether it is a question."""
    return claim["alive"] and (claim["stage"] in AGENT_STAGES or claim["stage"] is None)


def asking(claim):
    """Whether it holds a worker's question for the user: `factory: question · <q>`."""
    return claim["alive"] and claim["doing"] == "question"


def doing(claim):
    return STAGES.get(claim["stage"]) or DOING.get(claim["doing"], claim["doing"] or "working")


def lapse(claim):
    """How a claim that is not alive ended."""
    how = "ended with its session" if claim["lapsed"] == 0 else f"lapsed {age(claim['lapsed']) or '<1m'} ago"
    return f"{claim['holder']}'s claim {how}"


def live_workers(held, stage, also=()):
    """How many items are at a worker's stage, those of `also` without a live claim too. A claim on a PR or a task takes
    no place under the user's targets."""
    return sum(1 for key, claim in held.items() if claim["kind"] == "ticket" and claim["stage"] == stage
               and (claim["alive"] or key in also))


# Rows

def row(**fields):
    return {"key": "", "title": "", "what": "", "why": "", "age": "", "url": "", **fields}


def joined(*said):
    """What is not empty, ` · ` between."""
    return " · ".join(s for s in said if s)


def short(title):
    """The title of a PR or claim without its `area:` or `fix(area):`."""
    return re.sub(r"^[\w./()-]+: ", "", title.strip())


def tagged(line, tags):
    return {**line, "tags": tags} if tags else line


def called(line):
    """What tells a row from the others: its key, else its words."""
    return line["key"] or line["title"] or line["what"]


def pr_order(key):
    repo, _, number = key.rpartition("#")
    return repo, int(number)


def pr_detail(pr, claim):
    """Draft or ready, approved or else GitHub's review decision, its items, and who claims it."""
    decision = "approved" if pr["approved"] else "" if pr["decision"] == "APPROVED" else pr["decision"] or ""
    return joined("draft" if pr["draft"] else "ready", decision.lower().replace("_", " "), " ".join(pr["tickets"]),
                  f"{claim['holder']}: {claim['purpose']}" if claim else "")


def is_finished(pr):
    """Whether nobody builds on a PR any more: it is no draft, or one that waits for the user."""
    return pr["who"] == "you" or not pr["draft"]


def part_of_user(pr):
    """The user's part of a PR's next action, "" when it is not their turn."""
    if pr["who"] != "you":
        return ""
    own = pr["action"].replace("a finished draft", "read it and approve") if pr["step"] == "draft" else pr["action"]
    return joined(own, first_read(pr))


def first_read(pr):
    """What the user has to read before their yes, "" without any."""
    return f"first read {pr['approval']}" if pr["approval"] else ""


def shippable(pr):
    """What stands in `ready`, "" for a PR that needs more than the user's last step."""
    if pr["who"] != "you" or pr["step"] not in SHIP:
        return ""
    return joined(pr["action"] + (", then it is green" if pr["step"] == "person_checks" else ""), first_read(pr))


def points(key, what, scale):
    """The question for an item's points, `<title> · set points? (recommended 3: <why>)` with its `[points 1,2,3,5]`:
    its title and words apart, a button for each value and one to skip. A button puts the answer into the prompt."""
    title, _, ask = what.rpartition(" · ")
    best = re.search(r"recommended (\d+)", ask)
    buttons = [{"label": f"{n} (rec)" if best and n == best[1] else n,
                "prompt": f"set {key} to {n} point{'' if n == '1' else 's'}"} for n in re.findall(r"\d+", scale)]
    return {"title": title, "what": ask,
            "choices": [*buttons, {"label": "skip", "prompt": f"skip points for {key}"}]}


# user.md. `known`: what a word in it can name, {key: …} of items and open PRs; `repos`: see names.py's `among`.

def section(text, heading):
    """The list under `## <heading>`, without the `- ` of its lines."""
    heading = "Waiting on (?:you|him)" if heading == "Waiting on you" else heading
    found = re.findall(rf"^## {heading}[ \t]*\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    return [line[2:].strip() for line in "\n".join(found).splitlines() if line.startswith("- ")]


def lead(text, known, repos=()):
    """(the items and PRs that a line starts with, the text after them). A word among them that is written like an item
    but that no tracker lists, such as `EX-4`, stays in the text."""
    refs, at, unknown, short = [], 0, [], names.short(known)
    for start, end, name in names.mentions(text, {**known, **short}, repos):
        if start and name in short and not re.search(r"\d", name):   # a plain word there belongs to the text
            break
        between = [word for word in text[at:start].split() if word != "+"]
        if not all(re.fullmatch(r"\S+-\d+", word) for word in between):
            break
        refs.append(short.get(name, name))
        unknown += between
        at = end
    return refs, re.sub(r"^:?\s*", "", " ".join(unknown) + text[at:]) if refs else text


def focus_order(text, known, repos=()):
    """The lines of "Focus order", in the user's order: `- <items or PRs> <a few words>`, then any of TAGS; `- low: …`
    is low priority. A date that the words already have ("test day Thu 12-17") is cut from the title: the row shows it
    once. A line with a mistake is held (`wrong` says why), so that nothing starts on what it was meant to say."""
    found = []
    for line in section(text, "Focus order"):
        words = line.removeprefix("low:").strip()
        tags, wrong = {}, []
        for tag in TAG.findall(words):
            name, _, value = tag.strip().partition(" ")
            if name not in TAGS:
                wrong.append(f"there is no [{tag}], only {', '.join(example for _, example in TAGS.values())}")
            elif name in tags or not TAGS[name][0](value):
                wrong.append(f"[{tag}] has to look like {TAGS[name][1]}, and only once")
            else:
                tags[name] = value.strip()
        refs, title = lead(TAG.sub("", words), known, repos)
        if due := tags.get("due", ""):
            title = re.sub(rf"\s*(?:\b(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)\s+)?\b{due[5:]}\b", "", title)
        after = tags.get("after", "")
        found.append({"refs": refs, "title": title.strip(), "due": due, "planned": tags.get("planned", ""),
                      "after": next(iter(names.meant(after, known, repos)), after),
                      "hold": "hold" in tags or bool(wrong), "you": "you" in tags, "low": line.startswith("low:"),
                      "wrong": f'"{line}": {"; ".join(wrong)}' if wrong else ""})
    return found


def with_sets(order, set_of, known):
    """The Focus order, and below it a line for each item of a set (`set_of`: {item: its set}) that has none there. What
    the user put last is not last any more once they started it with a set."""
    there = {ref for one in order for ref in one["refs"]}
    return [*({**one, "low": one["low"] and set_of.keys().isdisjoint(one["refs"])} for one in order),
            *({"refs": [key], "title": known[key]["title"], "due": "", "planned": "", "after": "", "hold": False,
               "you": False, "low": False, "wrong": ""} for key in set_of
              if not items.finished(known.get(key)) and key not in there)]


def span(when):
    """(start, end) of a minute in UTC (start == end), a day, or days whose end may leave out its year or month
    (`2026-12-18..20`); None for anything else. A day starts at midnight here and ends at the next."""
    if not (m := WHEN.fullmatch(when.strip())):
        return None

    def midnight(day):
        return datetime(day.year, day.month, day.day).timestamp()
    try:
        if m[2]:
            t = items.epoch(f"{m[1]}T{m[2]}+00:00")
            return t, t
        first = date.fromisoformat(m[1])
        last = date.fromisoformat(m[1][:10 - len(m[3])] + m[3]) if m[3] else first
    except ValueError:   # 2026-02-30
        return None
    return (midnight(first), midnight(last + timedelta(days=1))) if first <= last else None


def is_day(when):
    return len(when) == 10 and span(when) is not None


# What a line of the Focus order may carry: whether a value is right, and how it is written.
TAGS = {"due": (is_day, "[due 2026-12-30]"), "planned": (span, "[planned 2026-12-30..2027-01-02]"),
        "after": (lambda name: len(name.split()) == 1, "[after EX-9]"),
        "hold": (lambda nothing: not nothing, "[hold]"), "you": (lambda nothing: not nothing, "[you]")}


def mistakes(text, order):
    """What is wrong with the lines of user.md that can't be read. Each would otherwise be lost without a word."""
    wrong = [one["wrong"] for one in order if one["wrong"]]
    wrong += [f'"{line}": a timer starts with 2026-12-30T09:00Z, 2026-12-30 or 2026-12-30..2027-01-02'
              for line in section(text, "Timers") if not span(line.partition(" ")[0])]
    wrong += [f'"{line}": a target looks like `Target build agents: 2`, or `groom` for `build`'
              for line in re.findall(r"^(?:- )?Target \w+ agents\b.*", text, re.M) if not TARGET.fullmatch(line)]
    return wrong + [f'"{line}": the day has to look like (since 2026-12-30)'
                    for heading in ("Waiting on you", "Waiting on others") for line in section(text, heading)
                    if (since := SINCE.search(line)) and not is_day(since[1])]


def agent_target(text, kind):
    """How many workers of this kind the user wants at once; 0 without a line."""
    return next((int(n) for of, n in re.findall(rf"^{TARGET.pattern}", text, re.M) if of == kind), 0)


def listed(text, heading, now, known, repos=()):
    """(refs, row, age in seconds, named) for each line of a section of asks or waits, `- <names>: <words> | <link>
    (since YYYY-MM-DD)`. `refs`: the names it starts with and the PR its last link leads to. `named`: what its words
    name. A link to an item or PR in the words is read as its name, any other is left out."""
    found = []
    for line in section(text, heading):
        since, scale = SINCE.search(line), POINTS.search(line)
        day = since[1] if since and is_day(since[1]) else ""
        body = SINCE.sub("", POINTS.sub("", line))
        urls = re.findall(r"https?://\S+", body)
        url = urls[-1] if urls else ""
        if url:
            before, _, after = body.rpartition(url)
            body = before.rstrip(" |") + after
        for start, end, name in reversed([*names.mentions(body, known, repos)]):
            if body.startswith("http", start):
                body = body[:start] + name + body[end:]
        refs, what = lead(re.sub(r"\s*https?://\S+", "", body).strip(), known, repos)
        linked = names.find(url, known, repos) if names.PULL.match(url) else []
        owed = now - items.epoch(f"{day}T00:00+00:00") if day else 0
        one = row(key=" ".join(refs), what=what, age=day[5:], url=url)
        if scale and refs:
            one.update(points(one["key"], what, scale[1]))
        found.append(([*refs, *(ref for ref in linked if ref not in refs)], one, owed,
                      names.find(what, known, repos)))
    return found


# Dates

def due_words(due, now):
    """("due Thu 12-17", whether that is at most DUE_SOON days from today) for a YYYY-MM-DD."""
    if not due:
        return "", False
    day = date.fromisoformat(due)
    return f"due {day:%a %m-%d}", (day - datetime.fromtimestamp(now).date()).days <= DUE_SOON


def when_words(start, end, now):
    """A time to come: `in 3h50m` within a day, else its weekday within 6 days (`Thu`, `Thu 14:00`, `Fri–Sun`), else its
    date."""
    is_minute = start == end
    if is_minute and start - now < 86400:
        h, m = divmod(int((start - now) // 60), 60)
        return "in " + (f"{h}h{m}m" if h and m else f"{h}h" if h else f"{m}m" if m else "<1m")

    def day(t):
        d = datetime.fromtimestamp(t)
        return f"{d:%a}" if (d.date() - datetime.fromtimestamp(now).date()).days <= 6 else f"{d:%m-%d}"
    if is_minute:
        return f"{day(start)} {datetime.fromtimestamp(start):%H:%M}"
    last = end - 86400
    same = datetime.fromtimestamp(last).date() == datetime.fromtimestamp(start).date()
    return day(start) if same else f"{day(start)}–{day(last)}"


def showing(start, end, now):
    """Whether a time has come and still shows."""
    return start <= now < max(start + PASSED_FOR, end)


def coming_up(text, order, now, known, repos):
    """The rows of `coming`, all of them. A timer's row has no `what`."""
    found = {}
    for line in section(text, "Timers"):
        when, _, rest = line.partition(" ")
        refs, words = lead(rest, known, repos)
        if s := span(when):
            key = " ".join(refs)
            found.setdefault((key or words, s), row(key=key, title=words.strip()))
    for one in order:
        for tag in ("due", "planned"):
            if one[tag] and one["refs"]:
                key = " ".join(one["refs"])
                found.setdefault((key, span(one[tag])), row(key=key, title=one["title"], what=tag))
    rows = []
    for (_, (start, end)), line in sorted(found.items(), key=lambda kv: kv[0][1][0]):
        if showing(start, end, now):
            rows.append({**line, "age": "now", "warn": True})
        elif now < start:
            rows.append({**line, "age": when_words(start, end, now)})
    return rows


# The parts of the board that need no other row

def tail(one, rec, read):
    """What a line of the Focus order says when nobody is on it and nothing else is to say: what comes next, its
    tracker's own word, or why no worker takes it by itself. `rec`: the record of its item, None without one or when it
    was read long ago; `read`: whether any items were read lately."""
    if not rec:
        return "on none of your lists" if read and not one["refs"] else ""
    if rec["landed"]:
        return items.closing(rec)
    if rec["state"] != "open":
        return rec["status"].lower()
    return only_on_a_go(rec) or ("needs grooming" if items.tags(rec) == ["not groomed"] else READY)


def only_on_a_go(rec):
    """Why an open item does not start by itself, or ""."""
    if rec["mine"] is False:
        return "say go: it is assigned to someone else"
    if not rec["trusted"]:
        return "say go: someone outside your team wrote it"
    return "say go: one of its pull requests has merged" if rec.get("rests") else ""


def enough(now, prs):
    """Why no worker starts that the user did not ask for, or "": a limit of their plan (reads.py) is almost used up, or
    MANY of these PRs wait for them."""
    used = store.load(store.USAGE())
    for kind, (most, name) in LIMITS.items():
        if kind in used and used[kind]["percent"] >= most and used[kind]["resets"] > now:
            return f"{used[kind]['percent']:.0f}% of {name} is used"
    waiting = sum(pr["who"] == "you" and pr["step"] in ("draft", "merge") for pr in prs)
    return f"{waiting} finished PRs wait for your yes" if waiting >= MANY else ""


def pulse(looked, text, held, clones, hushed, full):
    """One dim line about the factory itself. `looked`: seconds since the watcher last looked, None when it never did;
    `hushed`: since when it is quiet, or None; `full`: what `enough` says."""
    late = looked is not None and looked > LATE_WATCHER
    yield {"text": "watcher ?" if looked is None else f"watcher {'' if late else '✓ '}{age(looked) or '<1m'} ago",
           **({"warn": True} if late else {})}
    for kind, stage in WORKER_STAGES.items():
        yield {"text": f"{'workers ' if kind == 'build' else ''}{live_workers(held, stage)} {kind}/"
                       f"{agent_target(text, kind)}"}
    if clones:
        yield {"text": f"worktrees {sum(len(glob(f'{clone}/.claude/worktrees/*/')) for clone in clones)}"}
    if count := len(live.waiting()):
        yield {"text": f"{count} merged, not live"}
    if full and any(agent_target(text, kind) for kind in WORKER_STAGES):
        yield {"text": f"no starts by themselves: {full}"}
    if hushed:
        yield {"text": f"quiet since {datetime.fromtimestamp(hushed):%H:%M}"}


def reviews(prs, now, repos):
    """The rows of what review_queue.py has `listed`."""
    order = {"open": 0, "again": 0, "unchecked": 1, "reviewed": 2}
    repos = {*repos, *(names.PULL.match(url)[1] for url in prs)}
    found = []
    for url, one in prs.items():
        state = "again" if one.get("again") else one["status"]
        said = {"open": "draft" if one["draft"] else "", "again": "pushed since your review", "reviewed": "✓ reviewed",
                "unchecked": "unchecked: GitHub did not show it"}[state]
        line = row(key=names.ref(url, repos), title=" ".join(s for s in (one["size"], short(one["title"])) if s),
                   what=said if state == "unchecked" else joined(one["author"], said), age=age(now - one["at"]),
                   url=url, lines=sum(int(n) for n in re.findall(r"\d+", one["size"])[:2]))
        if state in ("open", "again") and one.get("pending"):
            line["drafted" if one["pending"]["comments"] else "approvable"] = True
        elif state in ("reviewed", "unchecked"):
            line["done" if state == "reviewed" else "warn"] = True
        found.append((order[state], one["at"], line))
    return [line for _, _, line in sorted(found, key=lambda one: one[:2])]


# The board

def current(now, state=None, also=(), missed=None):
    """What `software-factory sidebar` prints. `state`: one of items.py that is not saved yet. `also`: sets that the
    user has not started yet, to see what would happen. `missed`: whether the last look did not find a PR, though nobody
    says that it ended; None: as the watcher's files say."""
    text, every, mine = store.user(), items.known(state), settings.load()
    state = state or items.load(now)
    tickets, finished = (state["tickets"], state["done"]) if state else ({}, [])
    watched, prs = store.WATCH().exists(), store.load(store.WATCH())
    known, repos = {**every, **prs}, {names.PULL.match(pr["url"])[1] for pr in prs.values()}
    held, on_branch, sessions = claims(now, known, repos), tools.branches(now), tools.doing_sessions(now)
    # A claim on an ask without an item is about its PR, as one on an item is.
    prs = {key: {**pr, "tickets": [*dict.fromkeys([*pr["tickets"], *held.keys() & names.asks(pr["branch"])])]}
           for key, pr in prs.items()}
    queue = review_queue.listed(mine) if store.REVIEWS().exists() else None
    # The repos that a PR without an owner in its name can be in.
    links = names.PULL.findall("\n".join([text, *(said for _, said, _ in sessions), *(queue or ())]))
    where = {*repos, *(repo for repo, _ in links), *(repo for repo in mine.patterns() if "*" not in repo)}
    reads = store.load(store.READS()).get("parts", {})
    paused_all = pauses.load(known, repos, [pr["url"] for pr in prs.values()])
    active = pauses.active(paused_all, now)
    covered = {*prs, *(key for pr in prs.values() for key in pr["tickets"]), *active}

    def is_over(one):
        """Whether nothing is left to do for a line of the Focus order."""
        its = [ref for ref in one["refs"] if ref in every]
        return bool(its) and all(items.finished(every[ref]) for ref in its) and covered.isdisjoint(one["refs"])
    sets = [*asked.live(), *also]
    set_of = {key: one["name"] for one in sets for key in one["items"]}
    own = [one for one in focus_order(text, known, repos) if not is_over(one)]
    order = with_sets(own, set_of, known)   # from len(own) on they have no line of their own in `next`
    ready, asks, stalled, agents, waiting = [], [], [], [], []   # asks: (rank, order index or None, row)
    holds_up = {name for key, pr in prs.items() if is_finished(pr) for name in (key, *pr["tickets"])}
    folds = {"low": [], "paused": []}
    words_of = {}                        # order index: [what its line in `next` says]
    placed = set()                       # order indices shown in a part other than `next`
    blocked_by = {}                      # row key: names that user.md says block it
    deferred, parked = {}, []            # PRs whose next step has to wait: order index: their rows; rows of their own

    def branch_of(pr):
        """Where a PR's branch is, as tools.py writes it."""
        return names.PULL.match(pr["url"])[1].lower(), pr["branch"]

    def is_pull(name):
        return name not in every and re.fullmatch(names.PULL_NAME, name)

    def address(name):
        """The link of an item or PR, "" when nobody can say which repo it is in."""
        if url := known.get(name, {}).get("url"):
            return url
        repo, _, number = name.partition("#")
        full = [repo] if "/" in repo else [one for one in where if one.lower().endswith(f"/{repo.lower()}")]
        return f"https://github.com/{full[0]}/pull/{number}" if number and len(full) == 1 else ""

    def place(refs):
        return next((i for i, one in enumerate(order) if set(one["refs"]) & set(refs)), None)

    def record(one):
        """The record of the first item of an order line that has one."""
        return next((tickets[ref] for ref in one["refs"] if ref in tickets), None)

    def title(i):
        return order[i]["title"] if i is not None else ""

    def on_hold(i):
        return i is not None and order[i]["hold"]

    def tags(rec, i, hold=True):
        """The tags of a record, with the `[hold]` (unless `hold` is False) and `[you]` of order line `i`."""
        one = order[i] if i is not None else {}
        return items.tags(rec, hold and one.get("hold", False), one.get("you", False))

    def ask(line, i, owed, kind=OTHER):
        asks.append(((kind, len(order) if i is None else i, -owed), i, line))

    def answer(line, claim, i, kind=OTHER):
        waited = now - claim["since"]
        ask({**line, "what": f"answer: {claim['title']}", "age": age(waited)}, i, waited, kind)

    def show(rows, i, line):
        rows.append(line)
        placed.add(i)

    def put_off(i, line, step):
        """For a PR whose next step has to wait: it is no row of the part where that step would be."""
        waits = parked if i is None else deferred.setdefault(i, [])
        waits.append({**line, "what": "", "detail": joined(line["detail"], f"then: {step}")})

    def agent(claim, session, line, keys):
        """A row of `agents`: the claim's holder and what it does, or the session on the PR's branch."""
        if at_limit := [limited[key] for key in (line["key"], *keys) if key in limited]:
            return {**line, "what": f"stopped {at_limit[0]}", "age": "", "who": session, "detail": " ".join(keys)}
        if claim:
            its = re.sub(rf"\s*\({re.escape(line['key'])}\)", "", claim["title"])
            return {**line, "title": its or line["title"], "what": doing(claim), "age": age(now - claim["since"]),
                    "who": claim["holder"], "detail": " ".join(keys)}
        return {**line, "what": "session on its branch", "age": "", "who": session, "detail": " ".join(keys)}

    limited = {key: f"by a usage limit, over {when_words(until, until, now)}"
               for key, until in store.load(store.STOPPED()).items() if until > now}
    looked = now - store.WATCH().stat().st_mtime if watched else None
    if not watched:
        ask(row(key="PR watcher", what="has not run: no PR rows"), None, 0, FAULT)
    elif looked > STALE_WATCHER:
        ask(row(key="PR watcher", what="stopped: PR rows may be out of date", age=age(looked)), None, looked,
            FAULT)
    if wrong := mistakes(text, order):
        ask(row(key="user.md", what="; ".join(wrong)), None, 0, FAULT)
    if unread := parts.mistakes(mine):
        some = "" if any(m.repos is None for m in unread) else " in some repos"
        ask(row(key="settings", what=f"nothing starts by itself{some} until this is mended: "
                                     f"{'; '.join(m.text for m in unread)}"), None, 0, FAULT)
    for (why_paused, until), its in pauses.ended(paused_all, now).items():
        ask(row(key=its[0] if len(its) == 1 else f"{its[0]} +{len(its) - 1}", title=why_paused,
                what=f"paused ended {pauses.ends(until)}: resume, extend or clear", age=age(now - until),
                detail=" ".join(its)), None, now - until)
    for name in sorted(active, key=lambda name: (paused_all[name]["until"], name)):
        pause = paused_all[name]
        folds["paused"].append(row(key=name, title=pause["note"], what=f"paused until {pauses.ends(pause['until'])}"))

    def still_open(refs):
        """Whether each PR among these names is an open one of the user's, as far as the watcher knows. A line about one
        that is not is dropped."""
        return not watched or all(ref in covered for ref in refs if is_pull(ref))

    def about(its, line, named):
        """What a line of "Waiting on you" is about: also each PR it names or links, and an ask without an item that has
        a claim, unless its session is closed: then no row of the claim asks it. A gap is about none of them: it is a
        question beside the change (steps/gap.md), which no row of the PR asks."""
        if line["what"].startswith("Gap beside "):
            return []
        return [*its, *filter(is_pull, named),
                *(key for key, claim in held.items() if claim["alive"] and line["what"].startswith(f"{key}:"))]

    # A wait on others is not about what its text names: that blocks it, and its link may lead to a PR of theirs.
    # Which of them hold up a finished PR: those that name it or its item, or whose link leads to that item.
    on_user = [(refs, line, owed, OTHER if holds_up.isdisjoint([*named, *names.find(line["url"], known, repos)])
                else FINISHED)
               for its, line, owed, named in listed(text, "Waiting on you", now, known, repos)
               if still_open(refs := about(its, line, named))]
    on_others = [(refs, line, named) for refs, line, _, named in listed(text, "Waiting on others", now, known, repos)
                 if still_open(line["key"].split())]

    def open_after(one):
        """An order line's [after X] while X is open: a PR the watcher still has, or anything else that no tracker says
        is over; else ''."""
        x = one["after"]
        return x if x and (x in covered if is_pull(x) else x not in finished) else ""

    def blockers(name, refs):
        """What is open and blocks a row (as `called`) or a name: what user.md says, then what the items `refs` need."""
        has_pr = any(map(is_pull, refs))
        by = [*blocked_by.get(name, []), *(need for ref in sorted(refs) if ref in tickets
                                          for need in items.still_needs(tickets[ref], has_pr))]
        return [x for x in dict.fromkeys(by) if x not in refs and not (x in tickets and tickets[x]["done"])]

    def item_key(one):
        """The key of an order line's row in `next`: its first open PR, else its first name."""
        return (next((ref for ref in one["refs"] if ref in covered and is_pull(ref)), None)
                or next((pr_of[ref] for ref in one["refs"] if ref in pr_of), None)
                or next(iter(one["refs"]), ""))

    def stopped(i, refs):
        """Whether order line `i` has an open [after X], or one of `refs` an open need or a "Waiting on others" line
        that names another item or PR: the sources of `blocked` below."""
        return bool((i is not None and open_after(order[i])) or blockers("", refs)
                    or any(set(on) & set(refs) and set(named) - set(on) - set(refs) for on, _, named in on_others))

    # What waits on the user wins: their line goes to `focus`, and an agent's claim on the same item draws no other row.
    waited_for = set()
    for refs, line, owed, kind in on_user:
        if not set(refs) & covered:
            ask({**line, "title": title(i := place(refs)) or line["title"]}, i, owed, kind)
            waited_for.update(refs)

    # What another session says it does claims the first item or PR it names, or the PR on its branch, unless a live
    # claim holds that; one that names neither is a row of its own.
    by_branch, loose = {branch_of(pr): key for key, pr in prs.items()}, []
    for name, said, places in sessions:
        its = next(iter([*names.find(said, known, repos), *(by_branch[at] for at in places if at in by_branch)]), None)
        if not its:
            loose.append(row(title=name, what=said, who=name))
        elif not (its in held and held[its]["alive"]):
            held[its] = {"kind": "session", "holder": name, "purpose": said, "stage": None, "doing": f"{name} · {said}",
                         "title": "", "since": now, "alive": True, "lapsed": 0}

    pr_of, line_of, asked_on = {}, {}, set()
    for key, pr in sorted(prs.items(), key=lambda kv: pr_order(kv[0])):
        refs = [key, *pr["tickets"]]
        if active & set(refs):
            continue
        pr_of.update(dict.fromkeys(pr["tickets"], key))
        i, action = place(refs), pr["action"]
        its = sorted((held[ref] for ref in refs if ref in held), key=lambda claim: claim["since"])
        claim = its[0] if its else None
        working = next(filter(agent_on, its), None)
        question = next(filter(asking, its), None)
        session = on_branch.get(branch_of(pr)) if pr["who"] != "you" else None
        owed = now - pr["since"]
        line = row(key=key, title=title(i) or short(pr["title"]), what=action, age=age(owed), url=pr["url"],
                   why=due_words(order[i]["due"], now)[0] if i is not None else "", detail=pr_detail(pr, claim))
        line_of[key] = line
        if id(question) in asked_on:   # on the row of another PR of the same item
            put_off(i, line, action)
        elif question:
            asked_on.add(id(question))
            answer(line, question, i, FINISHED if is_finished(pr) else OTHER)
        elif working or session:
            show(agents, i, agent(working, session, line, pr["tickets"]))
        elif shipping := shippable(pr):
            show(ready, i, {**line, "what": shipping})
        elif i is not None and order[i]["low"]:
            show(folds["low"], i, line)
        elif pr["who"] == "agent" and on_hold(i):
            # Nobody may start it: the row of its item in `next` carries it until the user says go.
            put_off(i, line, action)
        elif pr["who"] == "agent" and owed >= STALL_AFTER:
            target = " ".join(pr["tickets"]) or key
            show(stalled, i, {**line, "meta": lapse(claim) if claim else "no agent on it",
                              "prompt": f"Run the software factory on {target}: {action} ({pr['url']})."})
        elif pr["who"] == "agent":
            # Shown, not folded: a claim gap or a step owed a minute ago is still the factory's.
            show(agents, i, {**line, "what": f"queued · {age(owed) or '<1m'} · {action}"})
        elif part := part_of_user(pr):
            if not stopped(i, refs):
                ask({**line, "what": part}, i, owed, FINISHED)
            else:   # no ask while its item is blocked: the item's one row, where a blocked item goes
                put_off(i, line, part)
        else:
            show(waiting, i, line)

    # What each item waits for that no worker may start: its PR is paused, or a line of either section is about it.
    waits_for = {ref: f"{key} is paused" for key, pr in prs.items() if key not in line_of
                 for ref in pr["tickets"] if ref not in pr_of}
    waits_for |= {ref: f"waiting on {line['what']}" for refs, line, _ in on_others for ref in refs}
    waits_for |= {ref: f"your turn: {line['what']}" for refs, line, *_ in on_user for ref in refs}

    for key, claim in sorted(held.items()):
        # A PR's claim drew with its PR above; one on a PR that is not open draws nothing, but a session's.
        if key in active or key in pr_of or key in waited_for or key in prs or claim["kind"] == "pr":
            continue
        i = place([key])
        line = row(key=key, title=claim["title"] or title(i), url=address(key) if is_pull(key) else "")
        if asking(claim):
            answer({**line, "title": title(i)}, claim, i)
        elif agent_on(claim) or (claim["alive"] and i is None):
            show(agents, i, agent(claim, "", line, [key]))
        elif claim["alive"]:
            words_of.setdefault(i, []).append(doing(claim))
        elif claim["stage"] in AGENT_STAGES and claim["lapsed"] < LAPSED_WITHIN and not on_hold(i):
            show(stalled, i, {**line, "what": doing(claim), "age": age(claim["lapsed"]), "meta": lapse(claim),
                              "prompt": f"Run the software factory on {key}: it was at {claim['purpose']} when its "
                                        "claim lapsed."})
    agents += loose

    # An item in their order tagged `needs input` waits on the user: an ask, ranked by the order.
    for i, one in enumerate(order):
        if one["low"] or i in placed or set(one["refs"]) & active or any(at == i for _, at, _ in asks):
            continue
        if tags(record(one), i) == ["needs input"]:
            ask(row(key=one["refs"][0], title=one["title"], what="give your input"), i, 0)

    for one in sets:
        if one["land"] is None:
            since = now - one["at"]
            ask(row(key=f'set "{one["name"]}"', what=asked.question(one, mine), age=age(since)), None, since)

    groom = state and state["groom_prompt"]
    if groom and now < items.epoch(groom["shown_until"]):
        since = now - items.epoch(groom["at"])
        ask(row(what=f"{GROOM}: {groom['not_groomed']} not groomed", age=age(since)), None, since, OFFER)

    def drawn_next(i, key):
        """Whether an ask's item has a line in `next` that shows it: in the order, not low, in no other part, and for a
        PR's ask, keyed by that PR."""
        return (i is not None and i < len(own) and not order[i]["low"] and i not in placed
                and (not is_pull(key) or key == item_key(order[i])))

    # Past FOCUS, an ask that its line in `next` shows moves there; any other stays, so none is hidden.
    focus, later, later_at, in_order = [], [], {}, []
    for n, (_, i, line) in enumerate(sorted(asks, key=lambda one: one[0])):
        if n >= FOCUS and drawn_next(i, line["key"]):
            later.append(line)
            later_at[id(line)] = i
            words_of.setdefault(i, []).insert(0, f"your turn: {line['what']}")
        else:
            focus.append(line := tagged(line, tags(tickets.get(line["key"]), i, hold=False)))
            if n < FOCUS:   # one past it leaves the item's line to the ask already there
                placed.add(i)
        in_order.append(line)

    # A blocked PR's part rides as detail on its item's row in `next` when that row is the PR's; any other (its item
    # shown elsewhere, or a second PR of the item) is a row of its own.
    rides = {}
    for i, waits in deferred.items():
        keep = None if i in placed else item_key(order[i])
        for line in waits:
            if line["key"] == keep:
                rides[i] = line["detail"]
            else:
                parked.append(tagged(line, tags(None, i)))
                if after := open_after(order[i]):
                    blocked_by.setdefault(line["key"], []).append(after)

    # A wait on someone else wins over where the PR would otherwise be: it moves to `waiting` in the line's words. Only
    # what is the user's to do keeps its place, the wait as its detail.
    for refs, line, named in on_others:
        keys = {pr_of.get(ref, ref) for ref in refs} | set(refs)
        found = next(((rows, r) for rows in (ready, focus, later, folds["low"], stalled, agents, waiting, parked)
                      for r in rows if set(r["key"].split()) & keys), None)
        if found is None:
            i = place(keys)
            show(waiting, i, moved := {**line, "title": title(i)})
        else:
            rows, moved = found
            if rows is waiting:
                moved["what"] += f" · {line['what']}"
            elif rows is later:
                words_of[later_at[id(moved)]].append(f"waiting on {line['what']}")
            elif rows is ready or rows is focus or rows is folds["low"]:
                moved["detail"] = joined(moved.get("detail"), f"waiting on {line['what']}")
            else:
                rows.remove(moved)
                moved = {**{k: v for k, v in moved.items() if k not in ("meta", "prompt", "who")}, "what": line["what"],
                         "age": line["age"] or moved["age"], "detail": joined(moved.get("detail"), moved["what"])}
                waiting.append(moved)
        blocked_by.setdefault(called(moved), []).extend(name for name in named if name not in keys)

    upcoming, yours = [], []
    times = coming_up(text, order, now, known, repos)
    for i, one in enumerate(order):
        if set(one["refs"]) & active:
            continue
        if one["low"]:
            folds["low"] += [row(key=ref, title=one["title"], what="no PR") for ref in one["refs"] or [""]
                             if ref not in pr_of]
            continue
        if i in placed:
            continue
        rec, after = record(one), open_after(one)
        if one["you"]:
            rows, step = yours, next((t for t in times if not t["what"] and place(t["key"].split()) == i), None)
            words = words_of.get(i) or ([f"next: {step['title']} · {step['age']}"] if step else [])
        else:
            rows, words = upcoming, words_of.get(i) or (
                ["its line in user.md can't be read"] if one["wrong"] else ["say go"] if one["hold"] else
                [waits_for[ref] for ref in one["refs"] if ref in waits_for][:1] or
                ([] if after else [tail(one, rec, bool(state))]))
        due, soon = due_words(one["due"] or (rec["due"] if rec else None) or "", now)
        key = item_key(one)
        if after:
            blocked_by.setdefault(key or one["title"], []).append(after)
        rows.append(tagged(row(key=key, title=one["title"], what=" · ".join(words), why=due,
                               url=prs[key]["url"] if key in prs else "", **({"warn": True} if soon else {}),
                               **({"detail": rides[i]} if i in rides else {})), tags(rec, i)))
    upcoming += parked
    # The items that items.py suggests, after their own, until the user confirms them.
    shown = {*covered, *held, *(ref for one in order for ref in one["refs"]),
             *(ref for refs, *_ in (*on_user, *on_others) for ref in refs)}
    for key in state["suggested"] if state else ():
        if key in tickets and key not in shown:
            rec = tickets[key]
            due, soon = due_words(rec["due"] or "", now)
            upcoming.append(tagged(row(key=key, title=rec["title"], what="confirm to add to your order", why=due,
                                       **({"warn": True} if soon else {})), ["suggested", *items.tags(rec)]))
    if everything := pauses.everything():   # no agent owes a step
        agents += [{**{k: v for k, v in r.items() if k not in ("meta", "prompt")}, "what": f"paused · {r['what']}"}
                   for r in stalled]
        stalled.clear()
    soonest = min((paused_all[name]["until"] for name in active), default=None)
    # One shared note names the fold by its words before any colon: "search work paused to 12-29".
    notes = {paused_all[name]["note"].partition(":")[0].strip() for name in active}
    why_paused = notes.pop() if len(notes) == 1 else ""
    labels = {"low": f"{', '.join(one['title'] for one in order if one['low'] and one['title']) or 'low'} (low)",
              "paused": f"{why_paused} paused to {pauses.ends(soonest)}".lstrip() if soonest else ""}
    sections = (ready, focus, yours, stalled, agents, waiting, upcoming, *folds.values())
    # Every open PR that is not paused is one row somewhere. One that no rule above placed is shown as stalled, never
    # dropped or folded; the test fails on it.
    keys = {key for rows in sections for r in rows for key in r["key"].split()} | active
    for key, pr in prs.items():
        if not {key, *pr["tickets"]} & keys:
            stalled.append({**line_of[key], "meta": UNPLACED})

    def status(name):
        """The state of a blocker in words: a PR's from the watcher, an item's from their [hold] or its tracker."""
        if name in prs:
            pr = prs[name]
            return "draft" if pr["draft"] else "approved" if pr["approved"] else "in review"
        if on_hold(place([name])):
            return "on hold"
        return tickets[name]["status"].lower() if name in tickets else ""

    stops = {}                           # id(row): its open blockers
    for rows in sections:
        for r in rows:
            refs = set(r["key"].split())
            refs |= {ref for key in refs & prs.keys() for ref in prs[key]["tickets"]}
            by = stops[id(r)] = blockers(called(r), refs)
            if by:
                kept = [tag for tag in r.get("tags", []) if tag in ("suggested", "on hold")]
                r["tags"] = kept if "on hold" in kept else [*kept, "blocked"]
                if r["what"] == READY:
                    r["what"] = ""
                r["blocked"] = "blocked by " + ", ".join(f"{x} ({s})" if (s := status(x)) else x for x in by)

    def users_part(name):
        """What the user does to unblock the root of a chain, or '' when it is not theirs: their part of a PR, or the
        state of an item in their order or assigned to them (`ready` is the factory's)."""
        if name in prs:
            return part_of_user(prs[name])
        i, rec = place([name]), tickets.get(name)
        if i is None and not (rec and rec["mine"]):
            return ""
        its = tags(rec, i)
        return {"on hold": "say go", "ready": ""}.get(its[0], its[0]) if its else ""

    def roots(name, seen):
        """The ends of the chains of blockers from `name`, a circle ending where it repeats."""
        by = [x for x in blockers(name, {name}) if x not in seen]
        return [end for x in by for end in roots(x, seen | {name})] if by else [name]

    stuck = {"blocked", "needs input", "on hold"}
    if upcoming and not focus and all(stuck & set(r.get("tags", [])) for r in upcoming):
        ends = {}
        for r in upcoming:
            if "blocked" in r["tags"]:
                ends.update({x: users_part(x) for by in stops[id(r)] for x in roots(by, {r["key"]}) if x not in ends})
            else:
                ends.setdefault(r["key"], "say go" if "on hold" in r["tags"] else "needs input")
        if theirs := [f"{name}: {part}" for name, part in ends.items() if part]:
            focus.append(row(what=" · ".join(["nothing can start", *theirs])))
            in_order.append(focus[-1])

    taken = {name for name, claim in held.items() if claim["alive"]} | waits_for.keys()
    taken |= {ref for one in order if taken & set(one["refs"]) for ref in one["refs"]}   # one line, one piece of work

    def unread_of(rec):
        """The lines of the settings that can't be read and may be about the repo of this record."""
        return settings.about(rec["repo"], unread) if rec["repo"] else unread

    def may_start(r, kind):
        """Whether a worker takes this row by itself. The row of an item that has a PR has the PR's key."""
        rec = tickets.get(r["key"])
        return bool(rec and r.get("tags") == START_TAGS[kind] and rec["state"] == "open"
                    and not only_on_a_go(rec) and mine.lists(rec["repo"]) and r["key"] not in taken
                    and not reads.get(rec["part"], {}).get("error") and not unread_of(rec))

    if missed is None:
        told = store.load(store.REPORTED()).get("prs") or {}
        missed = not {pr["url"] for pr in told.values()} <= {pr["url"] for pr in prs.values()}
    hushed, start = quiet.since(now, quiet.last_prompt()), {}
    full = enough(now, [pr for name, pr in prs.items() if name not in active])
    # An item may have a pull request by now that nobody knows of.
    none = everything or not watched or looked > STALE_WATCHER or missed
    # A worker that was stopped keeps its place: it is to go on.
    stopped_too = {key for r in (*stalled, *agents) for key in (r["key"], *prs.get(r["key"], {}).get("tickets", ()))}
    running = {kind: live_workers(held, stage, stopped_too) for kind, stage in WORKER_STAGES.items()}
    for kind in WORKER_STAGES:
        target, fit = agent_target(text, kind), [r for r in upcoming if may_start(r, kind)]
        free = 0 if none else max(0, target - running[kind] if target else MOST - sum(running.values()))
        of_sets = [{"key": r["key"], "title": r["title"], "set": set_of[r["key"]]} for r in fit if r["key"] in set_of]
        others = [{"key": r["key"], "title": r["title"]} for r in fit if r["key"] not in set_of]
        start[kind] = [*of_sets, *(others if target and not hushed and not full else ())][:free]
        running[kind] += len(start[kind])

    for line in stalled:
        if its := [key for key in (line["key"], *prs.get(line["key"], {}).get("tickets", ())) if key in set_of]:
            line["set"] = set_of[its[0]]

    places = {"you": [*ready, *focus, *later, *yours], "at work": [*agents, *stalled, *waiting], "waits": upcoming}

    def held_up(key, said):
        """(how it stands, what keeps a worker from it) for an item that no worker may start, not even once nothing
        blocks it any more. `said`: by its row."""
        rec = tickets.get(key)
        if not rec or reads.get(rec["part"], {}).get("error"):
            return "waits", "its tracker could not be read"
        if unread_of(rec):
            return "you", "mend your settings first"
        if rec["state"] == "started":
            said += f', and nobody here is on it: name its pull request, or say "go on with {key}"'
        return "you", said if mine.lists(rec["repo"]) else "its repo is in no group that is on"

    def stands(key):
        """An item of a set: `how` it stands, `what` its row says, and `by` which open ones it waits. It is `done`,
        `paused`, `at work` (also while its pull request waits for others), `stopped` by a usage limit, `waits` for a
        free place or for what has to land first, or waits on `you`: only the user gets it on."""
        rec, spot = known.get(key) or {}, pr_of.get(key, key)
        how, r = next(((how, r) for how, rows in places.items() for r in rows if spot in r["key"].split()),
                      ("you", row(what="on none of your lists")))
        own = {**r, "tags": tags(tickets.get(key), place([key]))}   # without what blocks it
        if how == "waits" and (spot == key or not r.get("blocked")) and not any(
                may_start(own, kind) for kind in WORKER_STAGES):
            how, said = held_up(key, r["what"])
            r = row(what=said)
        if asked.is_over(key, known, prs):
            how, r = "done", row()
        elif key in active or any(key in pr["tickets"] and name in active for name, pr in prs.items()):
            how, r = "paused", row()
        elif how == "at work" and (at_limit := limited.get(key) or limited.get(spot)):
            how, r = "stopped", row(what=at_limit)
        return {"key": key, "title": rec.get("title", ""), "url": rec.get("url") or "", "how": how,
                "what": joined(r["what"], r.get("blocked", "")), "by": blockers(key, {key, spot})}

    # Those of a set that have no line in the order show in the row of their set, but for one that is still to close.
    shown_there = {key for one in order[len(own):] for key in one["refs"] if not known[key]["landed"]}
    board = {"paused": everything,
             "sets": [asked.row(one, [stands(key) for key in one["items"]], age(now - one["at"])) for one in sets],
             "ready": ready, "focus": focus, "asks": in_order, "yours": yours, "stalled": stalled, "start": start,
             "next": [r for r in upcoming if r["key"] not in shown_there], "agents": agents, "waiting": waiting,
             "coming": times[:COMING],
             "pulse": [*pulse(looked, text, held, mine.clones, hushed, full)],
             "folds": [{"id": name, "label": labels[name], "rows": rows} for name, rows in folds.items() if rows]}
    if {key for key, rec in every.items() if rec} - tickets.keys() or (not state and parts.giving(mine, "items")):
        board["tagsNote"] = "tags stale"
    if queue is not None:
        board["reviews"] = reviews(queue, now, repos)
        oldest = min((reads.get(part.name, {}).get("read") or 0 for part in parts.giving(mine, "reviews")), default=now)
        if now - oldest > items.STALE:
            board["reviewsNote"] = f"read {age(now - oldest)} ago" if oldest else "never read"
    drawn = [*(r for rows in sections for r in rows), *later, *board["coming"], *board.get("reviews", ())]
    said = "\n".join([*(r[part] for r in drawn for part in ("key", "title", "what", "blocked") if part in r),
                      *labels.values()])
    board["links"] = {said[start:end]: url for start, end, name in names.mentions(said, known, repos)
                      if (url := address(name))}
    return board


def main(argv):
    argparse.ArgumentParser(prog="software-factory sidebar", description=(
        "Prints the user's work as one JSON, for the pane beside the chat: what they can do now comes first.")
        ).parse_args(argv)
    print(json.dumps(current(time.time())))
