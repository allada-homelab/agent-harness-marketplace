"""Pull requests that one pair of reviewers cannot read alone: too big, stacked, or tied to one in another repository."""

import json
import re
import shutil
import sys
from pathlib import Path

import pytest
from test_dual_review_command import MODULE, URL, blocking, finding, saved, verdict, world  # noqa: F401  (fixtures)

sys.dont_write_bytecode = True  # another test reads every file of the skill as text
sys.path.insert(0, str(MODULE / "skills/dual-agent-pr-review/scripts"))
import areas  # noqa: E402
import test_reviewers  # noqa: E402

# A reviewer that answers each part of round 1 on its own and leaves the record that Claude Code keeps of its calls.
CLAUDE = r'''#!/usr/bin/env python3
import json, os, re, sys, uuid
from pathlib import Path
if sys.argv[1:] == ["auth", "status"]: sys.exit(print('{"loggedIn": true}'))
prompt, model = sys.argv[2], sys.argv[sys.argv.index("--model") + 1]
side, area = "sonnet" if "sonnet" in model else "opus", re.search(r"You read area (\d)", prompt)
part = area[1] if area else "borders" if "You read only the borders" in prompt else "all"
answers = Path(os.environ["ANSWERS"])
path = answers / f"{part}-{side}.json"
if (answers / f"fail-{part}-{side}").exists(): sys.exit("no answer")
answer = json.loads(path.read_text()) if path.exists() else {"summary": f"read {part}", "findings": []}
session, opened = str(uuid.uuid4()), json.loads((answers / "opened.json").read_text())
record = Path(os.environ["HOME"]) / ".claude/projects/wt" / f"{session}.jsonl"
if side in opened:
    record.parent.mkdir(parents=True, exist_ok=True)
    calls = [{"type": "tool_use", "name": "Read", "input": {"file_path": f"{os.getcwd()}/{name}"}} for name in opened[side]]
    calls.append({"type": "tool_use", "name": "StructuredOutput", "input": {"summary": "I did not open b/2.py or web/b/1.py."}})
    given = [{"type": "tool_result", "content": f"12\u2192+++ b/{name}\n13\u2192more"} for name in opened.get("shown", [])]
    record.write_text("\n".join(json.dumps({"message": {"content": content}}) for content in (prompt, calls, given)) + '\n{"type": "summary"}')
print(json.dumps({"num_turns": 9, "session_id": session, "structured_output": answer}))
'''


@pytest.fixture
def big(world):  # noqa: F811
    """A PR with 700 new lines in each of a/1.py, a/2.py, b/1.py and b/2.py, and a lock file."""
    (world.root / "bin/claude").write_text(CLAUDE)
    world.write("answers/opened.json", {"opus": ["a/1.py", "a/2.py", "b/1.py"], "sonnet": ["app.txt"], "shown": ["b/2.py"]})
    world.write("gh/comments.json", {"data": {"repository": {"pullRequest": {k: {"nodes": []} for k in ("reviewThreads", "reviews", "comments")}}}})
    origin = world.root / "origin"
    for name in ("a/1.py", "a/2.py", "b/1.py", "b/2.py", "uv.lock"):
        (origin / name).parent.mkdir(exist_ok=True)
        (origin / name).write_text("".join(f"{name} {n}\n" for n in range(700)))
    world.push("one\n" + "".join(f"{n}\n" for n in range(2, 41)))
    listed(world, "a/1.py", "a/2.py", "app.txt", "b/1.py", "b/2.py", "uv.lock")
    return world


def listed(world, *paths):  # noqa: F811
    world.pull(changedFiles=len(paths), files=[{"path": path, "additions": 700, "deletions": 0} for path in paths])


def finish(world):  # noqa: F811
    (world.run / "decisions.json").write_text(json.dumps({"body": ["Fine."]}))
    return world.call("finish", world.run)


def answer_later(world, number, version=1):  # noqa: F811
    """Puts the run away under an old name, so that the next one is a review after it."""
    world.run.rename(world.run.with_name(f"shop-pr{number}-2026010{version}-000000"))


def parts(world):  # noqa: F811
    return sorted(path.name for path in world.run.glob("round1-*"))


# ── too big ──
def test_a_big_pr_is_read_in_areas_and_at_their_borders(big):
    big.write("answers/1-opus.json", {"summary": "first", "findings": [finding("A-1", file="a/1.py")]})
    big.write("answers/2-opus.json", {"summary": "second", "findings": [finding("A-1", file="b/1.py")]})
    big.write("answers/borders-sonnet.json", {"summary": "between", "findings": [finding("B-1", file="b/2.py")]})
    out = big.call("start", URL)
    assert "2802 changed lines are too many for one reading: opus and sonnet for each of 2 areas and for the borders between them, 6 reviewers in all" in out
    assert json.loads((big.run / "areas.json").read_text()) == {"round1-1": ["a/1.py", "a/2.py", "app.txt"], "round1-2": ["b/1.py", "b/2.py"], "round1-borders": []}
    first, borders = (big.run / "round1-1/opus.prompt.md").read_text(), (big.run / "round1-borders/sonnet.prompt.md").read_text()
    assert f"`{big.run}/round1-1/diff.patch`" in first and "- `a/2.py`\n- `app.txt`\n\n## Your materials" in first and "b/1.py" not in first.split("You read area 1")[1].split("## Your materials")[0]
    assert "Area 1:\n- `a/1.py`" in borders and "Area 2:\n- `b/1.py`" in borders and "{" not in borders.split("## Your materials")[0]
    assert re.findall(r"^diff --git a/(\S+)", (big.run / "round1-2/diff.patch").read_text(), re.M) == ["b/1.py", "b/2.py"]
    merged = json.loads((big.run / "round1/opus.json").read_text())
    assert [(f["id"], f["file"]) for f in merged["findings"]] == [("A-1", "a/1.py"), ("A-2", "b/1.py")] and "round1-2: second" in merged["summary"]
    assert "claim A-1" in out and "B-1 · b/2.py:1" in out and "which findings are the same?" in out


REACH = "Read in 2 areas, with one more pass over the borders between them."


def test_what_nobody_opened_is_said_everywhere(big):
    big.write("answers/opened.json", {"opus": ["a/1.py", "old/app.txt"], "sonnet": ["b/1.py"], "shown": ["b/2.py"]})
    out = big.call("start", URL)
    said = REACH + " Nobody opened 2 of its 5 files: `a/2.py`, `app.txt`. Left out, as generated or without changed lines: 1 files, `uv.lock`."
    assert said in out and "No reviewer found anything" in out
    (big.run / "decisions.json").write_text(json.dumps({"body": ["Checked the names."]}))
    out = big.call("finish", big.run)
    assert said in big.ledger and f"\n\n{said}\n\n> This review was drafted" in big.posted["body"]
    assert "LGTM" not in big.posted["body"] and "found no issues in the files that were opened" in big.posted["body"]
    assert "0 comments · recommend: comment" in out


def test_all_opened_can_be_approved(big):
    out = big.call("start", URL)
    assert REACH + " Each of its 5 files was opened." in out
    (big.run / "decisions.json").write_text(json.dumps({"body": ["Checked the names."]}))
    assert "recommend: approve" in big.call("finish", big.run) and big.posted["body"].startswith("LGTM.")


def test_a_reviewer_without_a_record_is_not_taken_for_one_that_read_all(big):
    big.write("answers/opened.json", {"opus": ["a/1.py", "a/2.py", "app.txt", "b/1.py"]})
    out = big.call("start", URL)
    assert "Nobody opened 1 of its 5 files, as far as the records of 3 of the 6 reviewers show: `b/2.py`." in out


def test_a_part_that_failed_is_run_again_alone(big):
    (big.root / "answers/fail-2-sonnet").touch()
    assert "A reviewer has no result" in big.call("start", URL, rc=1)
    assert not (big.run / "round1/sonnet.json").exists()
    before = {part: (big.run / part / "opus.raw.json").read_text() for part in parts(big)}
    (big.root / "answers/fail-2-sonnet").unlink()
    assert "Your step" in big.call("next", big.run)
    assert before == {part: (big.run / part / "opus.raw.json").read_text() for part in parts(big)}


def test_a_part_with_one_reader_is_named(big):
    for part in ("2", "borders"):
        (big.root / f"answers/fail-{part}-sonnet").touch()
    big.write("answers/1-sonnet.json", {"summary": "s", "findings": [finding("B-1", file="a/1.py", severity="non-blocking", action="follow-up")]})
    big.call("start", URL, rc=1)
    out = big.call("next", big.run, "--without", "sonnet")
    assert REACH + " Only one reviewer read area 2 (2 files), the borders." in out
    assert [f["file"] for f in json.loads((big.run / "round1/sonnet.json").read_text())["findings"]] == ["a/1.py"]


# Codex answers area 1 and has no credits left for the others. Its log has the whole output, its session what the model got of it.
CODEX = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
if sys.argv[1] == "app-server": sys.exit(1)
if sys.argv[1] != "exec": sys.exit(0)
if not any("You read area 1" in arg for arg in sys.argv): sys.exit("ERROR: You are out of credits")
Path(sys.argv[sys.argv.index("--output-last-message") + 1]).write_text('{"summary": "s", "findings": []}')
asked, given, whole = "sed -n 1,9p a/2.py; cat diff.patch", "+++ b/app.txt\\n+x …9 tokens truncated…", "+++ b/app.txt\n+x\n+++ b/b/2.py\n+x"
print(f"OpenAI Codex\nsession id: 01-ab\n--------\nexec\n/bin/bash -lc '{asked}' in /wt\n succeeded in 3ms:\n{whole}", file=sys.stderr)
record = Path(os.environ["HOME"]) / ".codex/sessions/2026/01/02/rollout-2026-01-02T00-00-00-01-ab.jsonl"
if os.environ.get("NO_RECORD"): sys.exit(0)
record.parent.mkdir(parents=True, exist_ok=True)
record.write_text("\n".join(json.dumps({"payload": payload}) for payload in (
    {"id": "01-ab"}, {"type": "message", "content": [{"type": "input_text", "text": "+++ b/b/2.py"}]},
    {"type": "function_call", "arguments": json.dumps({"cmd": asked})}, {"type": "function_call_output", "output": given})))
'''


@pytest.mark.parametrize("record", [True, False])
def test_codex_opened_what_it_was_given_not_what_a_command_printed(big, record):
    big.settings('order = ["opus", "codex", "sonnet"]\n[reviewer.codex]\nmin_lines = 0')
    big.env["CODEX_BIN"] = str(big.root / "bin/codex")
    big.env.update({} if record else {"NO_RECORD": "1"})
    (big.root / "bin/codex").write_text(CODEX)
    (big.root / "bin/codex").chmod(0o755)
    big.write("answers/opened.json", {"opus": ["a/1.py"], "sonnet": ["b/1.py"]})
    out = big.call("start", URL)
    assert "ok — by sonnet, sonnet/high: codex is out of quota" in (big.run / "round1/codex.status").read_text()
    assert ("Nobody opened 1 of its 5 files: `b/2.py`." if record
            else "Nobody opened 3 of its 5 files, as far as the records of 5 of the 6 reviewers show: `a/2.py`, `app.txt`, `b/2.py`.") in out


# agy and pi, by the name they are called with. Each keeps the record of its calls in its own events. Area 1 is given the diff of
# a/1.py and a/2.py: agy asks for all of it and gets 800 lines, and its events never say what a read gave back.
STREAMS = r'''#!/usr/bin/env python3
import json, os, re, sys
def say(**event): print(json.dumps(event, ensure_ascii=False))
def end(role, text): say(type="message_end", message={"role": role, "content": [{"type": "text", "text": text}], "stopReason": "stop"})
def pi(path, given):
    say(type="tool_execution_start", toolCallId=path, toolName="read", args={"path": path})
    say(type="tool_execution_end", toolCallId=path, toolName="read", result={"content": [{"type": "text", "text": given}]}, isError=False)
def agy(path, size, **lines):
    step = {"step_index": len(path), "step_type": "tool", "tool_name": "read_file", "tool_info": {"name": "read_file", "parameters": {"Path": path, **lines}}}
    say(event="step_update", step_update={**step, "state": "ACTIVE"})
    step["tool_info"]["output"] = size
    say(event="step_update", step_update={**step, "state": "DONE"})
tool, prompt, answer = os.path.basename(sys.argv[0]), " ".join(sys.argv), {"summary": "s", "findings": []}
if "Reply with the single word OK" in prompt: answer = "OK"
area = re.search(r"You read area (\d).*?`(\S+/diff\.patch)`", prompt, re.S)
if tool == "pi":
    end("user", prompt)  # it names every file, and that opens none
    pi("a/1.py", "x")
    if area: pi(area[2], "\u2028+++ b/a/2.py\n+x") if area[1] == "1" else pi("b/1.py", "x")
    end("assistant", answer if answer == "OK" else json.dumps(answer))
else:
    agy(f"{os.getcwd()}/README.md", "3 lines, 9 bytes")
    if area: agy(area[2], "1500 lines, 9 bytes", **({} if area[1] == "1" else {"StartLine": 2, "EndLine": 700}))
    say(event="result", result={"status": "SUCCESS", "response": str(answer), "structured_output": answer})
'''


@pytest.mark.parametrize("tool", ["pi", "agy"])
def test_agy_and_pi_opened_what_their_events_say(big, tool):
    big.settings(f'order = ["one", "sonnet"]\n[reviewer.one]\ntool = "{tool}"\nmodel = "server/m"')
    big.env[f"{tool.upper()}_BIN"] = str(big.root / "bin" / tool)
    (big.root / "bin" / tool).write_text(STREAMS)
    (big.root / "bin" / tool).chmod(0o755)
    big.write("answers/opened.json", {"sonnet": []})
    assert REACH + " Nobody opened 2 of its 5 files: `app.txt`, `b/2.py`." in big.call("start", URL)


@pytest.mark.parametrize("lines, asked", [(300, 1), (1500, 1), (1501, 3), (4000, 4), (90000, 5)])
def test_how_often_each_reviewer_is_started(lines, asked):
    assert areas.parts_for(lines) == asked


@pytest.mark.parametrize("lock_lines, why, rc", [(0, "not used: codex: the Codex limit has no room: 5 hours 85% used", 0), (2000, "opus and codex for each of 2 areas", 1)])
def test_codex_needs_room_for_every_part(big, lock_lines, why, rc):
    big.settings('order = ["opus", "codex", "sonnet"]')
    big.env["CODEX_BIN"] = str(big.root / "bin/codex")
    (big.root / "bin/codex").write_text(r'''#!/usr/bin/env bash
[[ "$1" == app-server ]] || exit 0
read -r _; echo '{"id":2,"result":{"rateLimits":{"primary":{"usedPercent":85,"windowDurationMins":300}}}}'
''')
    (big.root / "bin/codex").chmod(0o755)
    big.pull(additions=2800, deletions=2, files=[{"path": "uv.lock", "additions": lock_lines, "deletions": 0}, {"path": "app.txt", "additions": 1, "deletions": 1}])
    assert why in big.call("start", URL, rc=rc)


def test_a_small_pr_is_read_as_before(big):
    for name in ("a/1.py", "a/2.py", "b/1.py"):
        (big.root / "origin" / name).write_text("x\n")
    big.push("one\n" + "".join(f"{n}\n" for n in range(2, 41)))
    out = big.call("start", URL)
    assert not (big.run / "areas.json").exists() and parts(big) == [] and "Nobody opened" not in out


def test_only_a_big_push_after_a_big_review_is_split_again(big):
    big.call("start", URL)
    finish(big)
    answer_later(big, 7)
    big.push("one\ntwo\n" + "".join(f"{n}\n" for n in range(3, 41)))
    big.call("start", URL)
    assert parts(big) == [] and not (big.run / "areas.json").exists()
    big.pairs()
    big.call("next", big.run)
    finish(big)
    answer_later(big, 7, 2)
    for name in ("a/1.py", "b/2.py"):
        (big.root / "origin" / name).write_text("".join(f"new {n}\n" for n in range(1000)))
    big.push("one\nzwei\n" + "".join(f"{n}\n" for n in range(3, 41)))
    big.call("start", URL)
    assert parts(big) == ["round1-1", "round1-2", "round1-3", "round1-borders"]


def test_a_push_that_wrote_nothing_is_not_split_again(big):
    big.call("start", URL)
    finish(big)
    answer_later(big, 7)
    big.push("a new lock\n", "uv.lock")
    big.call("start", URL)
    assert parts(big) == [] and "uv.lock" in (big.run / "delta.patch").read_text()


def test_a_moved_head_with_the_same_content_is_not_split_again(big):
    big.call("start", URL)
    finish(big)
    answer_later(big, 7)
    origin = str(big.root / "origin")
    big.git("-C", origin, "commit", "-q", "--amend", "-m", "another message")
    head = big.git("-C", origin, "rev-parse", "HEAD")
    big.git("-C", origin, "update-ref", "refs/pull/7/head", head)
    big.pull(headRefOid=head)
    big.call("start", URL, "--force")
    assert parts(big) == [] and (big.run / "delta.patch").read_text() == ""


def test_the_same_commit_reviewed_again_by_force_is_split(big):
    big.call("start", URL)
    finish(big)
    answer_later(big, 7)
    big.call("start", URL, "--force")
    assert parts(big) == ["round1-1", "round1-2", "round1-borders"]


def every_area_has_its_own_diff(world):  # noqa: F811
    for part, files in json.loads((world.run / "areas.json").read_text()).items():
        diff = world.run / part / "diff.patch"
        assert files == [] or sorted(set(re.findall(r"^diff --git a/(\S+)", diff.read_text(), re.M))) == sorted(files)


def test_a_file_that_became_a_link_does_not_shift_the_others(big):
    path = big.root / "origin/app.txt"
    path.unlink()
    path.symlink_to("a/1.py")
    big.git("-C", str(big.root / "origin"), "add", "-A")
    big.push("x\n", "z.py")
    listed(big, "a/1.py", "a/2.py", "app.txt", "b/1.py", "b/2.py", "uv.lock", "z.py")
    big.call("start", URL)
    every_area_has_its_own_diff(big)


def test_the_users_git_settings_change_nothing(big):
    (big.root / "order").write_text("b/*\n")
    big.git("config", "--global", "diff.orderFile", str(big.root / "order"))
    big.git("config", "--global", "diff.noprefix", "true")
    big.call("start", URL)
    every_area_has_its_own_diff(big)
    finish(big)
    answer_later(big, 7)
    big.push("a new lock\n", "uv.lock")
    big.call("start", URL)
    assert "diff --git a/uv.lock b/uv.lock" in (big.run / "delta.patch").read_text() and parts(big) == []


def test_a_diff_that_does_not_fit_the_list_of_files_is_not_split(big):
    big.call("start", URL)
    run = areas.Path(big.run)
    shutil.rmtree(run / "round1")
    (run / "areas.json").unlink()
    (run / "changed_files.txt").write_text("a/1.py\na/2.py\napp.txt\nb/1.py\nb/2.py\n")

    class Same:
        dir, worktree, sides = run, "/wt/none", ["opus", "sonnet"]
        status = staticmethod(lambda name, side: "")
    areas.plan(Same)
    assert not (run / "areas.json").exists()


def test_what_only_moved_is_left_out_and_long_lists_are_cut(big):
    origin = big.root / "origin"
    for n in range(8):
        (origin / f"empty{n}.py").touch()
    big.git("-C", str(origin), "add", "-A")
    big.push("one\nzwei\n" + "".join(f"{n}\n" for n in range(3, 41)))
    listed(big, "a/1.py", "a/2.py", "app.txt", "b/1.py", "b/2.py", *(f"empty{n}.py" for n in range(8)), "uv.lock")
    out = big.call("start", URL)
    assert "Each of its 5 files was opened. Left out, as generated or without changed lines: 9 files, `empty0.py`, `empty1.py`, `empty2.py`, `empty3.py`, `empty4.py` and 4 more." in out


@pytest.mark.parametrize("files, cut", [
    ([("a/x/1", 700), ("a/x/2", 800), ("a/y/1", 600), ("a/y/2", 600), ("b/1", 900), ("b/2", 400)], [["a/x/1", "a/x/2"], ["a/y/1", "a/y/2"], ["b/1", "b/2"]]),
    ([("a/1", 1200), ("b/1", 300), ("b/2", 1500)], [["a/1"], ["b/1", "b/2"]]),
    ([("a/1", 2900), ("b/1", 50), ("b/2", 50)], [["a/1"], ["b/1", "b/2"]]),
])
def test_areas_are_cut_between_folders_where_one_ends_near(files, cut):
    assert areas.split(files) == cut


def test_one_huge_file_does_not_empty_an_area():
    cut = areas.split([("a.py", 10), ("b.py", 9000), ("c.py", 10)])
    assert [path for area in cut for path in area] == ["a.py", "b.py", "c.py"] and all(cut)
    assert areas.split([("a.py", 9000)]) == [["a.py"]]


@pytest.mark.parametrize("path, by_hand", [("app/main.py", True), ("package.json", True), ("web/pnpm-lock.yaml", False), ("go.sum", False), ("uv.lock", False),
                                           ("proto/generated/x.py", False), ("x_pb2.py", False), ("x.pb.go", False), ("made.py", False),
                                           ("vendor/order.py", True), ("notes.py", True)])
def test_generated_files_do_not_count(tmp_path, path, by_hand):
    (tmp_path / "made.py").write_text("# Code generated by a tool. DO NOT EDIT.\n")
    (tmp_path / "notes.py").write_text("# The auto-generated ids are not used here.\n")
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
    for number in (11, 12, 13):
        world.git("-C", origin, "update-ref", f"refs/pull/{number}/head", heads[8])
    fork = {**above[0], "number": 11, "url": URL.replace("/7", "/11"), "isCrossRepository": True}
    release = {**above[0], "number": 50, "url": URL.replace("/7", "/50"), "title": "release", "headRefName": "main", "baseRefName": "production"}
    world.write("gh/pr50.json", release)
    other = {**above[0], "number": 12, "url": URL.replace("/7", "/12"), "title": "on main", "headRefName": "other", "baseRefName": "main"}
    back = {**above[0], "number": 13, "url": URL.replace("/7", "/13"), "title": "main into feature", "headRefName": "main"}
    world.write("gh/list.json", [fork, *({"isCrossRepository": False, **pr} for pr in (first, release, other, *above, back))])
    world.found()
    world.heads = heads
    return world


def test_reviewers_look_whether_a_pr_above_repairs_it(stacked):
    out = stacked.call("start", URL)
    prompt = (stacked.run / "round1/opus.prompt.md").read_text()
    # Not the fork's #11, nor #7 itself and #12, which stand on main like nearly every PR.
    assert re.findall(r"^> - #(\d+) at `(\w+)`", prompt, re.M) == [("8", stacked.heads[8]), ("13", stacked.heads[8]), ("9", stacked.heads[9])]
    assert "end its `claim` with: Fixed in #<number>, above." in prompt
    assert "pull requests stacked on this one" in out
    assert stacked.git("-C", str(stacked.root / "work"), "show", f"{stacked.heads[8]}:app.txt").startswith("1\n")


def test_a_pr_on_the_top_has_nothing_above(stacked):
    stacked.call("start", URL.replace("/7", "/9"))
    assert "are stacked on this one" not in (stacked.run / "round1/opus.prompt.md").read_text()


def test_a_stack_is_reviewed_from_the_bottom_up(stacked):
    top = URL.replace("/7", "/9")
    for number in (7, 8, 9):
        out = stacked.call("start", top, "--stack", "--no-post", "--defaults", "--task", "only the names")
        assert json.loads((stacked.run / "pr.json").read_text())["number"] == number
        (stacked.run / "decisions.json").write_text(json.dumps({"body": ["Fine."]}))
        out = stacked.call("finish", stacked.run)
        assert (f"Next in the stack: `dual-review start {top} --stack --no-post --defaults --task 'only the names'`" in out) == (number != 9)
        shutil.move(stacked.run, stacked.run.with_name(f"shop-pr{number}-20260101-00000{number}"))
    assert "ALREADY REVIEWED" in stacked.call("start", top, "--stack", rc=3)
    assert "--force and --since go with one PR" in stacked.call("start", top, "--stack", "--force", rc=1)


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
    folder = Path(f"{linked.checkout(linked.run)}-linked/till-3")
    prompt = (linked.run / "round1/opus.prompt.md").read_text()
    assert f"- `{folder}`: acme/till#3 at {linked.till}, open: the guard" in prompt and prompt.count("acme/till#3 at") == 1
    assert "No other repository is available" not in prompt and "NOT at a revision matched" not in prompt
    assert (folder / "guard.txt").read_text() == "the guard\n"
    assert (linked.run / "context_repos.txt").read_text().splitlines()[-1] == str(folder)
    assert "WARNING: the PR names acme/till#4, which could not be read" in out
    assert "other/lib" not in out and "shop#6" not in out
    (linked.run / "decisions.json").write_text(json.dumps({"body": ["Fine."]}))
    linked.call("finish", linked.run)
    assert not folder.parent.exists()


def test_a_linked_pr_that_was_tidied_away_is_left_out_and_named(linked):
    linked.found([finding("A-1")])
    linked.call("start", URL, rc=1)  # nobody answers round 2 yet
    folder = Path(f"{linked.checkout(linked.run)}-linked/till-3")
    shutil.rmtree(linked.checkout(linked.run))
    shutil.rmtree(folder.parent)
    linked.argue(2, "sonnet", verdict("A-1", "CONFIRM", "blocking"))
    claude = linked.root / "bin/claude"
    claude.write_text(claude.read_text().replace("prompt, model", "print(sys.argv, file=sys.stderr)\nprompt, model", 1))
    out = linked.call("next", linked.run)
    assert f"WARNING: tidied away since the start, so the reviewers go on without it: {folder}\n" in out and "Your step: decide" in out
    assert "--add-dir" in (given := (linked.run / "round2/sonnet.log").read_text()) and str(folder) not in given


def test_three_linked_prs_are_read_and_the_rest_is_named(linked):
    linked.pull(body=" ".join(f"acme/till#{n}" for n in range(3, 9)))
    out = linked.call("start", URL)
    assert "not read, because at most three are and none for a PR from a fork: acme/till#6 acme/till#7 acme/till#8" in out
    assert "acme/till#5, which could not be read" in out and "acme/till#6, which" not in out


def test_a_stranger_cannot_have_another_repository_read(linked):
    linked.pull(isCrossRepository=True)
    out = linked.call("start", URL)
    assert "none for a PR from a fork: acme/till#3 acme/till#4" in out
    assert "acme/till#3 at" not in (linked.run / "round1/opus.prompt.md").read_text() and not Path(f"{linked.checkout(linked.run)}-linked").exists()


def test_a_named_checkout_stands_beside_a_linked_pr(linked):
    linked.call("start", URL, "--context-repo", str(linked.root / "work"))
    prompt = (linked.run / "round1/opus.prompt.md").read_text()
    assert "acme/till#3 at" in prompt and "They are NOT at a revision matched to this PR" in prompt


def test_the_note_stands_where_the_brief_has_its_materials():
    brief = (Path(areas.__file__).parents[1] / "references/review-brief.md").read_text()
    assert brief.count("## Your materials") == 1


def test_the_reserve_cannot_give_up_what_the_side_itself_found_in_an_area(big):
    """Opus reads area 1 and runs out, so the reserve reads the rest and answers for it later."""
    big.settings('order = ["opus", "codex", "sonnet"]\n[reviewer.codex]\nmin_lines = 0\nfirst_review_only = false')
    codex = big.root / "bin/codex"
    codex.write_text(test_reviewers.CODEX)
    codex.chmod(0o755)
    big.env["CODEX_BIN"] = str(codex)
    claude, empty = big.root / "bin/claude", json.dumps({"is_error": True, "num_turns": 1, "result": "You've hit your limit"})
    claude.write_text(claude.read_text().replace("answers = Path(", f"if side == 'opus' and part != '1': sys.exit(print({empty!r}) or 1)\n"
                                                 "if 'Round 3' in prompt: part = 'round3'\nanswers = Path(", 1))
    big.write("answers/1-opus.json", {"summary": "s", "findings": [finding("A-1", file="a/1.py")]})
    big.write("answers/codex-round2.json", {"verdicts": [verdict("A-1", "REJECT", "none")], "withdrawn": [], "notes": ""})
    big.write("answers/round3-sonnet.json", {"verdicts": [], "withdrawn": ["A-1"], "notes": ""})
    out = big.call("start", URL)
    assert "### A-1 · blocking, disputed" in out and "The reserve gave this up in the place of opus" in out
