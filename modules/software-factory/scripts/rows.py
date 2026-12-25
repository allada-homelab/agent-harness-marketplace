"""The list the user reads: which section each open pull request stands in, its number, what to know about it, and the
saved copy that `software-factory yes` answers.

`build` adds to each PR what the saved copy needs: `sha`, `base`, `draft`, `deploys` (what its merge changes that runs),
`brings`, `at_work`, `aside` (paused, or on the user's hold), `no_review`, and `ok`: it may go when the user says "the
green ones"."""
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import NamedTuple

import facts
import my_prs
import names
import parts
import pauses
import sets
import ship
import store
import tools
from lines import asked, before, code, runs_first
from settings import fits, state

SECTIONS = {
    "merge": "Merge on your yes",
    "drafts": "Finished drafts for you to read",
    "you": "Needs something else from you",
    "fix": "To fix",
    "waits": "Waiting for checks or people",
    "left": "Left alone (not yours to work on, land one by naming it)",
    "owed": "Still to do after a merge",
}
SAVED = ("url", "ref", "sha", "base", "deploys", "brings", "draft", "approval", "at_work", "aside", "no_review", "asks",
         "holds", "then", "ok")
SAVED_OWED = ("url", "ref", "step")
WEEK = 7 * 24 * 3600
KEEP = 50


class Row(NamedTuple):
    n: int
    section: str
    prs: list[dict]


class Rows(list):
    """The rows, and how many more PRs are only counted: `old` without a push for a week, `hidden` by the settings."""
    old = 0
    hidden = 0


def section_of(action):
    if action.who == "agent":
        return "fix"
    if action.who == "others":
        return "waits"
    return {"merge": "merge", "draft": "drafts"}.get(action.step, "you")


def short(words):
    return words if len(words) <= 70 else f"{words[:69]}…"


def deploys(pr, folders):
    """What a merge of this PR changes that runs. Files that could not be read count as every folder."""
    # A repo may say it in a whole sentence.
    return list(dict.fromkeys(short(what) for folder, what in folders.items()
                              if pr["paths"] is None or any(path.startswith(folder) for path in pr["paths"])))


def marks(pr):
    """What the user should know about a PR before a yes."""
    found = ["a draft"] if pr["draft"] and not pr["finished"] else []
    if pr["asks"]:
        found.append(asked(pr["asks"]))
    if pr["deploys"]:
        found.append(f"DEPLOYS: {' and '.join(pr['deploys'])}")
    if pr["brings"]:
        found.append(f"brings {', '.join(pr['brings'])}")
    found += [f"lands after {ref}" for ref in before(pr)]
    if first := runs_first(pr):
        found.append(first)
    if not pr["onto"] and pr["baseRefName"] != pr["default"]:
        found.append(f'aims at branch "{pr["baseRefName"]}", not {pr["default"]}')
    if not ship.contexts(pr)["nodes"]:
        found.append("no checks")
    if pr["no_review"]:
        found.append("no review")
    if pr["wrong"]:
        found.append("your settings have a mistake about its repo")
    found += filter(None, (pr["at_work"], pr["aside"]))
    found += [f"after its merge: {code(step)}" for step in pr["then"]]
    if pr["approval"]:
        found.append(f"first read {'; '.join(pr['approval'])}")
    return found


def look(pr, prs, settings, at_work, aside):
    """A copy of the PR with its section and all the list says about it but `ok`, which depends on the other rows.
    `at_work` and `aside`: what sets.busy and pauses.set_aside say of it."""
    its = facts.of(pr["repo"], settings, pr["marker"])
    action = my_prs.next_action(pr, its)
    would = section_of(action)
    section = "left" if sets.left_alone(pr, settings) else would
    say = [] if section in ("merge", "drafts") else [action.action]   # for these two the heading says it
    pr = {**pr, "section": section, "say": say, "could_merge": would == "merge",
          "finished": would == "drafts",
          "wrong": bool(its["wrong"]) or any(m.repos and fits(pr["repo"], m.repos) for m in settings.mistakes),
          "sha": pr["headRefOid"], "base": pr["baseRefName"], "draft": pr["isDraft"], "deploys": deploys(pr, its["deploys"]),
          "brings": sets.brings(pr, prs), "at_work": at_work,
          "aside": "; ".join(why for why, _ in aside), "no_review": tools.no_review(pr, its)}
    return {**pr, "marks": marks(pr)}


def left_with(pr, left):
    """Why the main session did not land this commit, though the user's words cover it (alone.py), if it noted that."""
    one = left.get(pr["url"], {})
    return [f"why it did not land by itself: {one['why']}"] if one.get("sha") == pr["headRefOid"] else []


def in_order(shared):
    """Rows (lists of PRs): those without marks first, then by repo and number, each after those that land before it."""
    def place(prs):
        return any(pr["marks"] for pr in prs), prs[0]["ref"].partition("#")[0].lower(), prs[0]["number"]
    left = sorted(shared, key=place)
    done = []
    while left:
        row_of = {pr["ref"]: prs for prs in left for pr in prs}
        free = [prs for prs in left
                if all(row_of.get(other, prs) is prs for pr in prs for other in (*pr["brings"], *before(pr)))]
        # None is free when each brings the other: then the first one goes first.
        done.append((free or left)[0])
        left.remove(done[-1])
    return done


def build(prs, settings, open_sessions, now, old=False, owed=()):
    """The rows of `prs`, numbered through all sections. `old`: also those not pushed for a week. `owed`: the merged
    ones with a step to do (owed.py), a row for each step."""
    rows, found = Rows(), {section: [] for section in SECTIONS}
    busy, aside, left = sets.busy(prs, open_sessions, now), pauses.set_aside(prs, now), store.load(store.LEFT())
    shown = [{**pr, "approval": [*pr["approval"], *left_with(pr, left)]} for pr in prs if not sets.hidden(pr, settings)]
    rows.hidden = len(prs) - len(shown)
    with ThreadPoolExecutor() as pool:   # GitHub is asked for the diff of each one that was reviewed
        looked = pool.map(lambda pr: look(pr, prs, settings, busy[pr["url"]], aside.get(pr["url"], ())), shown)
    for pr in looked:
        if pr["section"] != "merge" and not old and now - datetime.fromisoformat(pr["pushed"]).timestamp() > WEEK:
            rows.old += 1
        else:
            found[pr["section"]].append(pr)
    # One that lands after another waits when that one does.
    while stuck := [pr for pr in found["merge"] if not {pr["ref"] for pr in found["merge"]}.issuperset(before(pr))]:
        found["merge"] = [pr for pr in found["merge"] if pr not in stuck]
        found["waits"] += [{**pr, "section": "waits", "say": ["ready, but not the one before it"]} for pr in stuck]
    found["merge"] = sum(in_order([[pr] for pr in found["merge"]]), [])   # for the order inside a shared row
    found["left"].sort(key=lambda pr: not pr["could_merge"])
    on_your_yes = {pr["ref"] for pr in found["merge"]}
    # Said once above the list, not at each PR.
    all_wrong = any(m.repos is None and not m.lands for m in settings.mistakes)

    for section, listed in found.items():
        shared = {}   # PRs of one session share a row
        for pr in listed:
            against = all_wrong or pr["wrong"] or pr["at_work"] or pr["aside"] or pr["no_review"]
            pr["ok"] = section == "merge" and not against and on_your_yes.issuperset(pr["brings"])
            shared.setdefault(pr["session"] or pr["url"], []).append(pr)
        for one in in_order(shared.values()) if section == "merge" else shared.values():
            rows.append(Row(len(rows) + 1, section, one))
    repos = {names.PULL.match(pr["url"])[1] for pr in (*prs, *owed)}
    for pr, step in ((pr, step) for pr in owed for step in pr["then"]):
        rows.append(Row(len(rows) + 1, "owed", [{**pr, "ref": names.ref(pr["url"], repos), "step": step,
                                                 "say": [code(step)], "marks": []}]))
    return rows


def waiting(rows):
    """How many PRs wait only for the user's yes: nobody is at work on them, and the user did not put them aside."""
    return sum(not (pr["at_work"] or pr["aside"]) for row in rows if row.section == "merge" for pr in row.prs)


def count(n, one, many):
    return f"{n} {one if n == 1 else many}"


def cell(words):
    """Words that stay in their cell of a Markdown table."""
    return " ".join(words.split()).replace("|", "\\|")


def table(head, lines):
    """A Markdown table of these lines, each the texts of its cells."""
    rows = (f"| {' | '.join(line)} |" for line in lines)
    return "\n".join([f"| {' | '.join(head)} |", "|---" * len(head) + "|", *rows])


def lines(row):
    """The cells of a row's lines in the table of its section: one line for each PR, all with the row's number. What
    every PR of the row has to say stands in its first line only."""
    said = [list(dict.fromkeys([*pr["say"], *pr["marks"]])) for pr in row.prs]   # a question may be both
    every = [words for words in said[0] if row.prs[1:] and all(words in each for each in said)]
    for i, (pr, words) in enumerate(zip(row.prs, said)):
        own = [each for each in words if each not in every]
        if every and i == 0:
            own.insert(0, f"all {len(row.prs)} of {row.n}: {' · '.join(every)}")
        yield (str(row.n), f"[{pr['ref']}]({pr['url']})", cell(short(pr["title"])),
               f"+{pr['additions']} -{pr['deletions']}", cell(" · ".join(own)))


def text(rows, settings, now):
    """The whole list as Markdown."""
    mistakes = parts.mistakes(settings)
    blocks = [said] if (said := pauses.everything()) else []
    blocks += ["\n".join(["Mistakes in your settings:", *(
        f"- {m.text}{'' if m.repos or m.lands else '. Nothing lands until it is mended'}" for m in mistakes)])
    ] if mistakes else []
    first = [count(rows.old + sum(len(row.prs) for row in rows if row.section != "owed"), "open PR", "open PRs"),
             count(waiting(rows), "waits", "wait") + " only for your yes",
             f"{rows.hidden} hidden by your settings" if rows.hidden else "",
             time.strftime("read %H:%M", time.localtime(now))]
    blocks.append(" · ".join(filter(None, first)))
    if several := next((row.prs for row in rows if row.prs[1:]), None):
        blocks.append("A number that stands at several PRs means all of them, which come from one session. One alone "
                      f"goes by its name, such as {several[0]['ref']}.")
    for section, heading in SECTIONS.items():
        if mine := [row for row in rows if row.section == section]:
            listed = [pr for row in mine for pr in row.prs]
            busy = sum(bool(pr["at_work"]) for pr in listed) if section == "merge" else 0
            blocks.append(f"## {heading}: {len(listed)}{f', {busy} still being worked on' if busy else ''}")
            blocks.append(table(("#", "PR", "What it is", "Size", "To know"),
                                (line for row in mine for line in lines(row))))
    if rows.old:
        blocks.append(f'{count(rows.old, "PR", "PRs")} without a push for a week: say "show the old ones"')
    return "\n\n".join(blocks)


def place():
    """The file of the last list that this session was shown."""
    return state() / "lists" / f"{os.environ.get('CLAUDE_CODE_SESSION_ID', '')}.json"


def save(rows):
    """Saves the list for `yes`, in place of the session's last one. A row of `needs` that asks for no merge has no PRs,
    and what it asks as its section."""
    place().parent.mkdir(parents=True, exist_ok=True)
    place().write_text(json.dumps([{"n": row.n, "section": row.section, "prs": [
        {key: pr[key] for key in (SAVED_OWED if row.section == "owed" else SAVED)} for pr in row.prs]} for row in rows],
        indent=1))
    for old in sorted(place().parent.iterdir(), key=os.path.getmtime)[:-KEEP]:
        old.unlink(missing_ok=True)


def shown():
    """The rows of that list, or None."""
    return json.loads(place().read_text()) if place().exists() else None
