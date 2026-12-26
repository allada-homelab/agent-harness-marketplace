"""A pull request that is too big for one reading: which files are read together, how the
answers become one round 1, and which files nobody opened.

areas.json in the run folder names the parts of round 1, each a round folder of its own with its files. The
last part has none: it reads only the borders between the others."""

import json
import os
import re
from itertools import accumulate
from pathlib import Path

from base import dump

# Changed lines that one reviewer still reads. Over 8,000 of them, one opened 14 to 31 of the 52 to 99 files.
BIG = 1500
MOST = 4  # areas; with the borders, two reviewers each, that is ten at once
BORDERS = "round1-borders"
NOT_WRITTEN = re.compile(r"(^|/)([\w.-]+\.lockb?|go\.sum|package-lock\.json|pnpm-lock\.yaml|npm-shrinkwrap\.json)$"
                         r"|(^|/)(generated|__generated__|__snapshots__|node_modules|dist)/|\.(snap|map|min\.js|min\.css)$|_pb2?(_grpc)?\.pyi?$|\.pb\.\w+$")
HEADER = re.compile(r"@generated\b|DO NOT EDIT")
MISSED = "Nobody opened"
AGY_LINES = 800  # that agy 1.6.4 gives its model of a file, whatever it asked for

AREA = """> **This pull request is too big for one reading, so it is split into {count} areas.** You read area {number}. Its part of the diff is
> `{folder}/diff.patch`: read that one to the end, not the complete diff. Open the other files of the pull request when you need them to
> judge yours. Others read those, so leave out a defect that sits only there. The files of your area:
{files}"""
BETWEEN = """> **This pull request is too big for one reading, so other reviewers read the inside of each area below.** You read only the borders:
> what one area adds, changes or removes and another area uses, such as a function, a route, a type, a table, an event or a setting.
> Find those names in the diff, look up each use in the other areas, and check that both ends still agree. Leave out a defect that shows
> inside one area. The areas:
{files}"""


def parts_for(lines):
    """How many times each reviewer is started for a PR of so many written lines."""
    return 1 if lines <= BIG else min(MOST, -(-lines // BIG)) + 1


def written_lines(pr):
    """The changed lines a person wrote of a PR as `gh pr view` gives it, before there is a diff. GitHub names 100 files at most."""
    return pr["additions"] + pr["deletions"] - sum(f["additions"] + f["deletions"] for f in pr["files"] if NOT_WRITTEN.search(f["path"]))


def sections(patch):
    """[(path, changed lines, text)] of each file in a diff."""
    texts = []
    for text in re.split(r"^(?=diff --git )", patch.read_text(errors="replace"), flags=re.M)[1:]:
        if texts and texts[-1].partition("\n")[0] == text.partition("\n")[0]:  # a file that became a link has two
            texts[-1] += text
        else:
            texts.append(text)
    return [(text.partition("\n")[0].rpartition(" b/")[2], len(re.findall(r"^[+-]", text.partition("\n@@")[2], re.M)), text) for text in texts]


def written(path, worktree):
    """False for a lock file and for what a tool generated."""
    try:
        with open(Path(worktree) / path, errors="replace") as file:
            head = file.read(600)
    except OSError:  # deleted, or a link to a folder
        head = ""
    return not NOT_WRITTEN.search(path) and not HEADER.search(head)


def split(files):
    """The files, as [(path, lines)] in the order of the diff, cut into areas of about the same size, at a change of folder where one is near."""
    before = list(accumulate([0] + [lines for _, lines in files]))
    count, cuts = min(len(files), parts_for(before[-1]) - 1), {0, len(files)}
    size = before[-1] / count
    for goal in range(1, count):
        def cost(i, goal=goal):
            off = abs(before[i] / size - goal)
            shared = os.path.commonpath([files[i - 1][0], files[i][0]])
            return (0, len(shared), off) if off < 0.25 else (1, 0, off)
        cuts.add(min(range(1, len(files)), key=cost))
    edges = sorted(cuts)
    return [[path for path, _ in files[a:b]] for a, b in zip(edges, edges[1:])]


def listed(files):
    return "\n".join(f"- `{path}`" for path in files)


def some(files, most):
    return ", ".join(f"`{path}`" for path in files[:most]) + (f" and {len(files) - most} more" if len(files) > most else "")


def plan(run):
    """Before round 1: names its parts when the PR is big, and writes their prompts and diffs. After a review of the
    PR, only a big change since is split again; without a delta.patch, as for the same commit by force, all of it is new."""
    if (run.dir / "areas.json").exists() or any(run.status("round1", side) for side in run.sides):
        return
    # The same files in the same order as the diff, whose own header quotes a name that is not ASCII.
    names, texts = (run.dir / "changed_files.txt").read_text().splitlines(), sections(run.dir / "diff.patch")
    diff = [(path, lines, text) for path, (_, lines, text) in zip(names, texts)]
    files = [(path, lines) for path, lines, _ in diff if lines and written(path, run.worktree)]
    total, delta = sum(lines for _, lines in files), run.dir / "delta.patch"
    since = sum(lines for path, lines, _ in sections(delta) if written(path, run.worktree)) if delta.exists() else total
    if min(total, since) <= BIG:
        return
    if len(names) != len(texts):
        print(f"WARNING: the diff has {len(texts)} files and git names {len(names)}, so this big PR is not split. Say that it was read in one go.")
        return
    areas = split(files)
    if len(areas) < 2:
        return
    parts = {f"round1-{n}": area for n, area in enumerate(areas, 1)}
    for part, area in [*parts.items(), (BORDERS, [])]:
        folder = run.dir / part
        folder.mkdir(exist_ok=True)
        note = BETWEEN.format(files="\n\n".join(f"Area {n}:\n{listed(a)}" for n, a in enumerate(areas, 1)))
        if area:
            (folder / "diff.patch").write_text("".join(text for path, _, text in diff if path in area))
            note = AREA.format(count=len(areas), number=part[-1], folder=folder, files=listed(area))
        for side in run.sides:
            prompt = (run.dir / f"round1/{side}.prompt.md").read_text()
            (folder / f"{side}.prompt.md").write_text(prompt.replace("## Your materials", f"{note}\n\n## Your materials", 1))
    (run.dir / "areas.json").write_text(dump({**parts, BORDERS: []}))
    print(f"{total} changed lines are too many for one reading: {' and '.join(run.sides)} for each of {len(areas)} areas and for the borders between them, "
          f"{len(run.sides) * (len(areas) + 1)} reviewers in all", flush=True)


def gather(run):
    """Makes one round 1 of its parts, once each reviewer that still takes part has answered them all; of another one, what there is."""
    parts = run.read("areas.json") or {}
    if not parts or any(run.answer(part, side) is None for part in parts for side in run.able):
        return
    for side in run.sides:
        answers = [(part, run.answer(part, side)) for part in parts if run.answer(part, side)]
        if run.answer("round1", side) or not answers:
            continue
        findings = [finding for _, answer in answers for finding in answer["findings"]]
        for n, finding in enumerate(findings, 1):
            finding["id"] = f"{run.prefix(side)}{n}"
        said = "\n".join(f"{part}: {answer['summary']}" for part, answer in answers)
        (run.dir / f"round1/{side}.json").write_text(dump({"summary": said, "findings": findings}))
        # A part that the reserve answered says so, and later steps look for that.
        (run.dir / f"round1/{side}.status").write_text(run.status(max((part for part, _ in answers), key=lambda part: run.stood_in(part, side)), side) + "\n")


def events(text):
    """The JSON lines of a tool's record. One that was killed leaves half a line."""
    for line in text.split("\n"):  # splitlines() also cuts at a U+2028 that somebody quoted
        try:
            yield json.loads(line)
        except ValueError:
            continue


def agy_gave(call):
    """What a call gave agy's model. Of a file, its events tell only the size, so a diff is read again here."""
    asked = call["parameters"]
    path, first = Path(asked.get("Path") or "/"), asked.get("StartLine") or 1
    if path.name != "diff.patch" or not path.exists():
        return call.get("output")
    lines = path.read_text(errors="replace").split("\n")
    return "\n".join(lines[first - 1:asked.get("EndLine")][:AGY_LINES])


def calls(folder, side):
    """(what a reviewer asked for, what it was given), as text, from the record that its CLI keeps, or None without one: for agy and pi
    the events they wrote. <side>.log is no such record: it has all that a command printed, and the model gets only the two ends of a long output."""
    raw, log, stream, home = folder / f"{side}.raw.json", folder / f"{side}.log", folder / f"{side}.stream.jsonl", Path.home()
    session = json.loads(raw.read_text()).get("session_id") if raw.exists() else None
    if session:
        records = Path(os.environ.get("CLAUDE_CONFIG_DIR") or home / ".claude").glob(f"projects/*/{session}.jsonl")
    else:
        found = re.search(r"^session id: (\S+)", log.read_text(errors="replace"), re.M) if log.exists() else None
        records = Path(os.environ.get("CODEX_HOME") or home / ".codex").glob(f"sessions/*/*/*/*{found[1]}.jsonl") if found else iter(())
    record = stream if stream.exists() else next(records, None)
    if not record:
        return None
    asked, given = [], []
    for entry in events(record.read_text(errors="replace")):
        step = entry.get("step_update") or {}  # agy's
        if step.get("step_type") == "tool" and step["state"] == "DONE":
            asked.append(step["tool_info"]["parameters"])
            given.append(agy_gave(step["tool_info"]))
        elif entry.get("type") == "tool_execution_start":  # pi's, and the next one
            asked.append(entry["args"])
        elif entry.get("type") == "tool_execution_end":
            given.append(entry["result"]["content"])
        content = (entry.get("message") or {}).get("content")
        for block in content if isinstance(content, list) else [entry.get("payload") or {}]:
            kind = block.get("type") or ""
            if kind == "tool_result" or kind.endswith("_call_output"):
                given.append(block.get("content") or block.get("output"))
            elif kind.endswith("_call") or kind == "tool_use" and block["name"] != "StructuredOutput":  # which is its answer
                asked.append(block.get("input") or block.get("arguments"))
    return [json.dumps(found, ensure_ascii=False).replace("\\n", " ") for found in (asked, given)]


def coverage(run):
    """What the review of a PR read in parts says about its reach: who read what, and the files nobody opened. None for another PR.
    A file counts as opened when a call named it or gave back its part of the diff."""
    parts = run.read("areas.json")
    if not parts:
        return None
    text = f"Read in {len(parts) - 1} areas, with one more pass over the borders between them."
    alone = [f"area {part[-1]} ({len(files)} files)" if files else "the borders" for part, files in parts.items()
             if any(run.answer(part, side) is None for side in run.sides)]
    if alone:
        text += f" Only one reviewer read {', '.join(alone)}."
    mine = [path for files in parts.values() for path in files]
    records = [calls(run.dir / part, side) for part in parts for side in run.sides if run.answer(part, side)]
    known = [record for record in records if record]
    asked, given = (" ".join(record[i] for record in known) for i in (0, 1))
    checkout = re.escape(Path(run.worktree).name)
    missed = [path for path in mine if not re.search(rf"(?:(?<![\w./@-])(?:\./)?|{checkout}/){re.escape(path)}(?![\w/-])", asked)
              and not re.search(rf"(?:\+\+\+ b|--- a)/{re.escape(path)}(?![\w/-])", given)]
    if missed:
        unsure = f", as far as the records of {len(known)} of the {len(records)} reviewers show" if len(known) < len(records) else ""
        text += f" {MISSED} {len(missed)} of its {len(mine)} files{unsure}: {some(missed, 100)}."
    else:
        text += f" Each of its {len(mine)} files was opened."
    rest = [path for path in (run.dir / "changed_files.txt").read_text().splitlines() if path not in mine]
    return text + (f" Left out, as generated or without changed lines: {len(rest)} files, {some(rest, 5)}." if rest else "")
