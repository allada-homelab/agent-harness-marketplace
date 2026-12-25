"""The list the user reads: which section each open pull request stands in, its number, what to know about it, and the
saved copy that `software-factory yes` answers.

`build` adds to each PR what the saved copy needs: `sha`, `base`, `draft`, `deploys` (what its merge changes that runs),
`brings`, `at_work`, `no_review`, and `ok`: it may go when the user says "the green ones"."""
import json
import os
import time
from datetime import datetime
from typing import NamedTuple

import facts
import my_prs
import sets
import ship
from settings import fits, state

SECTIONS = {
    "merge": "Merge on your yes",
    "drafts": "Finished drafts for you to read",
    "you": "Needs something else from you",
    "fix": "To fix",
    "waits": "Waiting for checks or people",
    "left": "Left alone (not yours to work on, land one by naming it)",
}
SAVED = ("url", "ref", "sha", "base", "title", "deploys", "brings", "draft", "at_work", "no_review", "ok")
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
    if action.step.startswith("merge"):
        return "merge"
    return "drafts" if action.step == "draft" else "you"


def short(words):
    return words if len(words) <= 70 else f"{words[:69]}…"


def deploys(pr, folders):
    """What a merge of this PR changes that runs. Files that could not be read count as every folder."""
    # A repo may say it in a whole sentence.
    return list(dict.fromkeys(short(what) for folder, what in folders.items()
                              if pr["paths"] is None or any(path.startswith(folder) for path in pr["paths"])))


def has_checks(pr):
    last = pr["commits"]["nodes"]
    checks = last and last[0]["commit"]["statusCheckRollup"]
    return bool(checks and checks["contexts"]["nodes"])


def marks(pr, note):
    """What the user should know about a PR before a yes. `note` is what an approval said."""
    found = []
    if pr["deploys"]:
        found.append(f"DEPLOYS: {' and '.join(pr['deploys'])}")
    if pr["brings"]:
        found.append(f"brings {', '.join(pr['brings'])}")
    if pr["onto"]:
        found.append(f"lands after {pr['onto']}")
    elif pr["baseRefName"] != pr["default"]:
        found.append(f'aims at branch "{pr["baseRefName"]}", not {pr["default"]}')
    if not has_checks(pr):
        found.append("no checks")
    if pr["no_review"]:
        found.append("no review")
    if pr["wrong"]:
        found.append("your settings have a mistake about its repo")
    return [*found, *filter(None, (pr["at_work"], note))]


def look(pr, prs, settings, open_sessions, now):
    """A copy of the PR with its section and all the list says about it but `ok`, which depends on the other rows."""
    its = facts.of(pr["repo"], settings, pr["marker"])
    action = my_prs.next_action(pr, its)
    would = section_of(action)
    section = "left" if sets.left_alone(pr, settings) else would
    if section in ("merge", "drafts"):
        say = []   # the heading says it
    else:
        # The sentence may end in the note, which is a mark here.
        say = [{"merge": "could merge now", "drafts": "a finished draft"}.get(would)
               or action.action.removesuffix(f"; {action.note}")]
    pr = {**pr, "section": section, "say": say, "could_merge": would == "merge",
          "wrong": bool(its["wrong"]) or any(m.repos and fits(pr["repo"], m.repos) for m in settings.mistakes),
          "sha": pr["headRefOid"], "base": pr["baseRefName"], "draft": pr["isDraft"], "deploys": deploys(pr, its["deploys"]),
          "brings": sets.brings(pr, prs), "at_work": sets.at_work(pr, prs, open_sessions, now),
          "no_review": ship.no_review(pr, its)}
    return {**pr, "marks": marks(pr, action.note)}


def in_order(shared):
    """Rows (lists of PRs): those without marks first, then by repo and number, a stacked one after the one below it."""
    def place(prs):
        return any(pr["marks"] for pr in prs), prs[0]["ref"].partition("#")[0].lower(), prs[0]["number"]
    left = sorted(shared, key=place)
    done = []
    while left:
        row_of = {pr["ref"]: prs for prs in left for pr in prs}
        free = [prs for prs in left
                if all(row_of.get(below, prs) is prs for pr in prs for below in (*pr["brings"], pr["onto"]))]
        # None is free when each brings the other: then the first one goes first.
        done.append((free or left)[0])
        left.remove(done[-1])
    return done


def build(prs, settings, open_sessions, now, old=False):
    """The rows of `prs`, numbered through all sections. `old`: also those not pushed for a week."""
    rows, found = Rows(), {section: [] for section in SECTIONS}
    for pr in prs:
        if sets.hidden(pr, settings):
            rows.hidden += 1
            continue
        pr = look(pr, prs, settings, open_sessions, now)
        if pr["section"] != "merge" and not old and now - datetime.fromisoformat(pr["pushed"]).timestamp() > WEEK:
            rows.old += 1
        else:
            found[pr["section"]].append(pr)
    # A stacked one is merged after the one below it, so it waits when that one does.
    while stuck := [pr for pr in found["merge"] if pr["onto"] and pr["onto"] not in {pr["ref"] for pr in found["merge"]}]:
        found["merge"] = [pr for pr in found["merge"] if pr not in stuck]
        found["waits"] += [{**pr, "section": "waits", "say": ["ready, but not the one below it"]} for pr in stuck]
    found["merge"] = sum(in_order([[pr] for pr in found["merge"]]), [])   # for the order inside a shared row
    found["left"].sort(key=lambda pr: not pr["could_merge"])
    on_your_yes = {pr["ref"] for pr in found["merge"]}
    all_wrong = any(m.repos is None for m in settings.mistakes)   # said once above the list, not at each PR

    for section, listed in found.items():
        shared = {}   # PRs of one session share a row
        for pr in listed:
            pr["ok"] = (section == "merge" and not (all_wrong or pr["wrong"] or pr["at_work"] or pr["no_review"])
                        and on_your_yes.issuperset(pr["brings"]))
            shared.setdefault(pr["session"] or pr["url"], []).append(pr)
        for one in in_order(shared.values()) if section == "merge" else shared.values():
            rows.append(Row(len(rows) + 1, section, one))
    return rows


def waiting(rows):
    """How many PRs wait only for the user's yes: nobody is at work on them any more."""
    return sum(not pr["at_work"] for row in rows if row.section == "merge" for pr in row.prs)


def count(n, one, many):
    return f"{n} {one if n == 1 else many}"


def cell(words):
    """Words that stay in their cell of a Markdown table."""
    return " ".join(words.split()).replace("|", "\\|")


def lines(row):
    """A row as lines of its section's table: one for each PR, all with the row's number. What every PR of the row has
    to say stands in its first line only."""
    said = [[*pr["say"], *pr["marks"]] for pr in row.prs]
    every = [words for words in said[0] if row.prs[1:] and all(words in each for each in said)]
    for i, (pr, words) in enumerate(zip(row.prs, said)):
        own = [each for each in words if each not in every]
        if every and i == 0:
            own.insert(0, f"all {len(row.prs)} of {row.n}: {' · '.join(every)}")
        yield (f"| {row.n} | [{pr['ref']}]({pr['url']}) | {cell(short(pr['title']))} | +{pr['added']} -{pr['deleted']} "
               f"| {cell(' · '.join(own))} |")


def text(rows, settings, now):
    """The whole list as Markdown."""
    mistakes = [*settings.mistakes, *facts.mistakes(settings)]
    blocks = ["\n".join(["Mistakes in your settings:", *(
        f"- {m.text}{'' if m.repos else '. Nothing lands until it is mended'}" for m in mistakes)])] if mistakes else []
    ready = waiting(rows)
    first = [count(rows.old + sum(len(row.prs) for row in rows), "open PR", "open PRs"),
             count(ready, "waits", "wait") + " only for your yes",
             f"{rows.hidden} hidden by your settings" if rows.hidden else "",
             time.strftime("read %H:%M", time.localtime(now))]
    blocks.append(" · ".join(filter(None, first)))
    for section, heading in SECTIONS.items():
        if mine := [row for row in rows if row.section == section]:
            many = sum(len(row.prs) for row in mine)
            busy = f", {many - ready} still being worked on" if section == "merge" and many > ready else ""
            blocks.append(f"## {heading}: {many}{busy}")
            blocks.append("\n".join(["| # | PR | What it is | Size | To know |", "|---|---|---|---|---|",
                                     *(line for row in mine for line in lines(row))]))
    if rows.old:
        blocks.append(f'{count(rows.old, "PR", "PRs")} without a push for a week: say "show the old ones"')
    return "\n\n".join(blocks)


def folder():
    return state() / "lists"


def numbers():
    """The numbers of the saved lists, newest first."""
    return sorted((int(path.stem) for path in folder().glob("*.json")), reverse=True)


def save(rows, group, now):
    """Saves the list for `yes` and returns its number."""
    folder().mkdir(parents=True, exist_ok=True)
    kept = numbers()
    number = kept[0] + 1 if kept else 1
    said = {"at": now, "session": os.environ.get("CLAUDE_CODE_SESSION_ID", ""), "group": group,
            "rows": [{"n": row.n, "section": row.section, "prs": [{key: pr[key] for key in SAVED} for pr in row.prs]}
                     for row in rows]}
    while True:
        try:
            # "x": two sessions may save at the same time, and neither may take the other's list.
            with open(folder() / f"{number}.json", "x") as f:
                f.write(json.dumps({"list": number, **said}, indent=1))
            break
        except FileExistsError:
            number += 1
    for old in numbers()[KEEP:]:
        (folder() / f"{old}.json").unlink(missing_ok=True)
    return number


def shown(session):
    """The last list saved in that session, or None."""
    lists = (json.loads((folder() / f"{number}.json").read_text()) for number in numbers())
    return next((found for found in lists if found["session"] == session), None)
