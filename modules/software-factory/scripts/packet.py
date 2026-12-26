"""The proof that a draft is finished, for the user's approval, or each thing that is still missing, with what to do
about it. Run it in the worktree of the pull request (PR). It reads git, GitHub, the user's own reviews of the PR, and
what the worker wrote in .local-dev/ship/: `spec.md`, what was agreed, and `dispositions.md`, its answer to each finding
of the last review. It records only for which commit it had nothing to say against the PR: alone.py goes by that."""
import argparse
import re
import subprocess
from pathlib import Path

import facts
import items
import my_prs
import names
import parts
import settings
import ship
import store
import tools

SPEC = Path(".local-dev/ship/spec.md")
ANSWERS = Path(".local-dev/ship/dispositions.md")
# As the dual review prints a diff, whatever the user's git is set to.
GIT = ("git", "-c", "core.attributesFile=/dev/null", "-c", "core.quotePath=true", "-c", "diff.suppressBlankEmpty=false",
       "-c", "diff.orderFile=/dev/null")
DIFF = ("diff", "--no-ext-diff", "--no-textconv", "--no-color", "--submodule=short", "--diff-algorithm=myers", "-M",
        "-U3", "--inter-hunk-context=0", "--src-prefix=a/", "--dst-prefix=b/")


def git(*args):
    p = subprocess.run([*GIT, *args], capture_output=True, encoding="utf-8", errors="replace")
    if p.returncode:
        raise ship.Fail(f'`git {args[0]}` says "{" ".join(p.stderr.split())}"')
    return p.stdout


def is_ancestor(a, b):
    return subprocess.run(["git", "merge-base", "--is-ancestor", a, b], capture_output=True).returncode == 0


def pull_request():
    """The PR of this branch as `my_prs.reread` gives it."""
    try:
        url = ship.read("pr", "view", "--json", "url")["url"]
    except ship.Fail as e:
        if "no pull requests found" not in str(e):
            raise
        raise ship.Fail("this branch has no pull request. Fix: open it as a draft, as the step `open` says") from e
    return my_prs.reread([url])[url]


def here(pr):
    """The newest commit of this folder when it is a clone of the PR's repo and has its branch, else ""."""
    try:
        (head, branch), remotes = git("rev-parse", "HEAD", "--abbrev-ref", "HEAD").split(), git("remote", "-v")
    except ship.Fail:
        return ""
    same = branch == pr["headRefName"] and re.search(rf"[:/]{re.escape(pr['repo'])}(\.git)?\s", remotes, re.I)
    return head if same else ""


def refusal(gate, *args):
    """What this gate refuses for, as a list of one, or of none."""
    try:
        gate(*args)
    except ship.Fail as e:
        return [str(e)]
    return []


# The gates. Each returns its proof, or raises ship.Fail with what is missing and the fix.

def spec():
    if not SPEC.exists():
        raise ship.Fail(f"there is no {SPEC.absolute()}. Fix: save there what was agreed, as the step `build` says")
    criteria, inside = [], False
    for line in SPEC.read_text(encoding="utf-8").splitlines():
        if line.startswith("#"):
            inside = "acceptance criteria" in line.lower()
        elif inside and line.strip():
            criteria.append(re.sub(r"^\s*(?:[-*]|\d+\.)\s+", "", line).replace("|", "\\|"))
    if not criteria:
        raise ship.Fail(f"{SPEC} has no line under a heading `Acceptance criteria`. Fix: add them")
    return criteria


def work():
    """The first line of the spec, which says what the PR is for."""
    return SPEC.read_text(encoding="utf-8").partition("\n")[0].strip()


def ticket(pr):
    m = re.fullmatch(r"(Ticket|Ask): (\S.*)", work())
    if not m:
        raise ship.Fail(f"{SPEC} does not start with `Ticket: <key>`, or `Ask: <the user's words>` for work without an "
                        "item. Fix: write that on its first line")
    if m[1] == "Ask":
        return f"none: the user asked for it, see the first line of {SPEC}"
    key = m[2]
    line = items.known().get(key, {}).get("closes") or names.FINISH[0]
    # A branch or a title ties the two as well, but only a line of the text can say that the merge finishes the item.
    if not names.tied({**pr, "title": "", "headRefName": ""}, {key: {"closes": line}}):
        raise ship.Fail(f"the text of the pull request has no line `{line.replace('{key}', key)}` or `Part of {key}`. "
                        "Fix: add one, alone on its line")
    return f"{key}: first line of {SPEC}, and on a line of the pull request's text"


def draft_pr(pr):
    """One of a set may be out of draft: `land` did that, and then a check that starts only there was red."""
    if pr["state"] != "OPEN":
        raise ship.Fail(f"{pr['url']} is {pr['state'].lower()}: only an open one needs this")
    if pr["mergeable"] == "CONFLICTING":   # GitHub starts no checks on it either
        raise ship.Fail(f"it conflicts with {pr['baseRefName']}. Fix: bring the newest {pr['baseRefName']} in, as the "
                        "step `build` says")
    return "an open draft" if pr["isDraft"] else "open, and out of draft"


def pushed(pr, head):
    if head != pr["headRefOid"]:
        raise ship.Fail(f"this folder is at {head[:12]}, the pull request at {pr['headRefOid'][:12]}. Fix: push, or "
                        "fetch what somebody else pushed")
    return f"{head[:12]} is the newest commit of the pull request"


def ci(pr, its):
    found, failed, pending, missing = ship.checks(pr, its)
    left = [f"{what}: {', '.join(which)}" for what, which in
            (("failed", failed), ("still running", pending), ("has not run", missing)) if which]
    if left:
        label = missing and ship.label_to_start(pr, its)
        start = f" (a draft needs the label `{label}`)" if label else ""
        raise ship.Fail(f"{'; '.join(left)}{start}. Fix: mend what failed, and run this again when every check has "
                        "ended")
    counts = [sum(c["bucket"] == bucket for c in found) for bucket in ("pass", "skipping")]
    return f"{counts[0]} passed, {counts[1]} skipped; left to people: {to_people(found, its) or 'none'}"


def to_people(found, its):
    """Those of these checks that people answer, each with its state."""
    return ", ".join(f"{c['name']} ({c['state'].lower()})" for c in found
                     if c["name"] in its["person_checks"] or c["name"] == its["owed_by"])


def rewritten(run, base, head):
    """The commit that a review read, after a rebase wrote it anew: the first since `base` whose changes are what it
    read, with the lines around them. None when no commit holds that."""
    read = tools.code(tools.read_by(run))
    for commit in git("rev-list", "--reverse", f"{base}..{head}").split():
        if tools.code(git(*DIFF, f"{base}...{commit}")) == read:
            return commit


def held(pr, head):
    """The newest review of what this branch holds, with the commit it `read` by its present name, or None."""
    base, done = f"origin/{pr['baseRefName']}", tools.runs(pr)
    last = next((run for run in reversed(done) if run["finished"]), None)
    for run in reversed(done):
        if read := run["sha"] if is_ancestor(run["sha"], head) else run is last and rewritten(run, base, head):
            return {**run, "read": read}


def answers(folder):
    """{finding: ("fixed", <sha>) or ("declined", <reason>)} from what the worker wrote about the review in `folder`, or
    None when that is about another one: every review numbers its findings from 1 again, so the file starts with the
    folder's name or path. A line that says anything else is no answer."""
    text = ANSWERS.read_text(encoding="utf-8").splitlines() if ANSWERS.exists() else []
    if not text or not text[0].startswith("run:") or Path(text[0][4:].strip()).name != folder.name:
        return None
    found = (re.fullmatch(r"\s*(\S+)\s*\|\s*(?:(fixed) (\S+)|(declined)\s*\|\s*(\S.*?))\s*", line) for line in text[1:])
    return {m[1]: (m[2] or m[4], m[3] or m[5]) for m in found if m}


def settled(run, head):
    """(a line for each finding that still needs an answer, those fixed, those declined). One that the review's judge
    dropped needs none. Without `head`, the newest commit of the PR's worktree, a fix is taken at its word."""
    said, needed = answers(run["folder"]) or {}, {f["id"]: f for f in tools.still_open(run["folder"])}
    left, fixed, declined = [], [], []
    for name, f in {**{f["id"]: f for f in tools.findings(run["folder"])}, **needed}.items():
        how, what = said.get(name, ("", ""))
        if how == "declined":
            declined.append(f"{label(f)}: {what}")
        elif how and (not head or is_ancestor(what, head) and not is_ancestor(what, run["read"])):
            fixed.append((label(f), what))
        elif name in needed:
            left.append(f"{label(f)}: " + (f"{what} is no commit of this branch after the reviewed {run['read'][:12]}"
                                           if how else "no answer yet"))
    return left, fixed, declined


def label(finding):
    """`A-1 (blocking) a.py:3 <title>`, or its id alone when no reviewer's file has it."""
    if "title" not in finding:
        return finding["id"]
    return f"{finding['id']} ({finding['severity']}) {finding['file']}:{finding['line']} {finding['title']}"


def review(pr, its, head):
    """(the proof, the findings declined, those fixed, and the commits after the review that no finding explains)."""
    if not ship.asks_review(pr, its):
        return f'none needed for this change: `review` is "{its["review"]}" for this repo', [], [], []
    if not (run := held(pr, head)):
        why = tools.no_reviewer()
        if why and not tools.runs(pr):
            return f"NOT reviewed, although this repo asks for it: {why}", [], [], []
        raise ship.Fail("no review has read this branch, or a rebase changed the code that one had read. "
                        f"Fix: have it reviewed, as the step `check` says{why and f'. {why}'}")
    folder, read = run["folder"], run["read"]
    if not run["finished"]:
        raise ship.Fail(f"the review in {folder} has not ended. Fix: finish it")

    left, fixed, declined = settled(run, head)
    if left and answers(folder) is None:
        raise ship.Fail(f"{ANSWERS} does not start with `run: {folder.name}`, the last review. "
                        "Fix: answer the findings of that one below this line")
    if left:
        raise ship.Fail(f"{'; '.join(left)}. Fix: write a line for each in {ANSWERS}, `<id> | fixed <sha>` or "
                        f"`<id> | declined | <reason>`; what they found is in {folder}")
    # Without the commits of the base, but with its merges: one can undo code that was reviewed.
    later = git("log", "--format=%H %s", f"{read}..{head}", f"^origin/{pr['baseRefName']}").splitlines()
    unseen = [f"{commit[:12]}{commit[40:]}" for commit in later if not any(commit.startswith(sha) for _, sha in fixed)]
    who = tools.readers(folder)
    proof = (f"{folder} (read {read[:12]} by {' and '.join(who)}{', ONE reviewer only' if len(who) == 1 else ''}): "
             f"{len(fixed)} fixed, {len(declined)} declined")
    return proof, declined, [f"{what} → {sha}" for what, sha in fixed], unseen


def unanswered(pr, its):
    """A line for each open review thread, and each person, that waits for an answer."""
    threads = ship.unanswered(pr["reviewThreads"]["nodes"], pr["author"]["login"])
    return [*(f"no answer in the review thread {url}" for url in threads),
            *(f"no answer to what {who} wrote on the pull request" for who in ship.unanswered_top_level(pr, its))]


def threads(pr, its):
    nodes = pr["reviewThreads"]["nodes"]
    if left := unanswered(pr, its):
        raise ship.Fail(f"{'; '.join(left)}. Fix: answer with `Fixed in <sha>` or `Not acting: <reason>`; what a "
                        "person wrote outside a thread, in a comment that names them with `@`")
    return (f"{sum(not node['isResolved'] for node in nodes)} of {len(nodes)} threads are open, and each has its "
            "answer; so has what people wrote outside them")


def bots(pr, its):
    said = [c["body"] for c in pr["comments"] if c["author"]["login"] == pr["author"]["login"]]
    calls = {name: bot["call"] for name, bot in its["bots"].items() if "call" in bot}
    if left := {name: call for name, call in calls.items() if not any(call in body for body in said)}:
        how = " and ".join(f"`gh pr comment {pr['url']} --body '{call}'`" for call in left.values())
        raise ship.Fail(f"nobody has called {', '.join(left)}. Fix: {how}")
    return f"called: {', '.join(calls) or 'none has to be'}"


def last_word(bot, pr):
    """(when, its link) of what the bot wrote last, ("", "") without a word. Some only edit the one comment they have,
    and some write a review."""
    said = [(c["updatedAt"], c["url"]) for c in pr["comments"]
            if c["author"]["login"] == bot["by"] and c["body"].startswith(bot.get("starts", ""))]
    said += [(r["submittedAt"] or "", r["url"]) for r in pr["reviews"] if r["author"]["login"] == bot["by"]]
    return max(said, default=("", ""))


def main(argv):
    argparse.ArgumentParser(prog="software-factory packet", description=__doc__).parse_args(argv)
    ok, failed = {}, {}

    def gate(name, check, *args):
        try:
            ok[name] = check(*args)
        except ship.Fail as e:
            failed[name] = str(e)

    gate("spec", spec)
    try:
        head = git("rev-parse", "HEAD").strip()
        pr = pull_request()
    except ship.Fail as e:
        failed["draft-pr"] = str(e)
    else:
        mine = settings.load()
        its = facts.of(pr["repo"], mine, pr["marker"])
        if "spec" in ok:   # else the gate before it has said it
            gate("ticket", ticket, pr)
        gate("draft-pr", draft_pr, pr)
        gate("pushed", pushed, pr, head)
        gate("ci", ci, pr, its)
        gate("review", review, pr, its, head)
        gate("threads", threads, pr, its)
        gate("bots", bots, pr, its)
        # What the user's list says beside all that, such as that no check has started yet: the two never disagree.
        if not failed and (left := my_prs.next_action(pr, its)).step not in ("draft", "merge"):
            failed["draft-pr"] = f"it is not finished: {left.action}"
    if failed:
        print("\n".join(f"FAIL {name}: {said}" for name, said in failed.items()))
        return 1

    store.save(store.PACKETS(), {**store.load(store.PACKETS()), pr["url"]: head})
    criteria, (proof, declined, fixed, unseen) = ok["spec"], ok["review"]
    ok |= {"spec": f"{len(criteria)} acceptance criteria in {SPEC}", "review": proof}
    print(f"# Packet: {pr['url']}\n\n{work()}\n\nHead: `{head}`\n\n| Gate | Proof |\n|---|---|")
    print("\n".join(f"| {name} | {said} |" for name, said in ok.items()))
    if wrong := [m.text for m in settings.about(pr["repo"], parts.mistakes(mine))]:
        print("\n## Mistakes in the settings\n\nUntil they are mended, a gate above may have asked for too little.\n\n"
              + "\n".join(f"- {said}" for said in wrong))
    for title, lines in (("Declined findings", declined), ("Fixed findings", fixed),
                         ("Commits after the review that no fix line names", unseen),
                         ("Review bots", [f"{name}: {last_word(bot, pr)[1] or 'no word yet'}"
                                          for name, bot in its["bots"].items()])):
        print(f"\n## {title}\n\n" + ("\n".join(f"- {line}" for line in lines) or "None."))
    print("\n## Acceptance criteria\n\n| Criterion | Proof |\n|---|---|")
    print("\n".join(f"| {criterion} | |" for criterion in criteria))
    return 0
