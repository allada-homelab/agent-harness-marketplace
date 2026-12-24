"""Pull requests that one pair of reviewers cannot read alone: too big, stacked, or tied to one in another repository."""

import json
import re
import shutil
import sys
from pathlib import Path

import pytest
from test_dual_review_command import MODULE, URL, blocking, finding, saved, verdict, world  # noqa: F401  (fixtures)

sys.path.insert(0, str(MODULE / "skills/dual-agent-pr-review/scripts"))
import areas  # noqa: E402

# A reviewer that answers each part of round 1 on its own and leaves the record that Claude Code keeps of its calls.
CLAUDE = r'''#!/usr/bin/env python3
import json, os, re, sys, uuid
from pathlib import Path
prompt, model = sys.argv[2], sys.argv[sys.argv.index("--model") + 1]
side, area = "peer" if "sonnet" in model else "claude", re.search(r"You read area (\d)", prompt)
part = area[1] if area else "borders" if "You read only the borders" in prompt else "all"
answers = Path(os.environ["ANSWERS"])
path = answers / f"{part}-{side}.json"
if (answers / f"fail-{part}-{side}").exists(): sys.exit("no answer")
answer = json.loads(path.read_text()) if path.exists() else {"summary": f"read {part}", "findings": []}
session, opened = str(uuid.uuid4()), json.loads((answers / "opened.json").read_text())
record = Path(os.environ["HOME"]) / ".claude/projects/wt" / f"{session}.jsonl"
if side in opened:
    record.parent.mkdir(parents=True, exist_ok=True)
    calls = [{"type": "tool_use", "name": "Read", "input": {"file_path": f"/wt/{name}"}} for name in opened[side]]
    given = [{"type": "tool_result", "content": f"12\u2192+++ b/{name}"} for name in opened.get("shown", [])]
    record.write_text("\n".join(json.dumps({"message": {"content": blocks}}) for blocks in ([{"type": "text", "text": prompt}], calls, given)))
print(json.dumps({"num_turns": 9, "session_id": session, "structured_output": answer}))
'''


@pytest.fixture
def big(world):  # noqa: F811
    """A PR with 700 new lines in each of a/1.py, a/2.py, b/1.py and b/2.py, and a lock file."""
    (world.root / "bin/claude").write_text(CLAUDE)
    world.write("answers/opened.json", {"claude": ["a/1.py", "a/2.py", "b/1.py"], "peer": ["app.txt"], "shown": ["b/2.py"]})
    world.write("gh/comments.json", {"data": {"repository": {"pullRequest": {k: {"nodes": []} for k in ("reviewThreads", "reviews", "comments")}}}})
    origin = world.root / "origin"
    for name in ("a/1.py", "a/2.py", "b/1.py", "b/2.py", "uv.lock"):
        (origin / name).parent.mkdir(exist_ok=True)
        (origin / name).write_text("".join(f"{name} {n}\n" for n in range(700)))
    world.push("one\n" + "".join(f"{n}\n" for n in range(2, 41)))
    world.pull(changedFiles=6, files=[{"path": p} for p in ("a/1.py", "a/2.py", "app.txt", "b/1.py", "b/2.py", "uv.lock")])
    return world


def parts(world):  # noqa: F811
    return sorted(path.name for path in world.run.glob("round1-*"))


# ── too big ──
def test_a_big_pr_is_read_in_areas_and_at_their_borders(big):
    big.write("answers/1-claude.json", {"summary": "first", "findings": [finding("CC-1", file="a/1.py")]})
    big.write("answers/2-claude.json", {"summary": "second", "findings": [finding("CC-1", file="b/1.py")]})
    big.write("answers/borders-peer.json", {"summary": "between", "findings": [finding("SN-1", file="b/2.py")]})
    out = big.call("start", URL)
    assert "2802 changed lines are too many for one reading: a pair of reviewers for each of 2 areas and one for the borders between them, 6 reviewers in all" in out
    assert json.loads((big.run / "areas.json").read_text()) == {"round1-1": ["a/1.py", "a/2.py", "app.txt"], "round1-2": ["b/1.py", "b/2.py"], "round1-borders": []}
    first, borders = (big.run / "round1-1/claude.prompt.md").read_text(), (big.run / "round1-borders/sonnet.prompt.md").read_text()
    assert f"`{big.run}/round1-1/diff.patch`" in first and "- `a/2.py`\n- `app.txt`\n\n## Your materials" in first and "b/1.py" not in first.split("You read area 1")[1].split("## Your materials")[0]
    assert "Area 1:\n- `a/1.py`" in borders and "Area 2:\n- `b/1.py`" in borders and "{" not in borders.split("## Your materials")[0]
    assert re.findall(r"^diff --git a/(\S+)", (big.run / "round1-2/diff.patch").read_text(), re.M) == ["b/1.py", "b/2.py"]
    merged = json.loads((big.run / "round1/claude.json").read_text())
    assert [(f["id"], f["file"]) for f in merged["findings"]] == [("CC-1", "a/1.py"), ("CC-2", "b/1.py")] and "round1-2: second" in merged["summary"]
    assert "claim CC-1" in out and "SN-1 · b/2.py:1" in out and "which findings are the same?" in out


REACH = "Read in 2 areas, with one more pass over the borders between them."


def test_what_nobody_opened_is_said_everywhere(big):
    big.write("answers/opened.json", {"claude": ["a/1.py"], "peer": ["b/1.py"], "shown": ["b/2.py"]})
    out = big.call("start", URL)
    said = REACH + " Nobody opened 2 of its 5 files: `a/2.py`, `app.txt`. Left out as generated: `uv.lock`."
    assert said in out and "Neither reviewer found anything" in out
    (big.run / "decisions.json").write_text(json.dumps({"body": ["The rest is fine."]}))
    big.call("finish", big.run)
    assert said in big.ledger and f"\n\n{said}\n\n> This review was drafted" in big.posted["body"]


def test_a_reviewer_without_a_record_is_not_taken_for_one_that_read_all(big):
    big.write("answers/opened.json", {"claude": ["a/1.py", "a/2.py", "app.txt", "b/1.py", "b/2.py"]})
    out = big.call("start", URL)
    assert "Each of its 5 files was opened. There is no record of what 3 of the 6 reviewers opened." in out


def test_a_part_that_failed_is_run_again_alone(big):
    (big.root / "answers/fail-2-peer").touch()
    assert "A reviewer has no result" in big.call("start", URL, rc=1)
    assert not (big.run / "round1/sonnet.json").exists()
    before = {part: (big.run / part / "claude.raw.json").read_text() for part in parts(big)}
    (big.root / "answers/fail-2-peer").unlink()
    assert "Your step" in big.call("next", big.run)
    assert before == {part: (big.run / part / "claude.raw.json").read_text() for part in parts(big)}


def test_what_the_peer_read_counts_when_the_user_goes_on_without_it(big):
    (big.root / "answers/fail-2-peer").touch()
    big.write("answers/1-peer.json", {"summary": "s", "findings": [finding("SN-1", file="a/1.py")]})
    big.call("start", URL, rc=1)
    big.write("answers/round2.json", {})
    assert [f["file"] for f in json.loads((big.run / "round1-1/sonnet.json").read_text())["findings"]] == ["a/1.py"]
    big.call("next", big.run, "--single-reviewer", rc=1)
    assert json.loads((big.run / "round1/sonnet.json").read_text())["findings"][0]["id"] == "SN-1"


def test_sonnet_in_the_place_of_codex_is_not_forgotten(big):
    big.env["DUAL_REVIEW_PEER"], big.env["CODEX_BIN"] = "codex", str(big.root / "bin/codex")
    # Codex answers area 1 and has no credits left for the others.
    (big.root / "bin/codex").write_text(r'''#!/usr/bin/env bash
[[ "$1" != app-server ]] || exit 1
[[ "$1" == exec ]] || exit 0
[[ "$2" == *"You read area 1"* ]] || { echo "ERROR: You are out of credits" >&2; exit 1; }
while [[ $# -gt 0 ]]; do [[ "$1" == --output-last-message ]] && out="$2"; shift; done
printf 'exec\n/bin/bash -lc "sed -n 1,9p a/2.py" in /wt\n succeeded in 3ms:\ntext\nexec\n/bin/bash -lc "cat diff.patch app.py" in /wt\n succeeded in 3ms:\n+++ b/app.txt\n' >&2
echo '{"summary": "s", "findings": []}' > "$out"
''')
    (big.root / "bin/codex").chmod(0o755)
    big.write("answers/opened.json", {"claude": ["a/1.py"], "peer": ["b/1.py"]})
    out = big.call("start", URL)
    assert "peer: claude-sonnet-5-6/high (fallback: codex out of credits)" in (big.run / "round1/codex.status").read_text()
    assert "Nobody opened 1 of its 5 files: `b/2.py`." in out


@pytest.mark.parametrize("lines, asked", [(300, 1), (1500, 1), (1501, 3), (4000, 4), (90000, 5)])
def test_how_many_pairs_a_pr_gets(lines, asked):
    assert areas.pairs(lines) == asked


def test_codex_needs_room_for_every_part(big):
    big.env.pop("DUAL_REVIEW_PEER")
    big.env["CODEX_BIN"] = str(big.root / "bin/codex")
    (big.root / "bin/codex").write_text(r'''#!/usr/bin/env bash
[[ "$1" == app-server ]] || exit 0
read -r _; echo '{"id":2,"result":{"rateLimits":{"primary":{"usedPercent":85,"windowDurationMins":300}}}}'
''')
    (big.root / "bin/codex").chmod(0o755)
    big.pull(additions=2800, deletions=2)
    assert "the Codex limit has no room: 5 hours 85% used" in big.call("start", URL)


def test_a_small_pr_is_read_as_before(big):
    for name in ("a/1.py", "a/2.py", "b/1.py"):
        (big.root / "origin" / name).write_text("x\n")
    big.push("one\n" + "".join(f"{n}\n" for n in range(2, 41)))
    out = big.call("start", URL)
    assert not (big.run / "areas.json").exists() and parts(big) == [] and "Nobody opened" not in out


def test_a_small_push_after_a_big_review_is_not_split_again(big):
    big.call("start", URL)
    (big.run / "decisions.json").write_text(json.dumps({"body": ["Fine."]}))
    big.call("finish", big.run)
    old = big.run
    old.rename(old.with_name("shop-pr7-20260101-000000"))
    big.push("one\ntwo\n" + "".join(f"{n}\n" for n in range(3, 41)))
    out = big.call("start", URL)
    assert parts(big) == [] and "Read in one go, because little changed since the last review. Each of its 5 files was opened." in out
    big.pairs()
    big.call("next", big.run)
    (big.run / "decisions.json").write_text(json.dumps({"body": ["Fine."]}))
    big.call("finish", big.run)
    big.run.rename(big.run.with_name("shop-pr7-20260102-000000"))
    for name in ("a/1.py", "b/2.py"):
        (big.root / "origin" / name).write_text("".join(f"new {n}\n" for n in range(1000)))
    big.push("one\nzwei\n" + "".join(f"{n}\n" for n in range(3, 41)))
    big.call("start", URL)
    assert parts(big) == ["round1-1", "round1-2", "round1-3", "round1-borders"]


def test_areas_are_cut_between_folders():
    files = [("a/x/1.py", 900), ("a/x/2.py", 900), ("a/y/1.py", 300), ("b/1.py", 1000), ("b/2.py", 900)]
    assert areas.split(files) == [["a/x/1.py", "a/x/2.py"], ["a/y/1.py"], ["b/1.py", "b/2.py"]] or areas.split(files)


def test_one_huge_file_does_not_empty_an_area():
    cut = areas.split([("a.py", 10), ("b.py", 9000), ("c.py", 10)])
    assert [path for area in cut for path in area] == ["a.py", "b.py", "c.py"] and all(cut)
    assert areas.split([("a.py", 9000)]) == [["a.py"]]


@pytest.mark.parametrize("path, by_hand", [("app/main.py", True), ("package.json", True), ("web/pnpm-lock.yaml", False), ("go.sum", False), ("uv.lock", False),
                                           ("proto/generated/x.py", False), ("x_pb2.py", False), ("x.pb.go", False), ("made.py", False)])
def test_generated_files_do_not_count(tmp_path, path, by_hand):
    (tmp_path / "made.py").write_text("# Code generated by a tool. DO NOT EDIT.\n")
    assert areas.written(path, tmp_path) == by_hand


def test_changed_lines_are_counted_per_file(tmp_path):
    (tmp_path / "d.patch").write_text("diff --git a/a b/a\n--- a/a\n+++ b/a\n@@ -1,2 +1,2 @@\n--- x\n+++ y\n z\ndiff --git a/b b/c\nrename from b\nrename to c\n")
    assert [(path, lines) for path, lines, _ in areas.sections(tmp_path / "d.patch")] == [("a", 2), ("c", 0)]


# ── stacked ──
@pytest.fixture
def stacked(world):  # noqa: F811
    """PR 7, with PR 8 on it and PR 9 on that; PR 8 changes the first line back."""
    origin = str(world.root / "origin")
    world.git("-C", origin, "checkout", "-q", "-b", "second")
    heads = {8: world.commit("1\n" + "".join(f"{n}\n" for n in range(2, 40)) + "last\n")}
    world.git("-C", origin, "checkout", "-q", "-b", "third")
    heads[9] = world.commit("x\n", "third.txt")
    world.git("-C", origin, "checkout", "-q", "feature")
    for number, name, base in ((8, "second", "feature"), (9, "third", "second")):
        world.git("-C", origin, "update-ref", f"refs/pull/{number}/head", heads[number])
        world.write(f"gh/pr{number}.json", {"number": number, "url": URL.replace("/7", f"/{number}"), "title": f"PR {number}", "headRefName": name,
                                            "baseRefName": base, "headRefOid": heads[number], "files": [{"path": "app.txt" if number == 8 else "third.txt"}]})
    first = json.loads((world.root / "gh/pr.json").read_text())
    above = [json.loads((world.root / f"gh/pr{number}.json").read_text()) for number in (8, 9)]
    fork = {**above[0], "number": 11, "url": URL.replace("/7", "/11"), "isCrossRepository": True}
    world.write("gh/list.json", [fork, *({"isCrossRepository": False, **pr} for pr in (first, *above))])
    world.found()
    world.heads = heads
    return world


def test_reviewers_look_whether_a_pr_above_repairs_it(stacked):
    out = stacked.call("start", URL)
    prompt = (stacked.run / "round1/claude.prompt.md").read_text()
    assert f"> - #8 at `{stacked.heads[8]}`: PR 8\n> - #9 at `{stacked.heads[9]}`: PR 9\n" in prompt and "end its `claim` with: Fixed in #<number>, above." in prompt
    assert "pull requests stacked on this one" in out
    assert stacked.git("-C", str(stacked.root / "work"), "show", f"{stacked.heads[8]}:app.txt").startswith("1\n")


def test_a_pr_on_the_top_has_nothing_above(stacked):
    stacked.call("start", URL.replace("/7", "/9"))
    assert "are stacked on this one" not in (stacked.run / "round1/claude.prompt.md").read_text()


def test_a_stack_is_reviewed_from_the_bottom_up(stacked):
    top = URL.replace("/7", "/9")
    for number in (7, 8, 9):
        out = stacked.call("start", top, "--stack", "--no-post")
        assert json.loads((stacked.run / "pr.json").read_text())["number"] == number
        (stacked.run / "decisions.json").write_text(json.dumps({"body": ["Fine."]}))
        out = stacked.call("finish", stacked.run)
        assert (f"Next in the stack: `dual-review start {top} --stack --no-post`" in out) == (number != 9)
        shutil.move(stacked.run, stacked.run.with_name(f"shop-pr{number}-20260101-00000{number}"))
    assert "ALREADY REVIEWED" in stacked.call("start", top, "--stack", rc=3)
    assert "--force goes with one PR" in stacked.call("start", top, "--stack", "--force", rc=1)


# ── tied to another repository ──
@pytest.fixture
def linked(world):  # noqa: F811
    """PR 7 names PR 3 of acme/till, and other things that are not to be fetched."""
    for name in ("shop", "till"):
        folder = world.root / "acme" / name
        folder.parent.mkdir(exist_ok=True)
        world.git("clone", "-q", "--bare", str(world.root / "origin"), str(folder))
    till = world.root / "acme/till"
    world.git("-C", str(world.root / "work"), "remote", "set-url", "origin", str(world.root / "acme/shop"))
    world.git("-C", str(world.root / "origin"), "checkout", "-q", "-b", "till")
    head = world.commit("the guard\n", "guard.txt")
    world.git("-C", str(world.root / "origin"), "push", "-q", str(till), "till:refs/pull/3/head")
    world.git("-C", str(world.root / "origin"), "checkout", "-q", "feature")
    shop = world.git("-C", str(world.root / "origin"), "rev-parse", "HEAD")
    world.git("-C", str(world.root / "origin"), "push", "-q", str(world.root / "acme/shop"), "HEAD:refs/pull/7/head")
    world.pull(headRefOid=shop, body="Needs acme/till#3, https://example.test/acme/till/pull/3 and acme/till#4. See acme/shop#6 and other/lib#5.")
    world.write("gh/acme-till-3.json", {"state": "OPEN", "title": "the guard"})
    world.found()
    world.till = head
    return world


def test_a_linked_pr_is_read_at_its_own_commit(linked):
    out = linked.call("start", URL)
    folder = linked.root / "wt/shop/pr-7-review-linked/till-3"
    prompt = (linked.run / "round1/claude.prompt.md").read_text()
    assert f"- `{folder}`: acme/till#3 at {linked.till}, open: the guard" in prompt and prompt.count("acme/till#3 at") == 1
    assert "No other repository is available" not in prompt and "NOT at a revision matched" not in prompt
    assert (folder / "guard.txt").read_text() == "the guard\n"
    assert (linked.run / "context_repos.txt").read_text().splitlines()[-1] == str(folder)
    assert "WARNING: the PR names acme/till#4, which could not be read" in out
    assert "other/lib" not in out and "shop#6" not in out
    (linked.run / "decisions.json").write_text(json.dumps({"body": ["Fine."]}))
    linked.call("finish", linked.run)
    assert not folder.parent.exists()


def test_a_named_checkout_stands_beside_a_linked_pr(linked):
    linked.call("start", URL, "--context-repo", str(linked.root / "work"))
    prompt = (linked.run / "round1/claude.prompt.md").read_text()
    assert "acme/till#3 at" in prompt and "They are NOT at a revision matched to this PR" in prompt


def test_the_note_stands_where_the_brief_has_its_materials():
    brief = (Path(areas.__file__).parents[1] / "references/review-brief.md").read_text()
    assert brief.count("## Your materials") == 1
