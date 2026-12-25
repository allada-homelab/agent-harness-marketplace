"""The board: the user's items, each with its open pull requests (PRs), what comes next and whose turn that is, then the
PRs without an item. GitHub is read now. The items are those of the last read of their parts (items.json); a line on top
says so when that is old or failed, and so does each mistake in the settings, which may hide something.

Whose turn: `agent` (the factory's), `you`, `others`, or nobody's, such as an item that was never started or that the
user paused. What an agent would do is the user's turn while a line of their Focus order holds it (`[hold]`). Behind it
stands the session that is at work there: the one with the claim on the item or its PR, or one in a clone of the PR's
repo that has its branch open. No second worker starts there.

Somebody else's item, or one of a repo whose group is off, is listed only when a PR of the user's belongs to it."""
import argparse
import re
import time
from collections import Counter
from datetime import datetime

import asked
import facts
import items
import my_prs
import names
import parts
import pauses
import sets
import settings
import ship
import sidebar
import store
import tools
from rows import cell

WHO = ("agent", "you", "others")   # an item with several PRs shows the first of these that one of them waits for
NO_GROUP = "No cycle or milestone"


def not_fresh(readers, now):
    """A line for each part that lists items and was not read lately, or not with success."""
    read = store.load(store.READS()).get("parts", {})
    for part in readers:
        its = read.get(part.name, {})
        at, error = its.get("read"), its.get("error")
        if error or not at or now - at > items.STALE:
            when = f"are from {time.strftime('%Y-%m-%d %H:%M', time.localtime(at))}" if at else "have never been read"
            yield f"The items of `{part.name}` {when}: {error or 'call software_factory_refresh, then run this again'}"


def not_asked(readers, pr):
    """The `key` patterns of the parts that were not read since this PR was opened: a read asks about its words."""
    read, opened = store.load(store.READS()).get("parts", {}), datetime.fromisoformat(pr["createdAt"]).timestamp()
    return [part.toml["read"]["key"] for part in readers if (read.get(part.name, {}).get("read") or 0) < opened]


def at_work(now, known, repos):
    """({item or PR: who has the claim on it}, {(repo, branch): the session on it}, why nobody can say, or "")."""
    try:
        claims = sidebar.claims(now, known, repos).items()
        return {name: claim["holder"] for name, claim in claims if claim["alive"]}, tools.branches(now), ""
    except ship.Fail as e:
        return {}, {}, f"{e}"


def held(paused, targets, who, action, now):
    """(who, action), or what the first pause of one of `targets` makes of it."""
    pause = next((paused[name] for name in targets if name in paused), None)
    if not pause:
        return who, action
    if pause["until"] > now:
        note = f": {pause['note']}" if pause["note"] else ""
        return "", f"paused until {pauses.ends(pause['until'])}{note}"
    return "you", f"paused ended {pauses.ends(pause['until'])}: resume, extend or clear"


def by_rank(key, ticket):
    """Urgent first, then by due date, then in the order of the keys, EX-9 before EX-10."""
    number = [int(part) if part.isdigit() else part for part in re.split(r"(\d+)", key)]
    return ticket["priority"] or 5, ticket["due"] or "9999", number


def heading(group):
    """(where it stands among the others, its text) for an item's group."""
    if not group:
        return (3,), NO_GROUP
    when, ends = group.get("when"), group.get("ends") or ""
    text = {"now": "Now: ", "next": "Next: "}.get(when, "") + group["name"] + (f", ends {ends}" if ends else "")
    return ({"now": 0, "next": 1}.get(when, 2), ends, text), text


def holds(known, repos):
    """{item or PR: what the board says of it} for each that the user holds in their Focus order."""
    return {ref: "its line in user.md can't be read" if one["wrong"] else "on hold: say go"
            for one in sidebar.focus_order(store.user(), known, repos) if one["hold"] for ref in one["refs"]}


def step(ticket, linked, needs):
    """(who, what comes next) for an item. `linked`: its PRs; `needs`: what still has to land first."""
    if linked:
        said = [f"{pr['ref']}: {pr['action']}" if linked[1:] else pr["action"] for pr in linked]
        return next((who for who in WHO if any(pr["who"] == who for pr in linked)), ""), "; ".join(said)
    if ticket["state"] == "landed":
        return "agent", items.closing(ticket)
    if ticket["state"] == "started":
        # Its PR, if one is open, does not name the item: a worker started here would do the work twice.
        return "you", "in progress, no open PR: link its PR or say where the work is"
    # A picked approach is the user's go to build; before that an item waits on nobody.
    if ticket["picked"]:
        if needs:
            return "others", f"blocked by {', '.join(needs)}"
        why = sidebar.only_on_a_go(ticket)
        return ("you", why) if why else ("agent", "ready to build")
    return ("you", "groomed: pick an approach") if ticket["groomed"] else ("", "not started")


def blockers(ticket, tickets, linked):
    """What still has to land first, each with its state where that is known. `linked`: its PRs."""
    states = {need["key"]: need["state"] for need in ticket["needs"] if need["state"] != "unknown"}
    for key in items.still_needs(ticket, bool(linked)):
        state = tickets[key]["status"] if key in tickets else states.get(key)
        yield f"{key} ({state})" if state else key


def table(head, lines):
    rows = (f"| {' | '.join(line)} |" for line in lines)
    return "\n".join([f"| {' | '.join(head)} |", "|---" * len(head) + "|", *rows])


def text(now):
    """The whole board as Markdown. Raises ship.Fail."""
    setup, state = settings.load(), items.read() or items.BEFORE
    known = items.known(state)
    tickets = {key: t for key, t in state["tickets"].items() if not items.finished(t)}
    readers = parts.giving(setup, "items")
    prs = my_prs.search(setup)
    repos = {pr["repo"] for pr in prs}
    claims, on_branch, nobody_knows = at_work(now, known, repos)
    on_hold = holds({**known, **{pr["ref"]: pr for pr in prs}}, repos)
    paused = pauses.load(known, repos, [pr["url"] for pr in prs])

    def on(linked, key=""):
        """' · <session>' for the one at work on this item or these PRs, or ''."""
        found = [claims.get(name) for name in (key, *(pr["ref"] for pr in linked),
                                               *(ask for pr in linked for ask in names.asks(pr["headRefName"])))]
        found += [on_branch.get((pr["repo"].lower(), pr["headRefName"])) for pr in linked]
        return next((f" · {session}" for session in found if session), "")

    def turn(targets, who, action, nobody_is_on_it=False):
        """(who, action) after what the user said of the item or its PRs: a hold, then a pause."""
        said = next((on_hold[name] for name in targets if name in on_hold), None)
        if said and (who == "agent" or nobody_is_on_it):
            who, action = "you", said
        return held(paused, targets, who, action, now)

    of_item, without = {}, []
    for pr in prs:
        if sets.hidden(pr, setup):
            continue
        pr["who"], pr["action"], *_ = my_prs.next_action(pr, facts.of(pr["repo"], setup, pr["marker"]))
        if sets.left_alone(pr, setup):
            pr["who"], pr["action"] = "", f"left alone, as your settings say ({pr['action']})"
        its = names.tied(pr, tickets)
        for key in its:
            of_item.setdefault(key, []).append(pr)
        if not its:
            without.append(pr)

    counts, groups = Counter(), {}
    shown = {key: t for key, t in tickets.items()
             if key in of_item or t["mine"] is not False and setup.lists(t["repo"])}
    for key, t in sorted(shown.items(), key=lambda item: by_rank(*item)):
        linked = of_item.get(key, [])
        needs = [*blockers(t, tickets, linked)]
        who, action = step(t, linked, needs)
        stops = [*needs, *(["your input"] if t["needs_input"] else [])]
        if t["needs_input"]:
            who = "you"
        elif stops and who != "agent":
            who = "others"
        who, action = turn([key, *(pr["ref"] for pr in linked)], who, action, nobody_is_on_it=not linked)
        counts[who] += 1
        behind = " → mark it as started" if linked and t["state"] == "open" else ""
        groups.setdefault(heading(t["group"]), []).append([
            f"[{key}]({t['url']}) {cell(t['title'][:50])}{' (unassigned)' if t['mine'] is None else ''}",
            f"{cell(t['status'])}{behind}", {0: "", 1: "Urgent", 2: "High", 3: "Medium", 4: "Low"}[t["priority"]],
            t["due"] or "", ", ".join(f"[{pr['ref']}]({pr['url']}) {ready(pr)}" for pr in linked), cell(action),
            f"{who}{on(linked, key)}", cell(", ".join(stops))])

    mistakes = [f"- {m.text}" for m in parts.mistakes(setup)]
    blocks = [said] if (said := pauses.everything()) else []
    blocks += ["\n".join(["Mistakes in your settings:", *mistakes])] if mistakes else []
    blocks += [*not_fresh(readers, now), *filter(None, [nobody_knows])]
    blocks += [f"Set {one['key']}: {one['what']}" for one in (sidebar.current(now)["sets"] if asked.live() else ())]
    head = ("Item", "Status", "Priority", "Due", "PRs", "Next", "Who", "Waits for")
    for (_, title), lines in sorted(groups.items()):
        blocks += [f"## {title}", table(head, lines)]
    if without:
        lines = []
        for pr in without:
            who, action = turn([pr["ref"]], pr["who"], pr["action"])
            lines.append([f"[{pr['ref']}]({pr['url']}) {cell(pr['title'][:60])}", ready(pr), cell(action),
                          f"{who}{on([pr])}"])
        blocks += ["## PRs without an item", table(("PR", "State", "Next", "Who"), lines)]
        named = dict.fromkeys(key for pr in without for key in names.could_tie(pr, not_asked(readers, pr))
                              if key not in known)
        if named:
            blocks.append(f"Named there, but listed by no tracker: {', '.join(named)}. If one is an item, call "
                          "software_factory_refresh, then run this again.")
    blocks.append(f"{len(shown)} items: {counts['agent']} for an agent, {counts['you']} for you, {counts['others']} "
                  f"waiting on others, {counts['']} not started, paused or left alone; "
                  f"{len(without)} PRs without an item")
    return "\n\n".join(blocks)


def ready(pr):
    return "draft" if pr["isDraft"] else "ready"


def main(argv):
    argparse.ArgumentParser(prog="software-factory board", description=__doc__,
                            formatter_class=argparse.RawDescriptionHelpFormatter).parse_args(argv)
    print(text(time.time()))
