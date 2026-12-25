"""A set: what one ask of the user started. It has a name, its items, the words with which they asked for it, and those
with which they let what comes of it land, if they did. `software-factory set`:

  set '<name>' EX-1 EX-2 …       show what would happen. It starts nothing
  set '<name>' --said '<words>'  they asked to build what this session was shown last under that name: start it
  set '<name>' --land '<words>'  what is finished of it may also land; --no-land: each waits for their yes. Until one of
                                 these, `software-factory needs` asks them. Only steps/set.md of the skill keeps words
                                 from counting here that they said before they saw the plan
  set '<name>' --end             end it: nothing more starts or lands. What runs goes on
  set                            every set that goes on, item by item, and those that ended in the last week

sets.jsonl only grows, so that no write is lost. The newest line of a name says how that set stands:

  {"at", "session", "name", "said", "land", "items", "unknown"}   the user started it. `land`: the words that let it
      land, "" when they said no, None until they answer. `items`: {item: its title and url}, for once the item is over
      and on no list. `unknown`: the repos of which nobody knew what a merge deploys
  {"at", "name", "over"}                               it has ended, and how

Whether an item may start, sidebar.py says, by the same rules as for the user's own order; whether a pull request may
land without another question, alone.py does. An item never joins a set later: that is a new ask."""
import argparse
import json
import os
import shlex
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

import evidence
import facts
import items
import names
import pauses
import rows
import settings
import ship
import store
import words

# The sets there are

def every():
    """{name: the newest line about that set}."""
    return {line["name"]: line for line in map(json.loads, store.lines(store.SETS()))}


def live():
    """The sets that go on, the oldest first."""
    return sorted((one for one in every().values() if "items" in one), key=lambda one: one["at"])


def write(line):
    store.SETS().parent.mkdir(parents=True, exist_ok=True)
    with open(store.SETS(), "a", encoding="utf-8") as f:
        f.write(json.dumps(line) + "\n")


def is_over(key, known, prs):
    """Whether nothing is left to do for an item. `known`: items.known(), `prs`: the user's open pull requests as the
    watcher saves them. An item may have several, and its tracker calls it done after the first."""
    return (known.get(key) == {} or known.get(key, {}).get("done", False)) and not any(
        key in pr["tickets"] for pr in prs.values())


def left(one, known):
    """The items of a set that are not over."""
    prs = store.load(store.WATCH())
    return [key for key in one["items"] if not is_over(key, known, prs)]


def going(now):
    """Whether a set is at work: something of it is neither over nor paused."""
    known, paused = items.known(), pauses.active(store.load(store.PAUSES()), now)
    return not pauses.everything() and any(set(left(one, known)) - paused for one in live())


def news(now):
    """{id: line} of the sets that ended by themselves in the last week: after a weekend that is still news. One whose
    items are all over ends here."""
    known = items.known()
    for one in live():
        if not left(one, known):
            many = len(one["items"])
            write({"at": now, "name": one["name"], "over": f"all {many} items are done" if many > 1 else "it is done"})
    return {f"over {name} {one['at']}": f'the set "{name}" is over: {one["over"]}' for name, one in every().items()
            if one.get("over") and now - one["at"] < rows.WEEK}


# What the user is shown

def row(one, its, age):
    """The one row of a set on the board. `its`: each of its items as `stands` in sidebar.py gives it."""
    its = [item if item["title"] else {**item, **one["items"][item["key"]]} for item in its]
    many = Counter(item["how"] for item in its)
    said = [f"{many['done']} of {len(its)} done"]
    said += [f"{many[how]} {how}" for how in ("at work", "stopped", "waits", "paused") if many[how]]
    if many["you"]:
        said.append(f"on you: {', '.join(item['key'] for item in its if item['how'] == 'you')}")
    return {"key": one["name"], "title": "", "what": " · ".join(said), "why": "", "age": age, "url": "",
            "detail": words_of(one), "items": its}


def words_of(one):
    return f'build: "{one["said"]}"' + (f' · land: "{one["land"]}"' if one["land"] else "")


def question(one, mine):
    """What the user still has to say about a set, with what they need to know for it."""
    silent = [repo for repo in one["unknown"] if not facts.says_deploys(repo, mine, None)]
    return "may each of it that is finished, green and reviewed as its repo asks also land by itself?" + (
        f" Not known whether a merge deploys anything: {', '.join(silent)}" if silent else "")


def in_rounds(its):
    """{key: its round, from 1} for the items that can be built: each comes after what it waits for."""
    turn, rest = {}, {item["key"]: item["by"] for item in its if item["how"] in ("waits", "at work")}
    while ready := [key for key, by in rest.items() if turn.keys() >= set(by)]:
        for key in ready:
            turn[key] = 1 + max((turn[need] for need in rest.pop(key)), default=0)
    return turn


def chain(turn, its):
    """The longest chain of items that each wait for the one before."""
    by, found = {item["key"]: item["by"] for item in its}, [max(turn, key=turn.get)]
    while turn[found[0]] > 1:
        found.insert(0, next(need for need in by[found[0]] if turn[need] == turn[found[0]] - 1))
    return found


def free(name):
    """Refuses the name of a set that goes on."""
    if any(one["name"] == name for one in live()):
        raise ship.Fail(f'"{name}" goes on already: take another name, or end that one with --end')


def running(name):
    """The set of this name that goes on."""
    if not (found := [one for one in live() if one["name"] == name]):
        raise ship.Fail(f'no set called "{name}" goes on')
    return found[0]


def named(asked_for):
    """The items that these words name."""
    known, found = items.known(), []
    for word in asked_for:
        its = [key for key in names.meant(word, known) if key in known]
        if not its:
            raise ship.Fail(f"{word!r} is no open item on your lists: it is done, or no part lists it, or two are "
                            "called so (then name its repo, as in hello#EX-12). Name a pull request by itself")
        found += its
    return list(dict.fromkeys(found))


def place(repo):
    """What keeps a worker from starting in the clone of this repo, or ""."""
    clones = [folder for folder, repos in evidence.clones().items() if repo.lower() in repos]
    if not clones:
        return "`clones` in your settings leads to no clone of it"
    file = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home()) / ".claude.json"   # Claude Code's own
    projects = json.loads(file.read_text(encoding="utf-8")).get("projects", {}) if file.exists() else {}
    if any(projects.get(str(folder), {}).get("hasTrustDialogAccepted") for folder in clones):
        return ""
    return f"Claude Code does not trust {clones[0]}. Open `claude` there once and agree"


def listed(heading, lines):
    return [heading, *(f"- {line}" for line in lines), ""] if lines else []


def preview(name, asked_for, now):
    """Shows a set before it starts, and saves what was shown."""
    import sidebar   # which imports this file

    free(name)
    keys, known = named(asked_for), items.known()
    over = [key for key in keys if is_over(key, known, {})]
    keys = [key for key in keys if key not in over]
    if not keys:
        raise ship.Fail("all of these are done")
    if not items.load(now):
        raise ship.Fail("your items were not read for two hours: call software_factory_refresh, then run this again")
    one = {"name": name,
           "items": {key: {"title": known[key]["title"], "url": known[key]["url"] or ""} for key in keys}}
    trial = {**one, "at": now, "said": "", "land": ""}   # "": it asks nothing
    its = next(row for row in sidebar.current(now, also=[trial])["sets"] if row["key"] == name)["items"]
    turn, by_key = in_rounds(its), {item["key"]: item for item in its}
    rounds = max(turn.values(), default=0)

    table = []
    for key in sorted(turn, key=turn.get):
        item = by_key[key]
        first = "a study, then it asks you to pick" if items.tags(known[key]) == ["not groomed"] else "its build"
        first = f"is at work: {item['what']}" if item["how"] == "at work" else first
        table.append((f"{turn[key]}", f"[{key}]({item['url']})" if item["url"] else key, rows.cell(item["title"]),
                      rows.cell(f"{first}, after {', '.join(item['by'])}" if item["by"] else first)))
    lines = [f"## {name}: {len(keys)} items, {len(turn)} of them can be built", "",
             rows.table(("Round", "Item", "What it is", "Starts with"), table), ""]
    if rounds > 1:
        lines += [f"The longest chain, one after the other: {', '.join(chain(turn, its))}", ""]
    if over:
        lines += [f"Left out, because it is done: {', '.join(over)}", ""]
    lines += listed("Can't start:", [f"{key} ({by_key[key]['title']}): {why_not(by_key[key], turn, by_key)}"
                                     for key in keys if key not in turn])

    mine, repos = settings.load(), {}
    for key in turn:
        repos.setdefault(known[key]["repo"], []).append(key)
    unknown = repos.pop(None, [])
    markers = {repo: words.on_github(repo, None)[1] for repo in repos}
    deploys = {repo: facts.of(repo, mine, markers[repo])["deploys"] for repo in repos}
    lines += listed("A merge there deploys, and such a pull request waits for your yes to the deploy:", [
        f"{repo}: " + " and ".join(f"{what} (a change in `{folder}`)" if folder else what
                                   for folder, what in its_folders.items())
        for repo, its_folders in deploys.items() if its_folders])
    one["unknown"] = [repo for repo in repos if not facts.says_deploys(repo, mine, markers[repo])]
    if one["unknown"]:
        lines += [f"Not known whether a merge deploys anything: {', '.join(one['unknown'])}. If one of them does, say "
                  "so before anything lands.", ""]
    prs, others = store.load(store.WATCH()), [other for other in live() if not other["land"]]
    lines += listed("These wait for your yes, also when the others may land by themselves:", [
        *(f"{key}: its pull request {ref} is older than this set"
          for key in keys for ref, pr in prs.items() if key in pr["tickets"]),
        *(f'{key}: the set "{other["name"]}", which may not land, has it too'
          for key in keys for other in others if key in other["items"])])
    if unknown:
        lines += [f"No repo is named on {', '.join(unknown)}: once it is built, it waits for their yes unless it is "
                  "known what a merge there deploys.", ""]
    lines += listed("No worker can start here yet:", [f"{repo} ({', '.join(its_keys)}): {stop}"
                                                      for repo, its_keys in repos.items() if (stop := place(repo))])
    lines += [
        "At most five are built at once, or as many as your target says, also while you are away, as long as this "
        "session stays open and the computer awake. Each comes back as a finished draft, for you to approve." + (
            " One of a later round starts only when those before it have landed, so while nothing lands by itself it "
            "gets no further than round 1." if rounds > 1 else ""), "",
        "If you say so, each one that is finished, green and has the review its repo asks for also lands by itself. "
        "One that deploys, asks something or leaves a step for after its merge waits for you all the same, and so does "
        "each change to hooks, workflows, settings of permissions or agents, and what the factory itself goes by."]
    store.save(shown(), one)
    return lines


def why_not(item, turn, by_key):
    """Why an item of a set can't start."""
    if item["how"] == "you":
        return "it is on hold" if item["what"] == "say go" else item["what"].removeprefix("say go: ")
    if item["how"] == "paused":
        return "it is paused"
    stops = {need: "can't start" if need in by_key else "is not in this set" for need in item["by"] if need not in turn}
    return " and ".join(f"waits for {need}, which {why}" for need, why in stops.items())


def shown():
    """The file of the set that this session showed last and that has not started."""
    return rows.place().with_suffix(".set.json")


def start(name, said, now):
    import sidebar

    pauses.refuse()
    free(name)
    seen = store.load(shown())
    if seen.get("name") != name:
        raise ship.Fail(f'this session was not shown a set "{name}": run software-factory set {shlex.quote(name)} with '
                        "its items first, and show the user what it prints")
    write({**seen, "at": now, "session": os.environ.get("CLAUDE_CODE_SESSION_ID", ""), "said": said, "land": None})
    shown().unlink()   # one ask starts it once
    return [f'Understood: build the {rows.count(len(seen["items"]), "item", "items")} of "{name}".   '
            f'Your words: "{said}"',
            *(f"start {kind}: {r['key']} {r['title']}" for kind, its in sidebar.current(now)["start"].items()
              for r in its if r.get("set") == name)]


def landing(name, said):
    """`said`: their words, or "" when each merge is to wait for their yes."""
    write({**running(name), "land": said})
    if not said:
        return [f'Understood: each finished one of "{name}" waits for your yes']
    return [f'Understood: what is finished of "{name}" also lands.   Your words: "{said}"',
            "Now take the mark `asks` off each of its finished drafts that asks for nothing but the approval, then run "
            "`software-factory alone`"]


def end(name, now):
    running(name)
    write({"at": now, "name": name, "over": ""})   # "": they know, so it is no news
    return [f'"{name}" has ended. Nothing more starts or lands for it. Its workers, branches and worktrees stay. '
            "A landing that runs already goes on; `software-factory pause all` stops it"]


def ended(now):
    """[(the line with which a set began, the one with which it ended)] for the last week, the newest first."""
    began = {line["name"]: line for line in map(json.loads, store.lines(store.SETS())) if "items" in line}
    over = sorted((one for one in every().values() if "over" in one), key=lambda one: one["at"], reverse=True)
    return [(began[one["name"]], one) for one in over if now - one["at"] < rows.WEEK]


def block(heading, said, its):
    """How a set stands. `its`: (item, its title, its link, how it stands) for each."""
    return ["", f"## {heading}", "", said, "", rows.table(("Item", "What it is", "Now"), (
        (f"[{key}]({url})" if url else key, rows.cell(title), rows.cell(how)) for key, title, url, how in its))]


def progress(now):
    """Every set that goes on, item by item, then what became of those that ended lately."""
    import sidebar

    lines, known = [], items.known()
    for one in sidebar.current(now)["sets"]:
        lines += block(f"{one['key']}: {one['what']}", one["detail"], [
            (item["key"], item["title"], item["url"], f"{item['how']}: {item['what']}" if item["what"] else item["how"])
            for item in one["items"]])
    lines = lines[1:] or ["No set goes on."]
    for one, end in ended(now):
        when = f"{datetime.fromtimestamp(end['at']):%m-%d %H:%M}"
        lines += block(f"{one['name']}: {end['over'] or 'ended by the user'}, {when}",
                       words_of(one),
                       [(key, its["title"], its["url"], "done" if is_over(key, known, {}) else "not done")
                        for key, its in one["items"].items()])
    return lines


def main(argv):
    p = argparse.ArgumentParser(prog="software-factory set", description=(
        "Several items that the user starts with one ask: shows them first, notes their words, says how far they are."))
    p.add_argument("name", nargs="?", help="what the user calls it")
    p.add_argument("items", nargs="*", metavar="item", help="such as EX-12: shows what would happen and starts nothing")
    p.add_argument("--said", metavar="WORDS", help="the user's own words that ask to build it: starts it")
    p.add_argument("--land", metavar="WORDS", help="their own words, once they were shown it, that it may also land")
    p.add_argument("--no-land", action="store_true", help="they answered no: each merge waits for their yes")
    p.add_argument("--end", action="store_true", help="end it; workers, branches and worktrees stay")
    a, now = p.parse_args(argv), time.time()
    name = " ".join((a.name or "").split())
    if (a.said is not None) + (a.land is not None) + a.no_land + a.end + bool(a.items) > 1:
        p.error("the items, --said, --land, --no-land and --end: one of these at a time")
    if a.name is not None and not name:
        raise ship.Fail("a set has a name")
    said = " ".join((a.said or a.land or "").split())
    if not said and (a.said, a.land) != (None, None):
        raise ship.Fail("--said and --land take the user's own words: without them there is no yes")
    if a.said is not None:
        lines = start(name, said, now)
    elif a.land is not None or a.no_land:
        lines = landing(name, said)
    elif a.end:
        lines = end(name, now)
    elif a.items:
        lines = preview(name, a.items, now)
    elif name:
        p.error("name its items too, or say what to do with it: --said, --land, --no-land or --end")
    else:
        lines = progress(now)
    print("\n".join(lines))
