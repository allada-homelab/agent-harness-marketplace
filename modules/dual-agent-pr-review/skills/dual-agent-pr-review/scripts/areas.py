"""A pull request that is too big for one reading: which files go to which pair of reviewers, how their
answers become one round 1, and which files nobody opened.

areas.json in the run folder names the parts of round 1, each a round folder of its own with its files. The
last part has none: it reads only the borders between the others."""

import json
import os
import re
import sys
from itertools import accumulate
from pathlib import Path

import docket
from base import dump

# Changed lines that one reviewer still reads. Over 8,000 of them, one opened 14 to 31 of the 52 to 99 files.
BIG = 1500
MOST = 4  # areas; with the borders that is ten reviewers at once
BORDERS = "round1-borders"
NOT_WRITTEN = re.compile(r"(^|/)([\w.-]+\.lockb?|go\.sum|package-lock\.json|pnpm-lock\.yaml|npm-shrinkwrap\.json)$"
                         r"|(^|/)(generated|__generated__|__snapshots__|node_modules|vendor|dist)/|\.(snap|map|min\.js|min\.css)$|_pb2?(_grpc)?\.pyi?$|\.pb\.\w+$")
HEADER = re.compile(r"@generated|do not edit|auto-?generated", re.I)
CLAUDE = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")

AREA = """> **This pull request is too big for one reading, so {count} pairs of reviewers share it.** You read area {number}. Its part of the diff is
> `{folder}/diff.patch`: read that one to the end, not the complete diff. Open the other files of the pull request when you need them to
> judge yours. Another pair reads those, so leave out a defect that sits only there. The files of your area:
{files}"""
BETWEEN = """> **This pull request is too big for one reading, so other reviewers read the inside of each area below.** You read only the borders:
> what one area adds, changes or removes and another area uses, such as a function, a route, a type, a table, an event or a setting.
> Find those names in the diff, look up each use in the other areas, and check that both ends still agree. Leave out a defect that shows
> inside one area. The areas:
{files}"""


def pairs(lines):
    """How many pairs of reviewers a PR of so many written lines gets."""
    return 1 if lines <= BIG else min(MOST, -(-lines // BIG)) + 1


def sections(patch):
    """[(path, changed lines, text)] of each file in a diff."""
    texts = re.split(r"^(?=diff --git )", patch.read_text(errors="replace"), flags=re.M)[1:]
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
    count, cuts = min(len(files), pairs(before[-1]) - 1), {0, len(files)}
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


def plan(run):
    """Before round 1: names its parts when the PR is big, and writes their prompts and diffs. After a review of the
    PR, only a big change since is split again."""
    if (run.dir / "areas.json").exists() or run.status("round1", "claude") or run.status("round1", run.peer):
        return
    # The same files in the same order as the diff, whose own header quotes a name that is not ASCII.
    names = (run.dir / "changed_files.txt").read_text().splitlines()
    diff = [(path, lines, text) for path, (_, lines, text) in zip(names, sections(run.dir / "diff.patch"))]
    files = [(path, lines) for path, lines, _ in diff if written(path, run.worktree)]
    total = sum(lines for _, lines in files)
    if total <= BIG:
        return
    delta, mine = run.dir / "delta.patch", {path for path, _ in files}
    since = sum(lines for path, lines, _ in sections(delta) if path in mine) if delta.exists() else total
    areas = split(files) if since > BIG else []
    if len(areas) < 2:
        (run.dir / "areas.json").write_text(dump({"round1": sorted(mine)}))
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
    print(f"{total} changed lines are too many for one reading: a pair of reviewers for each of {len(areas)} areas and one for the borders between them, "
          f"{2 * len(areas) + 2} reviewers in all", flush=True)


def gather(run):
    """Makes one round 1 of its parts, once each reviewer that still takes part has answered them all; of another one, what there is."""
    parts = [part for part in run.read("areas.json") or [] if part != "round1"]
    if not parts or any(run.answer(part, side) is None for part in parts for side in run.able):
        return
    for side in run.sides:
        answers = [(part, run.answer(part, side)) for part in parts if run.answer(part, side)]
        if run.answer("round1", side) or not answers:
            continue
        findings = [finding for _, answer in answers for finding in answer["findings"]]
        for n, finding in enumerate(findings, 1):
            finding["id"] = f"{docket.PREFIX[side]}{n}"
        said = "\n".join(f"{part}: {answer['summary']}" for part, answer in answers)
        (run.dir / f"round1/{side}.json").write_text(dump({"summary": said, "findings": findings}))
        # A part that Sonnet answered in Codex's place says so, and later steps look for that.
        (run.dir / f"round1/{side}.status").write_text(max((run.status(part, side) for part, _ in answers), key=lambda status: "peer: claude" in status) + "\n")


def calls(folder, side):
    """(the calls a reviewer made, all that its record holds), as text, or None when there is no record."""
    raw = folder / f"{side}.raw.json"
    session = json.loads(raw.read_text()).get("session_id") if raw.exists() else None
    if session:
        record = next(CLAUDE.glob(f"projects/*/{session}.jsonl"), None)
        if not record:
            return None
        text = record.read_text(errors="replace")
        blocks = [block for line in text.splitlines() if '"tool_use"' in line for block in json.loads(line)["message"]["content"]]
        return "\n".join(json.dumps(block["input"], ensure_ascii=False) for block in blocks if block["type"] == "tool_use"), text
    log = folder / f"{side}.log"
    if side != "codex" or not log.exists():
        return None
    text = log.read_text(errors="replace")
    return "\n".join(re.findall(r"^exec\n(.*?)(?=^ (?:succeeded|exited|failed|declined))", text, re.S | re.M)), text


def coverage(run):
    """What a big PR's review says about its reach: how it was read, and every file nobody opened. None for other PRs.
    A file counts as opened when a call named it or gave back its part of the diff."""
    parts = run.read("areas.json")
    if not parts:
        return None
    every = (run.dir / "changed_files.txt").read_text().splitlines()
    given = {path for area in parts.values() for path in area}
    records = [calls(run.dir / part, side) for part in parts for side in run.sides if run.answer(part, side)]
    known = [record for record in records if record]
    missed = [path for path in every if path in given
              and not any(path in asked or f"+++ b/{path}" in got or f"--- a/{path}" in got for asked, got in known)]
    text = "Read " + (f"in {len(parts) - 1} areas, with one more pass over the borders between them." if BORDERS in parts
                      else "in one go, because little changed since the last review.")
    text += f" Nobody opened {len(missed)} of its {len(given)} files: {', '.join(f'`{path}`' for path in missed)}." if missed else f" Each of its {len(given)} files was opened."
    if len(known) < len(records):
        text += f" There is no record of what {len(records) - len(known)} of the {len(records)} reviewers opened."
    rest = [path for path in every if path not in given]
    return text + (f" Left out as generated: {', '.join(f'`{path}`' for path in rest)}." if rest else "")


if __name__ == "__main__":
    print(pairs(int(sys.argv[1])))
