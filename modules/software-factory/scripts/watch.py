"""What `software-factory watch` does: it waits until something may need a step, prints a line for each such thing, and
ends. The main session runs it in the background, so its end wakes that session, which then starts it again. It reads
GitHub and changes nothing there.

**The user's open pull requests (PRs)**, read every POLL seconds. What is told of them:
- one was opened, or is on the list no more: merged, or closed;
- it went into draft or out of it, or GitHub's review decision moved;
- whose turn it is, or what comes next, moved: to `agent` or `you`, or to `others` when that is no running check;
- of two waits on `others`, only the end of the running checks, green or red.
One that may land without another question (alone.py) is an agent's turn: its action is MAY_LAND, so it is told, shown
and called stalled like every other step of an agent.
Of a PR that the settings leave alone, and of one that is paused or whose item is, only that it merged or closed. Once
one has merged, the item that it finishes counts as landed, and one that it is a part of does not start by itself
(items.py). It is told with its steps `Then:` that are still to do (lines.py).

**What the other sources have for the main session**, each line once for as long as it holds:
- `timer due:` a line of `## Timers` in user.md whose time has come, or a pause that is over;
- `stalled:`, `start build:` and `start groom:` the sidebar's rows of these names;
- a set of the user's (asked.py) that is over;
- what the parts found in trackers and chats (reads.py), what to ask the user about their items (items.py), what went
  live or failed to (live.py), what the user approved and whose author pushed since their review (review_queue.py), and
  which worker returned, stopped or waits (workers.py). `workers failing:` when that can't be read, because nothing else
  says it.
A source that fails stops nothing, and what it said is not forgotten. An approval that was not passed on yet is told
once to each new session.

**Its files.** watch-state.json has the open PRs at the last look: {name: {"title", "url", "who", "action", "step",
"draft", "decision", "approved", "approval", "tickets", "could_tie", "branch", "since"}}. When it was written is when
GitHub was last read. `who` is "" for a PR that is left alone. `approval`: what the user has to read before their yes.
`tickets`: its items. `could_tie`: words that would tie it to one if a part lists them, so that the readers are asked
about them. `since`: when `who` or `action` last changed.
watch-state-reported.json has the same PRs as the session knows them, and is written after the lines are printed: a
watcher that dies in between leaves the change to the next one. A move that needs no step is known at once; one that is
held back, by a pause or for the digest, only when it is told. One that is on the list no more stays there for one look
when GitHub does not say that it ended. In that look the sidebar takes its item for free, so no `stalled:` or `start`
line is said. Beside them `timers`, the ids of the lines that were said and still hold, and three times: `quiet`, when
the quiet mode that was last seen began; `digest`, when the last digest was given; `awake`, since when somebody had to
read the trackers and chats: the start of this session's first watcher, the end of quiet mode, or the first look after
AWAY without one, when the computer slept or the session was closed. At its very first look there is nothing to compare
with, so it says nothing and waits on. A new session's first watcher, and one after such a gap, says again what is still
to be started or taken up and which workers' answers nobody has read.

**Quiet mode** (quiet.py). It looks every quiet.QUIET_POLL seconds, asks nothing about reviews and deploys, and wakes
the session only for what can't wait: a PR that merged or closed, one that moved to `agent` or got a request for
changes, also when it was opened that night, a line of `## Timers`, a worker. The rest is held for the digest, a line
`morning` with all of it below: first how far each set is. While a set goes on, the night is looked after like the day:
it looks every POLL seconds, the trackers are read, and what the set needs wakes the session too, as does what may land
without asking. All other lines still wait for the digest.

**While everything is paused** (`pause all`, pauses.py) it tells only of a PR that merged or closed and of a line of
`## Timers`. All else waits for the end of that pause, and what was said shortly before is then said once more.

**One watcher at a time.** A new one replaces the one that holds store.LOCK, which prints REPLACED and ends. That file
has its process id and, on the next line, its session's id: the trackers and chats are read in that session. A watcher
whose session is gone ends at its next look. A session keeps the version of the plugin that it began with, so at each
look the watcher hands over to the newest one that is installed."""
import argparse
import fcntl
import os
import signal
import sys
import time
from pathlib import Path

import alone
import asked
import facts
import items
import live
import my_prs
import names
import parts
import pauses
import quiet
import reads
import review_queue
import sets
import settings
import ship
import sidebar
import store
import workers
from lines import before, code
from owed import steps

POLL = 300
AWAY = 2 * POLL
PROMPT_CHECK = 30   # while quiet, a prompt of the user ends the wait within so many seconds
MAY_LAND = "may land without asking"
REPLACED = "watch: replaced by a newer watcher; this one ends (do not start it again)"


# The open PRs. In here they go by their address: a name gets or loses its owner when another PR comes or goes.

def by_url(rows):
    return {row["url"]: row for row in rows.values()}


def by_name(rows):
    return {name_of(url, rows): row for url, row in rows.items()}


def name_of(url, urls):
    """What the PR at `url` is called beside those at `urls`."""
    return names.ref(url, {names.PULL.match(other)[1] for other in urls})


def in_order(url):
    repo, number = names.PULL.match(url).groups()
    return repo, int(number)


def running(row):
    """Whether it waits for its checks. A move into that needs no step."""
    return row["who"] == "others" and row["action"].startswith(my_prs.NOT_YET)


def steady(row):
    """What must change for a PR to have moved. Which of its checks still run is no move."""
    return row["who"], "" if running(row) else row["action"]


def snapshot(prev, judge):
    """{address: row} for every open PR of the user. `prev`: the rows of the look before. `judge`: whether to ask which
    of them may land without asking. Raises ship.Fail."""
    setup, known, now = settings.load(), items.known(), round(time.time())
    patterns = [part.toml["read"]["key"] for part in parts.active(setup) if "key" in part.toml.get("read", {})]
    rows, below, prs = {}, {}, my_prs.search(setup)
    for pr in prs:
        if sets.hidden(pr, setup):
            continue
        below[pr["url"]] = before(pr)
        its, was = facts.of(pr["repo"], setup, pr["marker"]), prev.get(pr["url"])
        act = my_prs.next_action(pr, its)
        # Without the links to review threads at its end: they change with every reply.
        turn = {**act._asdict(), "action": act.action.partition(": [1](")[0]}
        if was and (act.action == my_prs.UNSURE
                    or pr["mergeable"] == "UNKNOWN" and was["action"].startswith(my_prs.CONFLICT)):
            # GitHub is working out anew whether it can be merged: what it said of that last stands.
            turn.update({name: was[name] for name in turn if name in was})
        elif sets.left_alone(pr, setup):
            turn = {**dict.fromkeys(turn, ""), "action": f"left alone, as your settings say ({turn['action']})"}
        rows[pr["url"]] = {
            "title": pr["title"], "url": pr["url"], **turn, "draft": pr["isDraft"], "decision": pr["reviewDecision"],
            "approved": my_prs.approved(pr, its), "approval": "; ".join(pr["approval"]),
            "tickets": names.tied(pr, known), "could_tie": names.could_tie(pr, patterns), "branch": pr["headRefName"]}
    # One that lands after another waits when that one does.
    at = {pr["ref"]: pr["url"] for pr in prs}
    while stuck := [(url, late) for url, first in below.items() if rows[url]["step"] == "merge"
                    and (late := [ref for ref in first if rows.get(at.get(ref), {}).get("step") != "merge"])]:
        for url, late in stuck:
            rows[url].update(who="others", action=f"ready, but it lands after {' and '.join(late)}", step="")
    try:
        may, held = alone.landings(prs, setup, now) if judge else ({}, {})
    except Exception as e:   # what was so stays so: `software-factory alone` and `land` ask again themselves
        print(f"watch: what may land without asking could not be told: {e!r}", file=sys.stderr)
        may, held = {url for url, row in prev.items() if row["action"] == MAY_LAND}, {}
    for url in rows.keys() & may:
        rows[url].update(who="agent", action=MAY_LAND)
    for url in rows.keys() & held:
        rows[url]["approval"] = "; ".join(filter(None, (rows[url]["approval"], held[url].read)))
    for url, row in rows.items():
        was = prev.get(url)
        row["since"] = was["since"] if was and steady(was) == steady(row) else now
    return rows


def needs_step(old, row):
    """Whether a move of `who` or `action` may need a step, as the docstring says."""
    if row["who"] != "others":
        return True
    return not running(row) and (old["who"] != "others" or running(old))


def change(old, row):
    """What changed on an open PR, in words, or ""."""
    if not row["who"]:
        return ""
    turn = f"{row['who']}: {row['action']}"
    if not old:
        return f"opened ({'draft' if row['draft'] else 'ready'}): {turn}"
    moved = []
    if old["draft"] != row["draft"]:
        moved.append("back to draft" if row["draft"] else "out of draft")
    if old["decision"] != row["decision"]:
        was, now = ((one["decision"] or "none").lower().replace("_", " ") for one in (old, row))
        moved.append(f"review: {was} -> {now}")
    if steady(old) != steady(row) and needs_step(old, row):
        moved.append(f"{old['who'] or 'nobody'}: {old['action']} -> {turn}")
    return f"{row['title']}: {'; '.join(moved)}" if moved else ""


def left(rows, seen):
    """{address: what became of it, in words} for PRs that are on the list no more. Without those that the look before
    had `seen` and that GitHub still calls open or gives no answer for: its search can miss one, so the next look asks
    once more. `items.merged` hears of each merged one."""
    found = my_prs.ask_each(list(rows), "url state title body headRefName baseRefName "
                                        "baseRepository{defaultBranchRef{name}}") if rows else {}
    known, out = items.known(), {}
    for url, row in rows.items():
        pr = found.get(url)
        if url in seen and (url not in found or pr and pr["state"] == "OPEN"):
            continue
        its, what, still = row["tickets"], "is on the list of open PRs no more", ""
        if pr:
            its, what = names.tied(pr, known), pr["state"].lower()
            if what == "merged" and (to_do := steps(pr)):
                still = f"; still to do: {', '.join(map(code, to_do))}"
            base, default = pr["baseRefName"], pr["baseRepository"]["defaultBranchRef"]["name"]
            if what == "open":
                what = "is still open, but not on your list any more"
            elif what == "merged":
                items.merged(its, names.finishes(pr, known) if base == default else ())
                if base != default:
                    what = f"merged into the branch {base}, not into {default}"
        belongs = f" ({' '.join(its)})" if its else ""
        out[url] = f"{what}{belongs}: {row['title']}{still}"
    return out


def wakes_at_night(old, row):
    """Whether a change can't wait for the morning. `old` is None for a PR that nobody was told of yet, `row` for one
    that is on the list no more."""
    if row is None:
        return True
    return (row["who"] == "agent" and (not old or steady(old) != steady(row))
            or row["decision"] == "CHANGES_REQUESTED" and (not old or old["decision"] != row["decision"]))


# The other sources. Each gives {id: line}.

def timers(text, now):
    """The lines of `## Timers` whose time has come, however long ago: maybe nobody watched then."""
    out = {}
    for line in sidebar.section(text, "Timers"):
        if (span := sidebar.span(line.partition(" ")[0])) and span[0] <= now:
            out[line] = f"timer due: {line}"
    return out


def ended(paused, now):
    """The pauses that are over. Those that the sidebar shows as one row, with one note and one end, are one line."""
    return {f"{' '.join(those)} {until}": f"timer due: the pause of {', '.join(those)} ended {pauses.ends(until)}: "
                                          "resume, extend or clear it"
            for (_, until), those in pauses.ended(paused, now).items()}


def asks(now):
    """What to ask the user about their items, or None when the last read is too old to tell."""
    state = items.load(now)
    return items.asks(state, now) if state else None


def owed(now, missed):
    """Each step of an agent that nobody is on, and each worker to start now. The id of one that can't wait for the
    morning while a set goes on begins with `night`. None when the look `missed` a PR: its item looks free then."""
    if missed:
        return None
    view = sidebar.current(now, missed=False)
    found = [(row, f"stalled {row['key']} {row['what']}",
              f"stalled: {row['key']} {row['title']}: {row['what']} {row['url']}".rstrip()) for row in view["stalled"]]
    found += [(row, f"start {kind} {row['key']}", f"start {kind}: {row['key']} {row['title']}")
              for kind, rows in view["start"].items() for row in rows]
    return {f"night {i}" if row.get("set") or row.get("what") == MAY_LAND else i: line for row, i, line in found}


def how_far(now):
    """A line for each set that goes on."""
    try:
        return [f"set {one['key']}: {one['what']}" for one in sidebar.current(now)["sets"]]
    except Exception as e:   # the digest has more to say
        print(f"watch: how far the sets are could not be told: {e!r}", file=sys.stderr)
        return []


def found(now, awake, missed):
    """({id: line} of every source, the names of those that could not answer). An id starts with the name of its source.
    One with an empty line holds, but there is nothing to say."""
    out, silent = {}, set()
    for name, source in {"reads": lambda: reads.due(now, awake), "asks": lambda: asks(now),
                         "owed": lambda: owed(now, missed), "sets": lambda: None if missed else asked.news(now),
                         "live": live.due, "approvals": review_queue.approvals,
                         "rereviews": review_queue.rereviews, "workers": workers.due}.items():
        try:
            lines = source()
        except Exception as e:   # whatever it is, the PRs are still watched
            print(f"watch: {name} failed: {e!r}", file=sys.stderr)
            lines = None
            if name == "workers":
                out["workers failing"] = f"workers failing: {e}"
        if lines is None:
            silent.add(name)
        else:
            out.update({f"{name} {i}": line for i, line in lines.items()})
    return out, silent


# The program

def newest():
    """The command of the newest installed version of this plugin, or None when that is this one."""
    here = Path(__file__).resolve().parent.parent

    def version(folder):
        try:
            return tuple(int(part) for part in folder.name.split("."))
        except ValueError:
            return None
    if version(here) is None:   # not installed: a clone of the repo
        return None
    command = Path("bin", "software-factory")
    best = max((d for d in here.parent.iterdir() if version(d) and (d / command).is_file()), key=version)
    return best / command if version(best) > version(here) else None


def doze(seconds, last):
    """Sleeps, but no longer than until the user types something: `last` is when they last did."""
    end = time.time() + seconds
    while (rest := end - time.time()) > 0 and quiet.last_prompt() == last:
        time.sleep(min(PROMPT_CHECK, rest))


def replaced(*_):
    """At once, also in the middle of a look: sys.exit would first wait for every answer of GitHub that is under way."""
    print(REPLACED, flush=True)
    os._exit(0)


def hold(path):
    """(the lock file, ours as long as it is open; whether the last watcher was this session's too). Tells the watcher
    that holds it to end."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = open(path, "a+")
    lock.seek(0)
    pid, _, session = lock.read().partition("\n")
    me = os.environ.get("CLAUDE_CODE_SESSION_ID", "")

    def ours():
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except BlockingIOError:
            return False
    if not ours():
        try:
            if int(pid or 0) > 0:
                os.kill(int(pid), signal.SIGUSR1)
        except (ValueError, ProcessLookupError, PermissionError):
            pass
        for _ in range(100):
            time.sleep(0.1)
            if ours():
                break
        else:
            raise ship.Fail(f"another watcher holds {path} and does not end")
    lock.truncate(0)
    lock.write(f"{os.getpid()}\n{me}")
    lock.flush()
    return lock, session == me


def main(argv):
    p = argparse.ArgumentParser(prog="software-factory watch", description=(
        "Waits until something of yours may need a step, prints one line for each such thing, and ends. A session runs "
        "it in the background and wakes when it ends."))
    p.add_argument("--once", action="store_true", help="look only once, and say so when there is "
                                                       "nothing new; in quiet mode it waits all the same, unless a set "
                                                       "goes on")
    once = p.parse_args(argv).once
    parent = os.getppid()
    signal.signal(signal.SIGUSR1, replaced)
    lock, same = hold(store.LOCK())
    with lock:
        watch(argv, once, parent, same)


def watch(argv, once, parent, same):
    """Looks until there is something to say. `parent`: the process that started this one. `same`: whether the last
    watcher was this session's too."""
    state = store.WATCH()
    polled = state.stat().st_mtime if same and state.exists() else 0
    prev = by_url(store.load(state)) if state.exists() else None
    said = store.load(store.REPORTED())
    old = by_url(said["prs"]) if said.get("prs") is not None else prev
    fired = {i for i in said.get("timers", []) if same or not i.startswith("approvals ")}
    if time.time() - polled > AWAY:   # nobody may have acted on what was said last
        fired = {i for i in fired if not i.startswith(("owed ", "workers "))}
    marks = {name: said[name] for name in ("quiet", "digest", "awake") if name in said}
    failures = 0

    def report(lines, prs):
        if lines:
            print("\n".join(dict.fromkeys(lines)), flush=True)   # one line may stand for several ids
        store.save(store.REPORTED(), {"prs": None if prs is None else by_name(prs), "timers": sorted(fired), **marks})

    while True:
        if os.getppid() != parent:
            print("watch: its session is gone, so it ends", file=sys.stderr)
            return
        if command := newest():
            os.execv(sys.executable, [sys.executable, str(command), "watch", *argv])
        seen = prev or {}
        last, now = quiet.last_prompt(), time.time()
        hushing = quiet.is_quiet(now, last)
        at_work = hushing and asked.going(now)   # a set goes on in the night
        try:
            new = prev = snapshot(seen, not hushing or at_work)
            failures = 0
            store.save(state, by_name(new))
        except ship.Fail as e:
            failures += 1
            if once or failures == 3:
                raise ship.Fail(f"your open pull requests could not be read: {e}") from e
            new, seen = old, {}
        if hushing:
            marks["quiet"] = quiet.since(now, last)
        # In quiet mode nobody reads either, but for a set.
        woke = hushing and not at_work or now - polled > AWAY or "awake" not in marks
        if woke:
            marks["awake"] = now
        polled = now
        if not hushing:
            try:
                review_queue.refresh(now)
            except Exception as e:   # neither this nor the next may stop the watch on the user's own PRs
                print(f"watch: the reviews could not be looked at: {e!r}", file=sys.stderr)
            try:
                live.refresh(now)
            except Exception as e:
                print(f"watch: what runs could not be looked at: {e!r}", file=sys.stderr)
        first = old is None and new is not None
        if first:
            old = new
        if woke or first:
            report([], old)

        before, after = old or {}, new or {}
        # One that was opened and is gone again may stand only in the look before: at night nobody was told of it yet.
        missing = {url: row for url, row in {**seen, **before}.items() if url not in after}
        gone = left(missing, seen)
        every = {*gone, *after}
        unsure = missing.keys() - gone.keys()
        paused = pauses.load(items.known(), {names.PULL.match(url)[1] for url in every}, {*after, *unsure})
        aside, everything = pauses.active(paused, now), pauses.everything()
        pending, untold = {}, set()   # `untold`: whose change waits for the end of a pause or for the digest
        for url in sorted(every, key=in_order):
            name = name_of(url, every)
            if url in after and (everything or aside & {name, *after[url]["tickets"]}):
                untold.add(url)
                continue
            if what := gone.get(url) or change(before.get(url), after[url]):
                pending[url] = f"{name} {what} {url}"
        clock = timers(store.user(), now)
        lines, silent = found(now, marks["awake"], unsure)
        holds = {**clock, **ended(paused, now), **lines}
        fired = {i for i in fired if i in holds or i.split(" ")[0] in silent}
        # The line of a worker, `worker <key> …`, is not due as long as its item or a pull request of that is paused.
        rest = aside | {key for url, row in after.items() if name_of(url, every) in aside for key in row["tickets"]}
        due = [i for i, line in holds.items() if line and i not in fired
               and not (i.startswith("workers ") and line.split()[1] in rest)]
        told = []
        if everything:
            due = [i for i in due if i in clock]
            fired = {i for i in fired if not i.startswith(("owed ", "workers "))}   # nobody may act on them now
        elif quiet.digest_due(now, last, marks.get("quiet"), marks.get("digest", 0)):
            told, marks["digest"] = ["morning", *how_far(now)], now
        elif hushing:
            due = [i for i in due if i in clock or i.startswith("workers ") or at_work and i.startswith("owed night ")]
            of_sets = {key for one in asked.live() for key in one["items"]} if at_work else set()
            untold |= {url for url in pending if not wakes_at_night(before.get(url), after.get(url))
                       and of_sets.isdisjoint(after[url]["tickets"])}
        fired |= set(due)
        told += [*(line for url, line in pending.items() if url not in untold), *(holds[i] for i in due)]
        if once and (not hushing or at_work) and not told:
            told = [f"nothing new ({len(after)} open PRs)"]
        if new is not None:   # what the next look compares with, also after a move that woke nobody
            old = {url: row for url, new_row in after.items()
                   if (row := before.get(url) if url in untold else new_row)}
            old |= {url: row for url, row in missing.items() if url not in gone}
        report(told, old)
        if told:
            return
        if hushing:
            doze(POLL if at_work else quiet.QUIET_POLL, last)
        else:
            time.sleep(POLL)
