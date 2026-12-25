"""The end of a reply, to paste as it is printed: `### Needs you now (<n>)` holds only what waits for the user, numbered
so that they can answer by number. First what holds up a finished pull request (PR): to merge, to deploy, to approve, a
question about it. Then every other ask, and each teammate's PR whose drafted review is theirs to send. Last the offer
to groom the backlog. These are the sidebar's `ready` and `asks`, and sidebar.py says how each kind is ordered.

- Every item and PR stands there with what it is in words, also one that an ask only mentions.
- The numbers of its merges answer to `software-factory yes`, as those of `software-factory list` do: at the commit that
  stood there. Any other number is refused there with what its row asks.
- A PR of the user's that waits for them, or that is no draft any more, has a line `proof:`, the checks of
  `software-factory evidence`. When GitHub does not answer for one, that line says so and the list goes on.
- A line `FIX FIRST:`, on standard error, is what the main session has to put right before the list counts. It is never
  in the list: a watcher that stopped, a line of user.md that can't be read, items that were read long ago, and a line
  of "Waiting on you" that the sidebar does not show."""
import argparse
import re
import sys
import textwrap
import time
from datetime import datetime

import evidence
import items
import live
import my_prs
import names
import pauses
import rows
import sets
import settings
import ship
import sidebar
import store

NOTE = re.compile(r"\s*\([^()]*\d{4}-\d\d-\d\d[^()]*\)")   # the main session's own dated note in a line of user.md
# The keys of the sidebar's rows about the factory itself, and what the main session does about each.
OURS = {"PR watcher": "start it", "user.md": "mend it"}


def meanings(view, order, prs):
    """{item or PR: what it is}: an item's words in the user's order when it has a line of its own there, else its
    title; a PR's title, under each name that the sidebar's rows have for it. `prs`: {link: a record with its
    `title`}."""
    said = {key: ticket["title"] for key, ticket in items.known().items() if ticket}
    for one in order:
        for name in one["refs"]:
            if one["title"] and (len(one["refs"]) == 1 or name not in said):
                said[name] = NOTE.sub("", one["title"])
    return said | {name: sidebar.short(prs[url]["title"]) for name, url in view["links"].items() if url in prs}


def worded(text, said, repos, told=()):
    """`text` with what each item or PR is after its first mention, but for those in `told` and for links."""
    out, at, told = "", 0, {*told}
    for start, end, name in names.mentions(text, said, repos):
        if name in said and name not in told and not text.startswith("http", start):
            out += f"{text[at:end]} ({textwrap.shorten(said[name], 60, placeholder=' ...')})"
            at = end
            told.add(name)
    return out + text[at:]


def line(row, said, repos):
    """A row of the sidebar as one line: what it is, what is owed, since when, its link."""
    key, age = row["key"], row["age"]
    its = names.find(key, said, repos)
    what = worded(key, said, repos) if its[1:] else f"{key} {said.get(key) or NOTE.sub('', row['title'])}".strip()
    choices = ", ".join(choice["label"] for choice in row.get("choices", ()))
    owed = sidebar.joined(row["what"], choices and f"[{choices}]", row.get("blocked"))
    return sidebar.joined(what, worded(owed, said, repos, its), row.get("meta"), row.get("who"), row["why"],
                          age and f"{'since' if '-' in age else 'for'} {age}", row["url"])


def proof(url):
    try:
        return "proof: " + " · ".join(f"{name}: {found}" for name, found in evidence.checks(url)[1].items())
    except ship.Fail as e:
        return f"proof: not read: {e}"


def to_send(row):
    """A teammate's PR whose drafted review waits for the user, as an ask."""
    how = "has comments: approve, comment, changes or skip" if row.get("drafted") else "found nothing: approve or skip"
    return {**row, "what": f"{row['what']}: your drafted review {how}"}


def merged_today(prs, repos, now):
    """The rows of live.py's `prs` that merged today, each with whether it runs."""
    today = datetime.fromtimestamp(now).date()
    return [sidebar.row(key=names.ref(url, repos), title=sidebar.short(pr["title"]), url=url, what=live.words(pr))
            for url, pr in prs.items() if datetime.fromisoformat(pr["merged"]).astimezone().date() == today]


def others(view, merged):
    """[(heading, rows)] of the user's open work that does not wait for them, and what merged today."""
    return [("Sets", view["sets"]), ("Moving", [*view["agents"], *view["stalled"]]),
            ("Waiting on others", view["waiting"]), ("In your hands", view["yours"]),
            ("Not started", [r for r in view["next"] if not r["what"].startswith("your turn: ")]),   # in `asks` too
            ("Set aside", [sidebar.row(what=NOTE.sub("", fold["label"])) for fold in view["folds"]]),
            ("Merged today, in repos with a live check", merged)]


def fix_first(view, asks, lines, paused):
    """What the main session has to put right before the list counts. `lines`: those of "Waiting on you"; `paused`: the
    names of what is."""
    yield from (f"{r['key']}: {r['what']}: {OURS[r['key']]}, then run this again" for r in asks if r["key"] in OURS)
    if view.get("tagsNote"):
        yield "some items were not read for two hours: call software_factory_refresh, then run this again"
    shown = {r["what"] for r in asks}
    for refs, r, _, named in lines:
        if r["what"] not in shown and not paused & {*refs, *named}:
            yield (f'not in the list, because its pull request has a row of its own or is closed: "{r["key"]} '
                   f'{r["what"]}". Take that line out of user.md; when they still owe an answer, start it with words '
                   "and name no pull request")


def keep(asks, ready, mine, now):
    """Saves for `software-factory yes` which PR to merge stands at which number, and at which commit, and what each
    other row asks, such as a question about a PR that could merge. `ready`: the rows that ask for a merge or a look.
    With none to merge there is nothing that a yes could land, so GitHub is not asked."""
    merges = {n: mine[r["key"]]["url"] for n, r in enumerate(asks, 1)
              if r in ready and mine.get(r["key"], {}).get("step") == "merge"}
    found = []
    if merges:
        its = settings.load()
        try:
            found = rows.build(my_prs.search(its), its, sets.sessions(), now, old=True)
        except ship.Fail:   # the line `proof:` says so, and `yes` refuses the numbers
            pass
    # A step for after the merge does not stand in this list, so a yes to a number of it says nothing about one.
    numbers = {url: n for n, url in merges.items()}
    rows.save([*(rows.Row(numbers[pr["url"]], row.section, [{**pr, "then": []}])
                 for row in found for pr in row.prs if pr["url"] in numbers),
               *(rows.Row(n, r["what"], []) for n, r in enumerate(asks, 1) if n not in merges)])


def main(argv):
    p = argparse.ArgumentParser(prog="software-factory needs", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--all", action="store_true", help="above it the rest of the user's open work, by its state")
    everything, now = p.parse_args(argv).all, time.time()
    view, text = sidebar.current(now), store.user()
    mine, merged = store.load(store.WATCH()), store.load(store.LIVE()).get("prs", {})
    known, repos = {**items.known(), **mine}, live.listed(merged)
    said = meanings(view, sidebar.focus_order(text, known, repos),
                    {**store.load(store.REVIEWS()).get("prs", {}), **merged, **{pr["url"]: pr for pr in mine.values()}})

    def show(heading, rows, numbered=False):
        prs = [mine.get(r["key"]) for r in rows]
        urls = [pr["url"] for pr in prs if pr and sidebar.is_finished(pr)]
        proofs = dict(zip(urls, evidence.each(proof, urls)))
        print(f"### {heading} ({len(rows)})")
        for n, (r, pr) in enumerate(zip(rows, prs), 1):
            print(f"{n}." if numbered else "-", line(r, said, repos))
            if pr and pr["url"] in proofs:
                print(f"   {proofs[pr['url']]}")

    asks = [*view["ready"], *view["asks"]]
    paused = pauses.active(pauses.load(known, repos, [pr["url"] for pr in mine.values()]), now)
    for what in fix_first(view, asks, sidebar.listed(text, "Waiting on you", now, known, repos), paused):
        print(f"FIX FIRST: {what}", file=sys.stderr)
    asks = [r for r in asks if r["key"] not in OURS]
    asks += [to_send(r) for r in view.get("reviews", ()) if r.get("drafted") or r.get("approvable")]
    asks.sort(key=lambda r: r["what"].startswith(sidebar.GROOM))
    if asks:   # without a number of its own, those of the last list still count
        keep(asks, view["ready"], mine, now)
    if view["paused"]:
        print(f"{view['paused']}\n")
    for heading, those in others(view, merged_today(merged, repos, now)) if everything else ():
        if those:
            show(heading, those)
            print()
    if asks:
        show("Needs you now", asks, numbered=True)
    else:
        print("### Needs you now: nothing")
