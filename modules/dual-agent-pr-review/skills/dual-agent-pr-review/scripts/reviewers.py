"""Who reviews a PR: goes down the user's list, asks each tool whether it can work here now, and takes the first two. The
third that can work is the reserve: it takes over from one that runs out of quota."""

import argparse
import json
import re
import shlex
import sys
from concurrent.futures import ThreadPoolExecutor

import areas
import settings
from base import SETTINGS, dump, script

CANNOT, NO_ROOM = 1, 2  # what `dual_review.sh ready` ends with, beside 0
IN_PLACE = "ok — "  # how dual_review.sh begins the status of a round that the reserve answered in a side's place
KIN = "one model family, which is weaker evidence than two"


def ready(one, parts=1):
    """(what `dual_review.sh ready` ended with, its one line: what confines the tool, or why it cannot work)."""
    done = script("ready", one["tool"], one["model"], parts, capture_output=True)
    return done.returncode, (done.stdout.strip() or done.stderr.strip()).removeprefix("ERROR: ")


def family(one):
    """The kin of a model: two of one family share their blind spots. A tool that runs the models of several makers tells
    it by the model's name."""
    if one["tool"] in ("claude", "codex"):
        return one["tool"]
    name = re.match("[a-z]*", one["model"].rpartition("/")[2].lower())[0]
    return "codex" if name == "gpt" else name


def same(one, other):
    """True for one model twice. An alias is one word of the full name, and a longer context or a date behind the name
    changes nothing: opus, claude-opus-5-6[1m]."""
    a, b = (re.sub(r"\[.*]$|-20\d{6}\b", "", each["model"]) for each in (one, other))
    return a == b or a in b.split("-") or b in a.split("-")


def twin(one, others):
    """What is said of a reviewer whose model is that of one before it, or None."""
    other = next((other for other in others if same(one, other)), None)
    return other and f"the same model as {other['name']}, and one model twice agrees with itself"


def label(one):
    return f"{one['name']} ({one['model']}{'/' + one['effort'] if one.get('effort') else ''})"


def entries(found, names):
    return [{"name": name, **found["reviewer"][name]} for name in names]


def named(text, found, order):
    """The reviewers that the user named for one review: `opus,codex:gpt-6.1-sol/high`. A tool's name stands for the
    first reviewer that uses it, and those on the list go before those that are only there."""
    chosen = []
    for item in re.split(r"[,\s]+", text.strip()):
        name, model, effort = re.fullmatch(rf"([^:]*)(?::(.*?)(?:/({'|'.join(settings.EFFORTS)}))?)?", item).groups()
        left = [n for names in (order, [n for n in found["reviewer"] if n not in order]) for n in sorted(names, key=lambda n: n != name)]
        taken = [one["name"] for one in chosen]
        name = next((n for n in left if n not in taken and name in (n, found["reviewer"][n]["tool"])), None)
        if not name:
            sys.exit(f"ERROR: {item!r} is no reviewer. There are {', '.join(found['reviewer'])}, and the tools {', '.join(settings.TOOLS)}")
        chosen.append({**entries(found, [name])[0], **({"model": model} if model else {}), **({"effort": effort} if effort else {})})
    return chosen


def spared(one, again, lines):
    """Why a reviewer sits a PR out so that its limit lasts, or None."""
    if again and one.get("first_review_only"):
        return "this PR was reviewed before, and it reads only first reviews"
    if lines < one.get("min_lines", 0):
        return f"{lines} changed lines, and it reads PRs from {one['min_lines']}"
    return None


def pick(found, owner_repo, pr, again, wish):
    """The reviewers of a PR: `sides`, one or two; the `reserve`, or None; and why the others before them on the list were
    `skipped`. Whom the user named comes first, whatever it costs, and stops the review when it cannot work."""
    order, lines = settings.order(found, owner_repo), pr["additions"] + pr["deletions"]
    wanted, parts = named(wish, found, order) if wish else [], areas.parts_for(areas.written_lines(pr))
    names = [one["name"] for one in wanted]
    built_in = found["built_in"] and order is found["order"]
    alone = built_in and names  # nobody chose the others, and the user named these
    every = [*wanted, *entries(found, [name for name in order if name not in names and not alone])]

    def ask(one):
        out = None if one["name"] in names else spared(one, again, lines)
        return (CANNOT, out) if out else ready(one, parts)

    with ThreadPoolExecutor() as pool:  # some tools take many seconds to answer
        answers = [*pool.map(ask, every)]
    chosen, skipped = [], ["the built-in list: there is no list of the user's yet, so only those they named take part"] if alone else []
    for one, (code, said) in zip(every, answers):
        if len(chosen) == 3:
            break
        if again_said := twin(one, chosen):
            code, said = CANNOT, again_said
        if code == 0 or code == NO_ROOM and one["name"] in names:
            chosen.append({**one, "note": said})
        elif one["name"] in names:
            sys.exit(f"ERROR: the user named {one['name']}, which cannot review: {said}")
        else:
            skipped.append(f"{one['name']}: {said}")
    if not chosen:
        sys.exit("\n".join([f"ERROR: nobody on the list can review ({', '.join(found['files']) or 'the built-in one'}):", *(f"- {line}" for line in skipped)]))
    return {"sides": chosen[:2], "reserve": chosen[2] if len(chosen) > 2 else None, "skipped": skipped, "built_in": built_in and not alone}


def of(folder):
    """The reviewers of a run. One from before the list names them in its config.env: Claude and a peer, for which
    Sonnet stood in."""
    path = folder / "reviewers.json"
    if path.exists():
        return json.loads(path.read_text())
    config = {key: "".join(shlex.split(value)) for key, _, value in (line.partition("=") for line in (folder / "config.env").read_text().splitlines())}
    peer = config.get("PEER", "codex")
    sonnet = {"name": "sonnet", **settings.REVIEWERS["sonnet"]}
    return {"sides": [{"name": "claude", "tool": "claude", "model": config["CLAUDE_MODEL"], "effort": config["CLAUDE_EFFORT"]},
                      {"name": peer, "tool": {"sonnet": "claude"}.get(peer, peer), "model": config.get("PEER_MODEL") or config.get("CODEX_MODEL"),
                       "effort": config.get("PEER_EFFORT") or config.get("CODEX_EFFORT"), "first_review_only": peer == "codex"}],
            "reserve": None if peer == "sonnet" else sonnet, "skipped": []}


def read_by(folder, chosen, one):
    """Who read the PR as `one` of the reviewers of a run: itself, or the reserve in its place."""
    status = folder / f"round1/{one['name']}.status"
    return chosen["reserve"] if status.exists() and status.read_text().startswith(IN_PLACE) else one


def told(chosen):
    """Who reviews, and why nobody else does: for the user and for the ledger."""
    text = "reviewers: " + " and ".join(map(label, chosen["sides"]))
    if len(chosen["sides"]) == 1:
        text = f"ONE REVIEWER: {label(chosen['sides'][0])}, because nobody else on the list can take part"
    elif len({*map(family, chosen["sides"])}) == 1:
        text += f", both of {KIN}"
    if chosen["reserve"]:
        text += f"; {label(chosen['reserve'])} takes over from one that runs out of quota"
    built_in = ["there is no list of the user's yet, so the built-in one held"] if chosen.get("built_in") else []
    return "\n".join([text, *(f"not used: {line}" for line in chosen["skipped"]), *built_in])


def check(found, owner_repo):
    """Every reviewer there is, whether it can work on this computer now, and its place on the list."""
    order = settings.order(found, owner_repo)
    every, working = entries(found, dict.fromkeys([*order, *found["reviewer"]])), []
    print(f"settings: {', '.join(found['files']) or 'none yet'}{'; nobody has chosen a list, so this is the built-in one' if found['built_in'] else ''}")
    with ThreadPoolExecutor() as pool:
        for n, (one, (code, said)) in enumerate(zip(every, pool.map(ready, every)), 1):
            rule = [f"only PRs from {one['min_lines']} changed lines"] if one.get("min_lines") else []
            rule += ["only the first review of a PR, whose later rounds go to the reserve"] if one.get("first_review_only") else []
            if n <= len(order) and code == 0:
                rule += filter(None, [twin(one, working)])
                working.append(one)
            print(f"{f'{n}.' if n <= len(order) else 'not on the list:'} {label(one)} · {('ready', 'CANNOT WORK', 'NO ROOM')[code]}: {'; '.join([said, *rule])}")


if __name__ == "__main__":  # for `dual_review.sh prepare`: a PR as `gh pr view` gives it comes in, reviewers.json goes out
    parser = argparse.ArgumentParser()
    parser.add_argument("owner_repo")
    parser.add_argument("--again", action="store_true")
    parser.add_argument("--reviewers", default="")
    args = parser.parse_args()
    print(dump(pick(SETTINGS, args.owner_repo, json.load(sys.stdin), args.again, args.reviewers)))
