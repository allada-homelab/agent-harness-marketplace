"""What was checked on each pull request (PR), and at which commit: a table with a row for each, and `not shown` where
no record on this computer shows it, never a guess.

  software-factory evidence             each open PR of yours
  software-factory evidence hello#7     this one, also somebody else's: a name or a link, one or more; and what came
                                        back on it, what still runs, and what is to fix

- Dual review: its newest finished run is `at the head`, `code same as the head` (only rebased, or docs and tests
  changed since), or `<n> file(s) changed since`. `not needed` when no code that runs changed.
- /simplify: the newest commit with a line `Simplified:` in its message, which the step `open` asks for, or `not needed`
  for MIN_LINES changed lines or fewer without tests, docs and lock files.
- Local test: the newest results*.md under .local-dev/ in one of the user's clones whose path or text names the PR or
  its item, and the newest of the PR's commits that this file names, or `not needed` when no code that runs changed.
  That is where to look and no result: the file may hold failures, steps that were not run or another PR's runs, so read
  it before saying what was tested.
- Live: the line `Live:` of the PR's text, as its author wrote it: `NOT run` and why, or what was tried for real. It may
  be about an older commit.

Below the table, for a PR that was named, three lists put together what its checks, the user's own review, the review
bots and people say. A finding of the review is to fix until dispositions.md answers it. That file lies in the PR's
worktree: from another folder the findings are listed only as long as the code is what the review read."""
import argparse
import glob
import re
import textwrap
import time
from concurrent.futures import ThreadPoolExecutor
from functools import cache
from pathlib import Path

import facts
import items
import my_prs
import names
import packet
import sets
import settings
import ship
import store
import tools

MIN_LINES = 50   # from more changed lines on, the step `open` asks for /simplify
NONE = "not shown"
NO_CODE = "not needed (no code that runs)"
# A line `Live: …`, or a heading `## Live` with the text on the next lines.
LIVE = re.compile(r"^(?:[ \t>*_-]*Live:[*_]*|#+[ \t]+Live:?)\s*((?!#+ )\S.*)$", re.M)
REMOTE = re.compile(r"^\s*url = .*?([\w.-]+/[\w.-]+?)(?:\.git)?/?$", re.M)
FIELDS = "number,url,title,body,headRefName,headRefOid,commits,files,changedFiles"
COMMENTS = "comments(last:100){nodes{author{login} body url createdAt updatedAt}}"


def all_files(pr):
    """Whether `files` has every file of the PR: gh gives a hundred at most."""
    return len(pr["files"]) == pr["changedFiles"]


def review(pr, code):
    if not code:
        return NO_CODE
    if not (last := tools.review_of(pr)):
        return NONE
    if last["sha"] == pr["headRefOid"]:
        return "at the head"
    changed = f"{len(last['changed'])} file(s) changed since" if last["changed"] else "code same as the head"
    return f"at {last['sha'][:9]}, {changed}"


def place(pr, oid):
    """Where a commit of the PR is: `the head`, or `<sha>, <n> commit(s) before the head`."""
    if oid == pr["headRefOid"]:
        return "the head"
    oids = [c["oid"] for c in pr["commits"]]
    return f"{oid[:9]}, {len(oids) - 1 - oids.index(oid)} commit(s) before the head"


def simplify(pr):
    ran = [c["oid"] for c in pr["commits"] if re.search(r"^Simplified:", c["messageBody"], re.M)]
    if ran:
        return f"ran at {place(pr, ran[-1])}"
    lines = sum(f["additions"] + f["deletions"] for f in pr["files"] if not ship.NOT_COUNTED.search(f["path"]))
    if not all_files(pr):
        return f"{NONE} (at least {lines} lines)"
    return f"{'not needed' if lines <= MIN_LINES else NONE} ({lines} lines)"


@cache
def clones():
    """{folder: the repos it is a clone of, in small letters} for each clone in the places that the settings name."""
    configs = [Path(folder, ".git/config") for place in settings.load().clones for folder in glob.glob(place)]
    return {path.parent.parent: {repo.lower() for repo in REMOTE.findall(path.read_text(errors="replace"))}
            for path in configs if path.is_file()}


@cache
def results():
    """(file, its path below .local-dev, its text, the repos of its clone) of each results file, newest first."""
    own = store.folder().resolve()   # may lie there too
    found = [(path, f"/{path.relative_to(folder / '.local-dev')}", repos) for folder, repos in clones().items()
             for path in folder.glob(".local-dev/**/results*.md") if own not in path.resolve().parents]
    return [(path, where, path.read_text(errors="replace"), repos)
            for path, where, repos in sorted(found, key=lambda one: one[0].stat().st_mtime, reverse=True)]


def names_it(pr):
    """Tells of a results file whether its path or text names the PR or an item of it. In a clone of the PR's own repo
    `PR 7` does too, and a folder `7`; anywhere else, and as `#7` everywhere, a number says nothing."""
    repo, number = names.PULL.match(pr["url"].lower()).groups()
    keys = {key.lower(): {} for key in names.tied(pr, items.known())}
    wanted = {names.ref(pr["url"]).lower(), *keys}
    ends = {re.split("[/#]", name)[-1] for name in wanted}   # each way to write one of them has this in it
    said = rf"(?<!\w)prs?[ -]?#?{number}(?!\d)"

    def fits(_, where, text, repos):
        where, text = where.lower(), text.lower()
        if repo in repos and (re.search(rf"{said}|/{number}(?!\d)", where) or re.search(said, text)):
            return True
        return (any(end in where or end in text for end in ends)
                and not wanted.isdisjoint(names.find(f"{where}\n{text}", keys, [repo])))
    return fits


def local_test(pr, code):
    fits = names_it(pr)
    found = next((one for one in results() if fits(*one)), None)
    if found:
        path, _, text, _ = found
        shas = set(re.findall(r"\b[0-9a-f]{7,40}\b", text))
        known = [oid for oid in [*(c["oid"] for c in pr["commits"]), pr["headRefOid"]]
                 if any(oid.startswith(s) for s in shas)]
        return f"read {path} (names {place(pr, known[-1]) if known else 'no commit of this PR'})"
    if not code:
        return NO_CODE
    repo = names.PULL.match(pr["url"])[1]
    here = any(repo.lower() in repos for repos in clones().values())
    return NONE if here else f"{NONE} (`clones` in your settings leads to no clone of {repo})"


def live(pr):
    said = LIVE.search(pr["body"])
    return textwrap.shorten(said[1], 160, placeholder=" ...").replace("|", "/") if said else NONE


def checks(url):
    """(the PR, {check: what shows that it was done})."""
    pr = ship.read("pr", "view", url, "--json", FIELDS)
    code = not all_files(pr) or any(not ship.NOT_RUN.search(f["path"]) for f in pr["files"])
    return pr, {"dual review": review(pr, code), "/simplify": simplify(pr), "local test": local_test(pr, code),
                "live": live(pr)}


def each(ask, urls):
    """What `ask` gives for each of these PRs, asked side by side."""
    if urls:
        results()   # once, before the threads: each of them would start to read them
    with ThreadPoolExecutor() as pool:
        return list(pool.map(ask, urls))


def silent(bot, pr, comments):
    """Whether a bot that the PR's author called has written nothing since. Some only edit the comment they have."""
    calls = [c["createdAt"] for c in comments if c["author"]["login"] == pr["author"]["login"]
             and "call" in bot and bot["call"] in c["body"]]
    said = [c["updatedAt"] for c in packet.wrote(bot, comments)]
    said += [r["submittedAt"] or "" for r in pr["reviews"] if r["author"]["login"] == bot["by"]]
    return max(said, default="") < max(calls, default="")


def came_back(url):
    """What came back on this PR, what still runs, and what is to fix or to answer, as lines."""
    [pr] = my_prs.reread_alone([url]).values()
    its = facts.of(pr["repo"], settings.load(), pr["marker"])
    found, failed, pending, missing = ship.checks(pr, its)
    logs = {ship.ended(c): c["link"] for c in found}
    back = [f"checks: {sum(c['bucket'] == 'pass' for c in found)} passed, {len(failed)} failed"]
    runs = [*pending, *(f"{name}, which has not started" for name in missing)]
    fix = [" · ".join(filter(None, (f"{name} is red", ship.aside(its, name), logs[name]))) for name in failed]
    if pr["mergeable"] == "CONFLICTING":
        fix.append(f"{my_prs.CONFLICT} {pr['baseRefName']}")

    reviews = tools.runs(pr)
    if last := tools.review_of(pr):
        said = packet.answers(last["folder"])
        unsure = said is None and last["changed"]   # a push may have fixed them, and nothing here says which
        if not unsure:
            fix += [packet.label(finding) for finding in last["open"] if not (said or {}).get(finding["id"])]
        back.append(f"your review of {last['sha'][:9]}, {len(last['open'])} of {len(tools.findings(last['folder']))} "
                    f"findings to act on{', but the code has changed since' if unsure else ''}: "
                    f"{last['folder']}/final.md")
    if reviews and not reviews[-1]["finished"]:
        folder = reviews[-1]["folder"]
        if tools.stopped(reviews[-1], time.time()):
            fix.append(f"your review stopped halfway: `dual-review next {folder}` goes on with it")
        else:
            runs.append(f"your review in {folder}")
    # One that a later push outdated is no gap yet: before the merge my_prs.next_action asks for a new one.
    if not reviews and ship.asks_review(pr, its):
        fix.append(" · ".join(filter(None, ("no review of yours, and this repo asks for one", tools.no_reviewer()))))

    fix += packet.unanswered(pr, its)
    nodes = my_prs.ask_for([url], COMMENTS)[url]["comments"]["nodes"] if its["bots"] else []
    comments = [{**c, "author": c["author"] or my_prs.GHOST} for c in nodes]
    for name, bot in its["bots"].items():
        if silent(bot, pr, comments):
            runs.append(f"{name}, which has written nothing since it was called")
        elif packet.wrote(bot, comments):
            back.append(f"{name}: {packet.last_word(bot, comments)}")
    return [line for title, those in (("Came back", back), ("Still running", runs), ("To fix or to answer", fix))
            for line in (f"{title} ({len(those)}):" if those else f"{title}: nothing", *(f"- {one}" for one in those))]


def link(said):
    """The address of the PR that `said` is or names. A name without its owner must be one that the watcher follows."""
    if pull := names.PULL.match(said):
        return pull[0]
    if row := store.load(store.WATCH()).get(said):
        return row["url"]
    repo, _, number = said.partition("#")
    if "/" in repo and re.fullmatch(names.PULL_NAME, said):
        return f"https://github.com/{repo}/pull/{number}"
    raise ship.Fail(f"{said} is none of your open pull requests: give its link, or its name with the owner, such as "
                    "octocat/hello#7")


def row(url, among):
    pr, found = checks(url)
    return "| " + " | ".join([f"{names.ref(url, among)} {pr['title'][:50].replace('|', '/')}", *found.values()]) + " |"


def main(argv):
    p = argparse.ArgumentParser(prog="software-factory evidence", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("prs", nargs="*", metavar="PR")
    urls = named = [link(said) for said in p.parse_args(argv).prs]
    if not urls:
        setup = settings.load()
        urls = [pr["url"] for pr in my_prs.search(setup) if not sets.hidden(pr, setup)]
    among = [names.PULL.match(url)[1] for url in urls]
    print("\n".join(["| PR | Dual review | /simplify | Local test | Live |", "|---|---|---|---|---|",
                     *each(lambda url: row(url, among), urls)]))
    for url, lines in zip(named, each(came_back, named)):
        print("\n".join(["", names.ref(url, among), *lines]))
