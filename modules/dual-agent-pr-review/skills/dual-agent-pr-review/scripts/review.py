"""dual-review: runs a dual review of a pull request and stops only where a judgment is needed.

The judge, the agent that calls this, writes two small files in the run folder: pairs.json (which
findings are the same) and decisions.json (what becomes of each). The rest happens here: who argues
what, the prompts, the rounds, the ledger, and the draft with its checks. dual_review.sh still
starts the reviewers and keeps them locked in.

Every step is found from the files of the run folder, so another session can go on with a run."""

import argparse
import json
import re
import shlex
import signal
import subprocess
import sys
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

import areas
import docket
import drafts
import reviewers
import settings
from base import RUNS, SCRIPT, SETTINGS, dump, gh, script, start_time, stop

SKILL = Path(__file__).resolve().parents[1]
SCHEMAS = {"round1": "findings", "comments_round": "comment-verdicts", "round2": "verdicts", "round3": "verdicts"}
# What the judge writes for a finding that goes on the PR, worst first, and the label it gets there.
LABELS = {"blocking": "Blocking", "unresolved": "Open question", "needs-check": "Non-blocking", "non-blocking": "Non-blocking"}
EMPTY = ": out of quota: "  # in the status of a side whose account is empty, as dual_review.sh writes it


def me():
    return gh("api", "user", "--jq", ".login").strip()


class Run:
    def __init__(self, name):
        self.dir = RUNS / name
        if not (self.dir / "config.env").is_file():
            stop(f"{self.dir} is not a run folder; `dual-review runs --open` lists the unfinished runs")
        self.pr = json.loads((self.dir / "pr.json").read_text())
        # config.env quotes its values for bash, so bash reads them.
        read = 'source "$1"; printf "%s\\0" "$SRC_REPO" "$OWNER_REPO" "$PR_NUM" "$PRIOR_RUN" "$WORKTREE"'
        values = subprocess.run(["bash", "-c", read, "_", str(self.dir / "config.env")], capture_output=True, text=True, check=True)
        self.repo, self.owner_repo, self.number, self.prior, self.worktree, _ = values.stdout.split("\0")
        self.reviewers = reviewers.of(self.dir)
        self.sides = [one["name"] for one in self.reviewers["sides"]]

    @property
    def dropped(self):
        """{name, why} of a reviewer that the run goes on without, or None. What it said before still counts."""
        old = (self.dir / "single-reviewer").exists()  # how a run from before the list says it
        return {"name": self.sides[1], "why": "the user chose so"} if old else self.read("dropped.json")

    @property
    def able(self):
        return [side for side in self.sides if side != (self.dropped or {}).get("name")]

    def drop(self, side, why):
        if len(self.able) < 2 or side not in self.able:
            stop(f"{side} is not one of two reviewers that are at work: {' and '.join(self.able)}")
        (self.dir / "dropped.json").write_text(dump({"name": side, "why": why}))
        print(f"going on without {side}: {why}", flush=True)

    def prefix(self, side):
        """What the ids of a side's findings begin with. The other side sees them, and they don't say which model it is."""
        return "AB"[self.sides.index(side)] + "-"

    def read(self, name):
        """A JSON file of the run folder, or None when it is not there."""
        path = self.dir / name
        try:
            return json.loads(path.read_text()) if path.exists() else None
        except ValueError as error:
            stop(f"{path} is not JSON: {error}")

    def status(self, name, side):
        path = self.dir / name / f"{side}.status"
        return path.read_text().strip() if path.exists() else ""

    def answer(self, name, side):
        """A side's answer to a round, or None when it has no good one."""
        return self.read(f"{name}/{side}.json") if self.status(name, side).startswith("ok") else None

    def stood_in(self, name, side):
        """True when the reserve answered this round in a side's place."""
        return self.status(name, side).startswith(reviewers.IN_PLACE)

    def only_stood_in(self, side):
        """True when the reserve found all that a side raised. Of a big PR it may have read some parts only."""
        return all(self.stood_in(part, side) for part in self.read("areas.json") or ["round1"])

    def who(self):
        """Who reviews, and what became of that, as lines for the user and the ledger."""
        reserve = [f"{name}: {side} {self.status(name, side)}" for name in SCHEMAS for side in self.sides if self.stood_in(name, side)]
        gone = self.dropped
        answered = [name for name in SCHEMAS if gone and self.answer(name, gone["name"])]
        return [reviewers.told(self.reviewers), *reserve,
                *([f"WITHOUT {gone['name']}: {gone['why']}. It answered {', '.join(answered) or 'nothing'}."] if gone else [])]

    @property
    def readers(self):
        """The sides that read the PR."""
        return [side for side in self.sides if self.answer("round1", side)]

    def findings(self):
        return {side: (self.answer("round1", side) or {}).get("findings", []) for side in self.sides}

    def comments(self):
        """The PR's comments to judge: on a re-review the settled ones too, since they hold the author's answers."""
        return self.read("comments.json" if self.prior else "comments.live.json") or []

    def rows(self, heard=3):
        """The findings as rows, with every answer up to and including round `heard`."""
        findings, pairs = self.findings(), self.read("pairs.json") or {}
        same, carried = pairs.get("same", []), pairs.get("carried", [])
        known, paired = {f["id"] for side in findings.values() for f in side}, [i for group in same for i in group]
        wrong = sorted({i for i in paired if i not in known or paired.count(i) > 1})
        if wrong:
            stop(f"{self.dir}/pairs.json: not a finding of this run, or named twice: {', '.join(wrong)}")
        # An id of this run's kind would count as raised by one of its reviewers.
        if any(not {"file", "line", "title", "claim"} <= set(f) or not re.fullmatch(r"OLD-\d+", f.get("id", "")) for f in carried):
            stop(f"{self.dir}/pairs.json: a carried finding needs an id OLD-<n>, a file, a line, a title and a claim")
        rows = docket.make_rows(findings, same, carried, alone=len(self.able) == 1)
        for number in range(2, heard + 1):
            name = f"round{number}"
            for side in self.sides:
                answer = self.answer(name, side)
                if answer:
                    stand_in = self.stood_in(name, side) and not self.only_stood_in(side)
                    docket.hear(rows, number, side, answer, stand_in)
        return rows

    def docket(self, number):
        return docket.docket(self.rows(heard=number - 1), number, self.sides)

    def step(self):
        """What is open: the rounds to run, as {round: sides}, or the name of the judge's step."""
        if (self.dir / "final.md").exists():
            return "done"
        able = self.able
        for names in self.read("areas.json") or [], ["round1"]:
            missing = {name: [side for side in able if self.answer(name, side) is None] for name in names}
            if any(missing.values()):
                return {name: sides for name, sides in missing.items() if sides}
        if (sum(map(bool, self.findings().values())) > 1 or self.prior) and self.read("pairs.json") is None:
            return "pair"
        # The comment round only adds to the review, so a side that failed there does not hold it up.
        unheard = [side for side in able if not self.status("comments_round", side)] if self.comments() else []
        for number in (2, 3):
            asked, name = self.docket(number), f"round{number}"
            rounds = {name: [side for side in able if asked[side] and self.answer(name, side) is None], "comments_round": unheard}
            rounds = {name: sides for name, sides in rounds.items() if sides}
            if rounds:
                return rounds
        return "decide" if self.read("decisions.json") is None else "finish"

    def write_prompt(self, name, side):
        folder, findings = self.dir / name, self.findings()
        folder.mkdir(exist_ok=True)
        if name == "comments_round":
            template = "comment-brief.md"
            comments = (self.dir / ("comments.md" if self.prior else "comments.live.md")).read_text()
            values = {"SELF_FINDINGS": dump(findings[side]), "COMMENTS": comments}
        else:
            template, number, letter = "reconciliation-brief.md", int(name[-1]), self.prefix(side)[0]
            asked = self.docket(number)[side]
            ids = {i for row, _ in asked for i in row.ids}
            answers = [answer for row, _ in asked for answer in exchange(row, side)]
            values = {
                "SELF_LABEL": f"Reviewer {letter}", "OTHER_LABEL": f"Reviewer {'B' if letter == 'A' else 'A'}",
                "ROUND": str(number), "MAX_ROUNDS": "3", "SELF_FINDINGS": dump(findings[side]),
                "OTHER_FINDINGS": dump([f for other in self.sides if other != side for f in findings[other] if f["id"] in ids]),
                "DOCKET": "\n".join(question(row, finding, side, number) for row, finding in asked),
                "PRIOR_EXCHANGE": f"### The other reviewer's answers so far, word for word\n\n{dump(answers)}" if answers else "",
            }
        filled = folder / f"values-{side}.json"
        filled.write_text(dump(values))
        prompt = script("render", SKILL / "references" / template, self.dir, "--from", filled, capture_output=True)
        if prompt.returncode:
            stop(prompt.stderr)
        (folder / f"{side}.prompt.md").write_text(prompt.stdout)

    def launch(self, rounds):
        """Runs the given sides of each round, the rounds side by side, and prints what went wrong."""
        if not Path(self.worktree).is_dir():  # tidied away since the last step
            add = subprocess.run(["git", "-C", self.repo, "-c", "core.hooksPath=/dev/null", "worktree", "add", "-q", "--force", "--detach",
                                  self.worktree, self.pr["headRefOid"]], check=False, capture_output=True, text=True)
            if add.returncode:
                stop(f"The checkout {self.worktree} is gone, and git did not make it again: {add.stderr.strip()}")
        # A pull request of another repository may have moved since, so its checkout is not made again.
        others = self.dir / "context_repos.txt"
        gone = [path for path in (others.read_text().splitlines() if others.exists() else []) if path and not Path(path).is_dir()]
        if gone:
            print(f"WARNING: tidied away since the start, so the reviewers go on without it: {', '.join(gone)}", flush=True)
        if not (self.dir / "reviewers.json").exists():  # a run from before the list, which dual_review.sh can't read
            (self.dir / "reviewers.json").write_text(dump(self.reviewers))
        print(f"running {' and '.join(rounds)}: usually 1 to 6 minutes", flush=True)
        processes = []
        for name, sides in rounds.items():
            for side in sides:
                if not name.startswith("round1"):
                    self.write_prompt(name, side)
            command = ["bash", SCRIPT, "run", str(self.dir), name, SCHEMAS.get(name, "findings"), *sides]
            processes.append((name, subprocess.Popen(command, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)))
        for name, process in processes:
            output = process.communicate()[0]
            if process.returncode:
                print(f"{name}:\n{output}", flush=True)


def exchange(row, side):
    """What the side that is asked next has to answer: the other's verdicts, and those a stand-in gave in its place."""
    return [verdict or {"finding_id": row.lead(other)["id"], "verdict": "WITHDRAWN", "reasoning": "withdrawn without a reason"}
            for _, other, verdict, _ in row.answers if other != side or side in row.doubt]


def question(row, finding, side, number):
    """One line of a docket: what a side is asked about a finding."""
    name = f"- {finding['id']}: "
    if side in row.doubt:
        return name + f"you rated it {row.last[side]}. Another model that answered in your place gave it up. Do you? Its argument is below."
    text = f"\n{dump(finding)}" if row.carried else ""  # it is in nobody's own findings
    if number == 3:
        return name + f"you rated it {row.last[side]}, the other reviewer {next(r for s, r in row.last.items() if s != side)}. Answer the argument below." + text
    if row.carried:
        return name + "a blocking finding of the last review that nobody reported this time. Is it still there?" + text
    if side in row.raised:
        return name + (f"the same defect as your {row.lead(side)['id']}. The other reviewer rated it {finding['severity']}, "
                       f"you rated yours {row.raised[side]}: settle the severity.")
    return name + f"the other reviewer rated it {finding['severity']} and would fix it before the merge. You did not report it."


# ── what the judge reads ──
def place(finding):
    return f"{finding['file']}:{finding['line']}"


def venn(rows, sides):
    """Who found what, before anything was argued."""
    parts = {"AGREED": [], **{f"{side.upper()} ONLY": [] for side in sides}, "CARRIED OVER": []}
    for row in rows:
        part = "CARRIED OVER" if row.carried else "AGREED" if len(row.raised) > 1 else f"{next(iter(row.raised)).upper()} ONLY"
        ratings = " / ".join(f"{side} {rating}" for side, rating in row.raised.items()) or "blocking"
        parts[part].append(f"- {' = '.join(row.ids)} · {place(row.lead())} · {ratings} · {row.lead()['title']}")
    return "\n".join(f"## {part}\n" + ("\n".join(lines) or "none") for part, lines in parts.items() if lines or part != "CARRIED OVER") + "\n"


def describe(row):
    """A row in full: every finding in it and what was answered."""
    lines = [headline(row)]
    for f in row.findings:
        lines.append(f"{f['id']} · {place(f)} · {f.get('severity', 'blocking')}, {f.get('action', 'carried over')} · {f.get('category', '')}\n{f['title']}")
        lines += [f"{name}: {f[key]}" for name, key in (("Claim", "claim"), ("Who is hit", "impact"), ("Fails when", "failure_scenario"),
                                                       ("Evidence", "evidence"), ("Fix", "suggested_fix")) if f.get(key)]
    for number, side, verdict, withdrew in row.answers:
        lines.append(f"Round {number}, {side}: " + "\n".join([
            *(["withdrew it"] if withdrew else []),
            *([f"{verdict['verdict']} {verdict['severity']}. {verdict['reasoning']}", f"Evidence: {verdict['evidence']}"] if verdict else [])]))
    if row.doubt:
        lines.append(f"The reserve gave this up in the place of {' and '.join(row.doubt)}, which itself never answered, so it stays open.")
    return "\n".join(lines)


def choices(row):
    return f"You may write: {', '.join(docket.allowed(row))}"


def headline(row):
    how, severity = docket.ending(row)
    return f"### {' = '.join(row.ids)} · {severity}, {how}"


def describe_comments(run):
    """The comments on the PR that still claim something, with what each reviewer made of them."""
    said = {side: {a["comment_id"]: a for a in (run.answer("comments_round", side) or {}).get("assessments", [])} for side in run.sides}
    lines = []
    for comment in run.comments():
        verdicts = {side: said[side][comment["id"]] for side in run.sides if comment["id"] in said[side]}
        if verdicts and all(a["verdict"] in ("NOT_A_CLAIM", "ALREADY_ADDRESSED") for a in verdicts.values()):
            continue
        lines.append(f"### {comment['id']} · {comment['author']} · {comment['url']}\n{comment['body'][:400]}")
        lines += [f"{side}: {a['verdict']} {a['severity']}{', the same as ' + a['overlaps_finding'] if a['overlaps_finding'] else ''}. {a['reasoning']}"
                  for side, a in verdicts.items()] or ["No reviewer judged it."]
    return "\n".join(["\n## Comments on the PR that still claim something", *lines]) if lines else ""


PAIR = """
## Your step: which findings are the same?
Two are the same when one edit would fix both, whatever the wording, the line or the rating.
Write {dir}/pairs.json, then run `dual-review next {dir}` in the background:
{{"same": [["A-1", "B-2"]]}}      ({{"same": []}} when none are)"""
CARRIED = """
This is a re-review: follow {skill}/references/re-review.md. Read {dir}/prior.md and the author's answers in {dir}/comments.md. A blocking finding of the last
review that nobody reported again, that the author did not defer and that you cannot show fixed goes to every reviewer:
{{"same": [], "carried": [{{"id": "OLD-1", "file": "a.py", "line": 3, "title": "…", "claim": "…"}}]}}"""
CLEAN = """
## Your step: finish
No reviewer found anything. On the PR of someone else, first write one to three lines on what you verified to
{dir}/decisions.json: {{"body": ["…"]}}. Then run `dual-review finish {dir}`{no_post}."""
DECIDE = """
## Your step: decide
Open the cited code for every finding above, then write {dir}/decisions.json, one entry per finding (any id of it;
one that nobody holds on to needs none, and `dual-review show {dir} <id>` prints it):
{{"A-1": {{"as": "blocking", "why": "what you checked, with file:line", "comment": "the text for the author"}},
 "notes": ["for the ledger: what became of old findings, what you saw yourself"], "body": ["lines for the top of the review"]}}
"comment" is needed for what goes on the PR of someone else ({posted}); its label is added for you.
"needs-check" is only for a claim about something outside this repository that nobody confirmed, never for an authorization gap.
Optional in an entry: "title" (a clearer one), "at": "path:line" (another line to comment on), "thread": "<url>" (a
comment on the PR says it already, so it is not posted again). "notes" may be left out, and "body" too unless nothing
is posted on a line: then it holds one to three lines on what you verified.
Then run `dual-review finish {dir}`{no_post}."""


def tell(run, step):
    """Prints the open step and what the judge has to read for it."""
    if step == "done":
        print((run.dir / "final.md").read_text())
        return
    values = {"dir": run.dir, "skill": SKILL, "posted": ", ".join(LABELS),
              "no_post": ", which posts nothing: the user said so" if (run.dir / "no-post").exists() else ""}
    print(f"\n{run.pr['url']} at {run.pr['headRefOid'][:9]}\nrun folder: {run.dir}\n" + "\n".join(run.who()))
    print("\n".join(f"{name} {side}: {run.status(name, side)}" for name in SCHEMAS for side in run.sides if run.status(name, side)))
    reach = areas.coverage(run)
    if reach:
        print(reach)
    if run.pr["author"]["login"] == me():
        print("The PR is the user's own: nothing is posted, and `finish` gives a fix list.")
    rows = run.rows()
    if step == "pair":
        print("\n" + "\n".join(f"- {f['id']} · {place(f)} · {f['severity']}, {f['action']}\n  {f['title']}\n  {f['claim']}"
                               for row in rows for f in row.findings))
        print((PAIR + (CARRIED if run.prior else "")).format(**values))
    elif step == "decide":
        given_up = [row for row in rows if docket.ending(row)[1] == "none"]
        print("\n" + "\n\n".join([f"{describe(row)}\n{choices(row)}" for row in rows if row not in given_up] + [f"{headline(row)}: {row.lead()['title']}" for row in given_up]))
        print(describe_comments(run))
        print((DECIDE if rows else CLEAN).format(**values))
    else:
        print(describe_comments(run))
        print(f"\n## Your step: run `dual-review finish {run.dir}`\n"
              f"If a comment above says what a finding of yours says, first add its URL as \"thread\" to that entry of {run.dir}/decisions.json.")


def advance(run):
    """Does all that needs no judgment, then says what does."""
    if not (run.dir / "comments.json").exists():
        script("comments", run.dir)
    areas.plan(run)
    areas.gather(run)
    step, tried = run.step(), set()
    while isinstance(step, dict):
        if tried & set(step):
            empty = [side for side in run.able if any(EMPTY in run.status(name, side) for name in step)]
            if len(empty) == 1 and len(run.able) == 2:
                run.drop(empty[0], "its account ran out of quota, and nobody else on the list could take over")
                areas.gather(run)
                step = run.step()
                continue
            again = f"run `dual-review next {run.dir}`"
            if any(": running" in script("status", run.dir, name, capture_output=True).stdout for name in step):
                stop(f"\nAnother session is running this round. When it has ended, {again}.")
            message = f"\nA reviewer has no result, see above; {SKILL}/references/failures.md says what to do. Fix the cause, then {again}: it runs only what is missing."
            missing = {side for sides in step.values() for side in sides}
            if len(missing) == 1 and len(run.able) == 2:
                message += f"\nOnly when the user chooses to go on without {(gone := missing.pop())}: `dual-review next {run.dir} --without {gone}`"
            stop(message)
        tried |= set(step)
        run.launch(step)
        areas.gather(run)
        step = run.step()
    if step != "pair":
        (run.dir / "venn.md").write_text(venn(run.rows(heard=1), run.sides))
    tell(run, step)


# ── finish: the ledger and the draft ──
def posted(decision):
    return decision["as"] in LABELS and not decision.get("thread") and not decision.get("left_out")


def title(row, decision):
    return decision.get("title") or row.lead()["title"]


def refuse(run, wrong):
    stop(f"{run.dir}/decisions.json:\n" + "\n".join(f"- {line}" for line in wrong))


def judged(run, decisions, own):
    """[(row, decision)], worst first; stops with everything that is wrong with decisions.json."""
    rows, out = run.rows(), []
    ids = {i for row in rows for i in row.ids}
    wrong = [f"{i}: not a finding of this run" for i in decisions if i not in ids and i not in ("notes", "body", "head")]
    wrong += [f"\"{i}\" is a list of lines" for i in ("notes", "body") if not isinstance(decisions.get(i, []), list)]
    wrong += [f"{i}: an entry looks like {{\"as\": …, \"why\": …}}" for i in decisions if i in ids and not isinstance(decisions[i], dict)]
    if wrong:
        refuse(run, wrong)
    for row in rows:
        name, words = " = ".join(row.ids), docket.allowed(row)
        found = [decisions[i] for i in row.ids if i in decisions]
        if not found and docket.ending(row)[1] == "none":
            found = [{"as": words[0], "why": "nobody holds on to it"}]
        if len(found) != 1:
            wrong.append(f"{name}: {'decided twice' if found else 'no decision'}")
        elif found[0].get("as") not in words:
            wrong.append(f"{name}: \"as\" is {found[0].get('as')!r}, but it ended {' and '.join(docket.ending(row))}: use {', '.join(words)}")
        elif not found[0].get("why"):
            wrong.append(f"{name}: \"why\" is empty: say what you checked")
        elif not own and posted(found[0]) and not found[0].get("comment"):
            wrong.append(f"{name}: \"comment\" is empty: it goes on the PR")
        else:
            out.append((row, found[0]))
    if not own and not wrong and not any(posted(d) for _, d in out) and not decisions.get("body"):
        wrong.append("nothing goes on a line of the PR, so \"body\" needs one to three lines on what you verified")
    if wrong:
        refuse(run, wrong)
    rank = {word: n for n, word in enumerate(LABELS)}
    return sorted(out, key=lambda pair: rank.get(pair[1]["as"], len(rank)))


def anchor(ranges, finding, at):
    """(path, line) that GitHub takes a comment on: the judge's, the finding's, or the nearest changed line of its file."""
    def fits(path, line):
        return any(p == path and first <= line <= last for p, first, last in ranges)

    if at:
        path, _, line = at.rpartition(":")
        return (path, int(line)) if line.isdigit() and fits(path, int(line)) else None
    for line in (finding.get("posting_line", 0), finding["line"]):
        if fits(finding["file"], line):
            return finding["file"], line
    ends = [end for path, first, last in ranges if path == finding["file"] for end in (first, last)]
    return (finding["file"], min(ends, key=lambda end: abs(end - finding["line"]))) if ends else None


def disclosure(run, login, index):
    """Who really reviewed; it goes public with the review."""
    read = run.readers
    families = {reviewers.family(reviewers.read_by(run.dir, run.reviewers, one)) for one in run.reviewers["sides"] if one["name"] in read}
    later = [(name, side) for name in ("round2", "round3") for side in run.sides if run.answer(name, side)]
    if len(read) == 1:
        text = "one AI reviewer"
    else:
        text = f"two AI reviewers of {'different model families' if len(families) > 1 else reviewers.KIN}"
        if later and not run.dropped:
            third = any(run.stood_in(name, side) and not run.stood_in("round1", side) for name, side in later)
            text += f"; what should be fixed before the merge was argued {'with the help of a third model' if third else 'between them'}"
    text = f"> This review was drafted automatically by [@{login}](https://github.com/{login})'s `/dual-agent-pr-review` — {text}"
    return text + (", and every finding was checked against the code." + (f"\n> {SETTINGS['closing']}" if SETTINGS["closing"] else "") if index else ".")


def draft(run, decided, body, login):
    """The review as GitHub takes it. It has no `event`: that keeps it a draft only the user sees."""
    ranges, comments, index, labels, lost = [], [], [], [], []
    for line in script("anchors", run.dir, capture_output=True).stdout.splitlines():
        path, _, span = line.rpartition(":")
        if path.startswith('"'):  # git writes a name that is not ASCII as "caf\303\251.md"
            path = path[1:-1].encode().decode("unicode_escape").encode("latin-1").decode(errors="replace")
        ranges.append((path, *map(int, span.split("-"))))
    for row, decision in decided:
        if not posted(decision):
            continue
        finding = row.lead()
        spot = anchor(ranges, finding, decision.get("at"))
        if not spot:
            lost.append(f"{' = '.join(row.ids)}: not a changed line; add \"at\": \"path:line\", the changed line that leads to the defect")
            continue
        label, text = LABELS[decision["as"]], decision["comment"]
        kind = f" · {finding['category']}" if finding.get("category") else ""
        if spot != (finding["file"], finding["line"]) and place(finding) not in text:
            text += f"\n\nThe defect is at `{place(finding)}`."
        comments.append({"path": spot[0], "line": spot[1], "side": "RIGHT", "body": f"{SETTINGS['label']} **[{label}{kind}]** {text}".lstrip()})
        labels.append(label)
        index.append(f"- **{label}:** {title(row, decision)} (`{spot[0]}:{spot[1]}`)")
    if lost:
        refuse(run, lost)
    reach = areas.coverage(run)
    raised = [f"- **{LABELS[d['as']]}**, already raised in {d['thread']}: {title(row, d)}" for row, d in decided
              if d["as"] in ("blocking", "unresolved") and d.get("thread") and not d.get("left_out")]
    if index:
        top = [", ".join(f"{n} {label.lower()}" for label, n in Counter(labels).items()) + ". Details are in the inline comments.", *body, "", *index, *raised]
    else:
        name = "Dual review" if len(run.readers) > 1 else "The review"
        clean = f"{name} found no issues in the files that were opened." if areas.MISSED in (reach or "") else f"LGTM. {name} found no issues."
        first = "Nothing new, but not settled yet:" if raised else clean
        top = [first, "", *raised, *(f"- {line}" for line in body)]
    return {"body": "\n".join([*top, "", *([reach, ""] if reach else []), disclosure(run, login, index)]), "comments": comments}


def held_back(run, state, login, asked):
    """Why nothing may be posted, or None."""
    if state != "OPEN":
        return f"the PR is {state.lower()}"
    if asked:
        return None
    reviews = gh("api", "--paginate", f"repos/{run.owner_repo}/pulls/{run.number}/reviews", "--jq",
                 ".[] | {state, html_url, submitted_at, commit_id, login: .user.login}")
    mine = [review for review in map(json.loads, reviews.splitlines()) if review["login"] == login and review["state"] != "PENDING"]
    approved = [review["commit_id"] for review in mine if review["state"] == "APPROVED"]  # GitHub gives the oldest first
    if approved and approved[-1] == run.pr["headRefOid"]:
        return "the user already approved this commit: ask them, and add --post if they want the draft all the same"
    since = datetime.strptime(start_time(run.dir), "%Y%m%d-%H%M%S").timestamp()
    later = [r["html_url"] for r in mine if datetime.strptime(r["submitted_at"], "%Y-%m-%dT%H:%M:%S%z").timestamp() > since]
    if later:
        return f"the user posted another review since this one started, {later[0]}: ask them, and add --post if they want this one too"
    return None


def commit_for(run, new, decided, checked):
    """(the commit the review is posted on, why it can go on none). Stops when the PR moved and the judge has to look again first."""
    old = run.pr["headRefOid"]
    if new == old:
        return old, None
    git = ["git", "-C", run.repo, "-c", "core.quotePath=false"]
    subprocess.run([*git, "fetch", "-q", "origin", f"pull/{run.number}/head"], check=True)
    changed = subprocess.run([*git, "diff", "--name-only", "--no-renames", old, new], capture_output=True, text=True, check=True).stdout.splitlines()
    hit = sorted({f["file"] for row, d in decided if posted(d) for f in row.findings} & set(changed))
    # A commit that a force-push took off the PR cannot carry a review, and its line numbers fit only files that stayed the same.
    on_pr = subprocess.run([*git, "merge-base", "--is-ancestor", old, new], check=False).returncode == 0
    if hit and not on_pr:
        return None, f"a force-push replaced the reviewed commit and changed {', '.join(hit)}: review the new one with `dual-review start {run.pr['url']} --force`"
    if hit and new != checked:
        stop(f"The PR moved to {new[:9]} and files with findings changed: look at `git -C {run.repo} diff {old[:9]} {new[:9]} -- {' '.join(hit)}`, "
             f"correct {run.dir}/decisions.json, add \"head\": \"{new}\" to it and run finish again.")
    return old if on_pr else new, None


def ledger(run, decided, notes):
    """final.md without its last line: what the user, and a later review of this PR, read about this one."""
    reach = areas.coverage(run)
    lines = [*run.who(), *([reach] if reach else []), "", f"# {run.pr['url']} at {run.pr['headRefOid']}", ""]
    for row, d in decided:
        f = row.lead()
        rated = " / ".join(f"{side} {rating}" for side, rating in row.raised.items()) if len(set(row.raised.values())) > 1 else f["severity"]
        by = "both" if len(row.raised) > 1 else f"{next(iter(row.raised), 'last review')} only, {docket.ending(row)[0]}"
        extra = f" Not posted: {d['thread']} says it already." if d.get("thread") else " Not posted: the user left it out." if d.get("left_out") else ""
        lines.append(f"- {' = '.join(row.ids)} · {place(f)} · {rated} · {f['action']} · {d['as']} · {by} — {title(row, d)}. {d['why']}{extra}")
    return "\n".join([*lines, *(f"- {note}" for note in notes), ""])


def finish(run, post):
    """`post` is False when the user wants nothing posted, a list when they asked for the draft: [] is all of it."""
    if run.step() not in ("decide", "finish", "done"):
        stop(f"The review is not that far: run `dual-review next {run.dir}`")
    answer, final, asked = run.read("posted.json"), run.dir / "final.md", isinstance(post, list)
    if answer and final.exists() and not asked:
        stop(f"It is posted already, {answer['html_url']}. A late note goes into {final} by hand.")
    if post is False:
        (run.dir / "no-post").touch()
    login = me()
    own, decisions = run.pr["author"]["login"] == login, run.read("decisions.json") or {}
    decided = judged(run, decisions, own)
    for row, decision in decided:
        if post and not set(post) & set(row.ids):
            decision["left_out"] = decision["as"] in LABELS
    unknown = set(post or []) - {i for row, decision in decided if posted(decision) for i in row.ids}
    if unknown:
        stop(f"not a finding that goes on the PR: {', '.join(sorted(unknown))}")
    review = None if own else draft(run, decided, decisions.get("body", []), login)
    text, reason, old, notes = ledger(run, decided, decisions.get("notes", [])), None, None, [run.pr["title"]]
    if own:
        reason = "it is the user's own PR"
    elif answer and not asked:
        pass  # cut off after the post: only the ledger is missing
    elif not asked and (run.dir / "no-post").exists():
        reason = "the user asked for no post"
    else:
        if not (run.dir / "comments.json").exists():
            stop(f"GitHub did not give the PR's comments, so the draft may repeat one: run `dual-review next {run.dir}`, which asks again.")
        now = json.loads(gh("pr", "view", run.pr["url"], "--json", "state,headRefOid"))
        if now["headRefOid"] != run.pr["headRefOid"]:
            notes.append("the author pushed since")
        reason = held_back(run, now["state"], login, asked)
        if not reason:
            review["commit_id"], reason = commit_for(run, now["headRefOid"], decided, decisions.get("head"))
        if not reason:
            old, reason = drafts.in_the_way(run.pr["url"])
        if reason and answer:
            stop(f"Nothing new is posted: {reason}.")
        if not reason:
            (run.dir / "review.json").write_text(dump(review))
            if old:
                drafts.remove(old, run.dir)
            answer = json.loads(gh("api", f"repos/{run.owner_repo}/pulls/{run.number}/reviews", "--method", "POST", "--input", str(run.dir / "review.json")))
            (run.dir / "posted.json").write_text(dump(answer))
    outcome = f"nothing: {reason}" if reason else f"{answer['state']} review {answer['html_url']} (id {answer['id']}), {len(run.read('review.json')['comments'])} comment(s)"
    outcome += f", in place of the user's unsent draft of {old.created[:10]}, which they had not changed" if old else ""
    final.write_text(f"{text}\nPosted: {outcome}\n")
    script("cleanup", run.dir, stdout=subprocess.DEVNULL)
    print(final.read_text())
    if own:
        fixes = [f"- **{LABELS[d['as']]}** {place(row.lead())}: {title(row, d)}\n  {d.get('comment') or row.lead().get('suggested_fix') or d['why']}"
                 for row, d in decided if d["as"] in LABELS and not d.get("left_out")]  # also what a comment on the PR says already
        print("\n".join([f"Offer the user this fix list; {SKILL}/references/own-pr.md says what to do when they say fix.", *fixes]) if fixes else "Nothing to fix.")
    elif reason:
        print("The draft:\n" + drafts.text(review["body"], review["comments"]))
    elif answer["state"] != "PENDING":
        stop(f"ERROR: GitHub reports the review as {answer['state']}, not as a draft. Tell the user now.")
    else:
        sent = run.read("review.json")
        print("Only the user sees this draft. Give them this line; their one word for this PR sends it:\n"
              + drafts.offer(answer["html_url"], sent["body"], sent["comments"], notes)
              + f"\n`dual-review submit {answer['html_url']} {'|'.join(drafts.WORDS)}`")
    if (run.dir / "stack").exists():
        print(f"\nNext in the stack: `{(run.dir / 'stack').read_text()}`")


# ── the commands ──
def stack(pr):
    """The open PRs that a PR is stacked on and the PR itself, lowest first, as URLs."""
    pr, line = json.loads(gh("pr", "view", pr, "--json", "url,baseRefName")), []
    repo = "/".join(drafts.parts(pr["url"])[:2])
    default = gh("repo", "view", repo, "--json", "defaultBranchRef", "-q", ".defaultBranchRef.name").strip()
    while pr and pr["url"] not in line:
        line.insert(0, pr["url"])
        below = [] if pr["baseRefName"] == default else json.loads(
            gh("pr", "list", "--repo", repo, "--head", pr["baseRefName"], "--state", "open", "--json", "url,baseRefName,isCrossRepository"))
        pr = next((p for p in below if not p["isCrossRepository"]), None)
    return line


def nobody_chose(pr):
    """Whether the user has no list for the repository of a PR. Only a list for some repositories makes it worth asking which one this is."""
    return SETTINGS["built_in"] and not (SETTINGS["repo"] and not settings.built_in(
        SETTINGS, "/".join(drafts.parts(json.loads(gh("pr", "view", pr, "--json", "url"))["url"])[:2])))


def start(pr, flags, no_post, stacked, defaults):
    if not (defaults or "--reviewers" in flags) and nobody_chose(pr):
        stop("no list of reviewers for this repository yet, so nobody said who may see the code. Set that up with the user first: skill `dual-agent-pr-review:settings`. "
             "Only where no user is there to ask: `--defaults` takes the built-in list, " + ", ".join(SETTINGS["order"]))
    if sys.argv[2] != pr or not re.fullmatch(r"\d+|https?://\S+/pull/\d+\S*", pr):
        stop("`dual-review start <PR> [flags]`: the PR, a number or a URL, comes first")
    if stacked and {"--force", "--since"} & set(flags):
        stop("--stack takes the PRs that have no review yet, so --force and --since go with one PR of it")
    line = stack(pr) if stacked else [pr]
    for one in line:
        prepared = script("prepare", "--pr", one, *flags, stdout=subprocess.PIPE)
        if prepared.returncode != 3:  # that one has its review
            break
    if prepared.returncode:
        sys.exit(prepared.returncode)
    run = Run(prepared.stdout.strip())
    if one != line[-1]:
        (run.dir / "stack").write_text(shlex.join(["dual-review", "start", line[-1], "--stack", *["--no-post"] * no_post, *["--defaults"] * defaults, *flags]))
    if no_post:
        (run.dir / "no-post").touch()
    advance(run)


def go_on(name, without):
    run = Run(name)
    if without:
        run.drop(without, "the user chose so")
    advance(run)


def show(name, finding):
    run = Run(name)
    step = run.step()
    judging = step in ("decide", "finish", "done")
    print("\n\n".join(describe(row) + (f"\n{choices(row)}" if judging else "") for row in run.rows() if finding in (None, *row.ids)) or "no such finding")
    print(f"\nopen step: {'run ' + ' and '.join(step) if isinstance(step, dict) else step}")


def runs(only_open):
    """One line per run, newest first. A run is open when it has no ledger, its PR has no newer run, and it is recent."""
    signal.signal(signal.SIGPIPE, signal.SIG_DFL)  # the list is long, and `| head` closes the pipe early
    oldest, seen = (datetime.now() - timedelta(days=14)).strftime("%Y%m%d-%H%M%S"), set()
    for folder in sorted((path.parent for path in RUNS.glob("*/config.env")), key=start_time, reverse=True):
        url = json.loads((folder / "pr.json").read_text())["url"]
        unfinished = not (folder / "final.md").exists() and url not in seen and start_time(folder) > oldest
        seen.add(url)
        if unfinished or not only_open:
            print(f"{'open' if unfinished else 'closed'}  {url}  {folder.name}")


def main():
    parser = argparse.ArgumentParser(prog="dual-review", description="Runs a dual review of a pull request.")
    commands = parser.add_subparsers(dest="command", required=True)
    p = commands.add_parser("start", allow_abbrev=False, help="snapshot a PR and run its reviewers",
                            epilog="Every other flag goes to `dual_review.sh prepare`: --task, --force, --context-repo and so on.")
    p.add_argument("pr", help="URL or number")
    p.add_argument("--no-post", action="store_true", help="the user wants nothing posted")
    p.add_argument("--reviewers", default="", metavar="NAME[:MODEL/EFFORT],...", help="whom the user named for this review")
    p.add_argument("--defaults", action="store_true", help="without a list of the user's, take the built-in one: nobody is there to ask")
    p.add_argument("--stack", action="store_true", help="the PRs this one is stacked on too, one a call: the lowest that has no review yet")
    p = commands.add_parser("next", help="go on with a run, up to the next step that needs a judgment")
    p.add_argument("run", help="run folder, or its name")
    p.add_argument("--without", metavar="NAME", help="the user chose to go on without this reviewer")
    p = commands.add_parser("show", help="print the findings of a run and its open step")
    p.add_argument("run")
    p.add_argument("id", nargs="?", help="only this finding")
    p = commands.add_parser("finish", help="check decisions.json, write the ledger, and leave a draft on the PR of someone else")
    p.add_argument("run")
    choice = p.add_mutually_exclusive_group()
    choice.add_argument("--post", nargs="*", metavar="ID", help="the user asked for the draft after all, or for these findings of it")
    choice.add_argument("--no-post", dest="post", action="store_false", help="the user wants nothing posted")
    p = commands.add_parser("runs", help="list the runs, newest first")
    p.add_argument("--open", action="store_true", help="only the unfinished ones of the last 14 days")
    commands.add_parser("settings", help="print the settings in force, and the folder of the files that change them")
    p = commands.add_parser("check", help="ask every reviewer whether it can work on this computer now, in the order of the list")
    p.add_argument("repo", metavar="owner/repo", nargs="?", default="", help="for the order of this repository")
    for name, text in (("score", "what became of the comments that were posted, by month, model and category"),
                       ("misses", "what others found beside a review, and an answer confirmed")):
        p = commands.add_parser(name, help=text)
        p.add_argument("--days", type=int, default=30, help="how far back; 30 without it")
    p = commands.add_parser("lessons", help="what the reviewers are told about a repository, and what waits for approval")
    p.add_argument("repo", metavar="owner/repo")
    p = commands.add_parser("replay", help="old PRs with known answers for another model or brief; says the price first")
    p.add_argument("reviewer", help="its name in the settings, or its tool")
    p.add_argument("--model")
    p.add_argument("--effort")
    p.add_argument("--brief", metavar="FILE", help="a changed copy of references/review-brief.md")
    p.add_argument("--days", type=int, default=90)
    p.add_argument("--last", type=int, default=10, help="how many PRs; 10 without it")
    p.add_argument("--go", action="store_true", help="start it: this costs money")
    commands.add_parser("drafts", help="list the drafts on GitHub that the user has not sent yet")
    p = commands.add_parser("submit", help="send one draft; only on the user's own word for that PR")
    p.add_argument("draft", help="its link, as `drafts` and `finish` print it")
    p.add_argument("word", choices=drafts.WORDS)
    args, flags = parser.parse_known_args()
    if flags and args.command != "start":
        parser.error(f"unknown: {' '.join(flags)}")
    if args.command == "start":
        start(args.pr, [*flags, *["--reviewers", args.reviewers] * bool(args.reviewers.strip())], args.no_post, args.stack, args.defaults)
    elif args.command == "next":
        go_on(args.run, args.without)
    elif args.command == "show":
        show(args.run, args.id)
    elif args.command == "finish":
        finish(Run(args.run), args.post)
    elif args.command == "settings":
        print(f"{settings.FOLDER}/{{{','.join(settings.FILES)}}}\n{dump(SETTINGS)}")
    elif args.command == "check":
        reviewers.check(SETTINGS, args.repo)
    elif args.command == "drafts":
        drafts.show()
    elif args.command == "submit":
        drafts.submit(args.draft, args.word)
    elif args.command == "runs":
        runs(args.open)
    else:  # these read this file as a module, so they are loaded only when they are needed
        import lessons
        import replay
        import score
        if args.command == "replay":
            replay.replay(args.reviewer, args.model, args.effort, args.brief, args.days, args.last, args.go)
        elif args.command == "lessons":
            lessons.show(args.repo)
        else:
            getattr(score, args.command)(args.days)

