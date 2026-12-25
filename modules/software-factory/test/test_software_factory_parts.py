"""scripts/parts.py: which parts run, what is wrong with the others, and one round of a part's program.

The programs here are small ones of the tests: each prints what a test wants it to, and notes what it was told."""
import json
import os
import signal
import time

import pytest

PULL = "https://github.com/octocat/hello/pull/7"
READ = """contract = 1
about = "Tickets of one team"
[read]
run = ["python3", "read.py"]
gives = ["items"]
calls = { "Example Tracker" = ["ListIssues", "GetIssue"] }
key = '[A-Z]+-\\d+'
"""
LIVE = 'contract = 1\nabout = "What runs"\n[live]\nrun = ["python3", "live.py"]\n'
SAYS = """import json, os, sys
from pathlib import Path
Path("told.json").write_text(json.dumps({"ask": json.load(sys.stdin), "env": dict(os.environ)}))
print(json.dumps(json.loads(Path("says.json").read_text())))
"""
ITEM = {"key": "EX-1", "title": "Say hello", "url": "https://tracker.example/EX-1", "state": "open", "word": "Todo",
        "by": {"name": "Mona", "trusted": True}}


@pytest.fixture
def desk(load, world):
    class Desk:
        parts = load("parts")

        def write(self, name="tracker", toml=READ, program=SAYS, **files):
            """A part of the user's own."""
            folder = world.config / "parts" / name
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "part.toml").write_text(toml)
            for file in ("read.py", "live.py"):
                (folder / file).write_text(program)
            return folder

        def settings(self, *on, more=""):
            world.settings(user=f"version = 1\n[on]\nparts = {json.dumps(on)}\n{more}")
            return load("settings").load()

        def step(self, says, toml=READ, **ask):
            """One round of a reader that prints `says`."""
            self.folder = self.write(toml=toml)
            (self.folder / "says.json").write_text(json.dumps(says))
            part, = self.parts.active(self.settings("tracker", more='[part.tracker]\nteam = "EX"\n'))
            return self.parts.step(part, {"now": world.now, "answers": [], **ask})

        def told(self):
            return json.loads((self.folder / "told.json").read_text())

        def one(self, field, value):
            """The item that comes out when one field of ITEM has this value."""
            item, = self.step({"items": [{**ITEM, field: value}], "whole": True})["items"]
            return item
    return Desk()


# --- which parts there are, and what is wrong with them

def test_a_part_that_is_on_has_its_folder_its_toml_and_the_users_settings_for_it(desk):
    folder = desk.write()
    desk.write("other")
    mine = desk.settings("tracker", more='[part.tracker]\nteam = "EX"\n')
    part, = desk.parts.active(mine)
    assert (part.name, part.folder, part.settings) == ("tracker", folder, {"team": "EX"})
    assert part.toml["read"]["gives"] == ["items"] and desk.parts.wrong(mine) == []


def test_a_part_that_can_not_be_read_is_named_and_stops_no_other(desk, world):
    desk.write()
    (world.config / "parts/empty").mkdir()
    (world.config / "parts/gone").symlink_to(world.tmp / "nowhere")
    desk.write("torn", toml="contract = ")
    mine = desk.settings("missing", "empty", "gone", "torn", "tracker")
    assert [part.name for part in desk.parts.active(mine)] == ["tracker"]
    missing, empty, gone, torn = desk.parts.wrong(mine)
    assert missing.text.startswith("user.toml, [on] parts: there is no part missing, only ")
    assert "parts/empty/part.toml is not there" in empty.text
    assert "parts/gone can't be read: it is a link to" in gone.text and "nowhere" in gone.text
    assert "parts/torn/part.toml can't be read" in torn.text
    # Nobody can say which repos such a part is about.
    assert {mistake.repos for mistake in (missing, empty, gone, torn)} == {None}


@pytest.mark.parametrize("old, new, said", [
    ("contract = 1", "contract = 2", "written for a newer factory"),
    ("contract = 1", "contract = true", "`contract = true` does not count"),
    ("contract = 1\n", "", "it has no `contract`"),
    ('about = "Tickets of one team"', "", "it has no `about`"),
    ("[read]", 'colour = "red"\n[read]', "there is no `colour`"),
    ('run = ["python3", "read.py"]\n', "", "[read]: it has no `run`"),
    ('run = ["python3", "read.py"]', 'run = "python3 read.py"', "[read]: `run = "),
    ('gives = ["items"]\n', "", "it has no `gives`"),
    ('gives = ["items"]', 'gives = ["tickets"]', '`gives = ["tickets"]` does not count'),
    ('["ListIssues", "GetIssue"]', '"ListIssues"', "`calls = "),
    ("key = '[A-Z]+-\\d+'\n", "", "it gives items, so it needs a `key`"),
    ("key = '[A-Z]+-\\d+'", "key = '[A-Z'", "`key = "),
    ("key = '[A-Z]+-\\d+'", "key = '(?i)ex-\\d+'", "write (?i:…) for (?i)…"),
    ("key = '[A-Z]+-\\d+'", "key = '[A-Z]*'", "`key = "),
    ("[read]", 'read = "read.py"\n[other]', "`read = "),
    ("[read]", "[live]\n[read]", "[live]: it has no `run`"),
    ("key = ", 'closes = "Fixes it"\nkey = ', "`closes = "),
])
def test_a_mistake_in_part_toml_is_named_and_keeps_the_part_from_running(desk, old, new, said):
    assert READ.count(old) == 1
    desk.write(toml=READ.replace(old, new))
    mine = desk.settings("tracker")
    wrong = [mistake.text for mistake in desk.parts.wrong(mine)]
    assert any(said in text for text in wrong) and all(text.startswith("parts/tracker/part.toml") for text in wrong)
    assert desk.parts.active(mine) == []


def test_a_repo_that_leans_on_a_part_that_is_off_is_named(desk):
    desk.write()
    desk.write("runs", toml=LIVE)
    table = '[repo."octocat/hello"]\nlive = "runs"\n'
    mistake, = desk.parts.wrong(desk.settings("tracker", more=table))
    assert mistake.repos == ("octocat/hello",)
    assert '`live = "runs"` does nothing, because the part runs is not on' in mistake.text
    assert desk.parts.wrong(desk.settings("tracker", "runs", more=table)) == []


@pytest.mark.parametrize("line, why", [('ask = "tracker"', "the part tracker has no words/ask.md"),
                                       ('live = "tracker"', "the part tracker has no live check")])
def test_a_repo_that_leans_on_a_part_that_can_not_do_it_is_named(desk, line, why):
    desk.write()
    mistake, = desk.parts.wrong(desk.settings("tracker", more=f'[repo."octocat/hello"]\n{line}\n'))
    assert mistake.repos == ("octocat/hello",) and f"`{line}` does nothing, because {why}." in mistake.text


# --- what a reader is told

def test_a_reader_gets_the_contract_its_own_settings_and_the_question(desk, monkeypatch):
    monkeypatch.setenv("SECRET", "hunter2")
    monkeypatch.setenv("GH_TOKEN", "for gh")
    desk.step({"items": [], "whole": True}, known=["EX-1"], keep={"page": 3})
    told = desk.told()
    assert told["ask"] == {"contract": 1, "now": 1798127000, "answers": [], "known": ["EX-1"], "keep": {"page": 3},
                           "settings": {"team": "EX"}}
    # macOS and Python add names of their own.
    assert "SECRET" not in told["env"] and "SOFTWARE_FACTORY_STATE" not in told["env"]
    assert told["env"]["GH_TOKEN"] == "for gh"   # else gh is signed out in the part, though not in the core
    assert told["env"]["HOME"] == os.environ["HOME"] and told["env"]["PATH"] == os.environ["PATH"]


def test_a_date_in_the_settings_of_a_part_reaches_it_as_text(desk):
    desk.write().joinpath("says.json").write_text('{"items": [], "whole": true}')
    part, = desk.parts.active(desk.settings("tracker", more="[part.tracker]\nsince = 2026-12-01\n"))
    desk.parts.step(part, {})
    assert json.loads((part.folder / "told.json").read_text())["ask"]["settings"] == {"since": "2026-12-01"}


def test_python3_is_the_python_that_the_factory_runs_with(desk, monkeypatch):
    monkeypatch.setenv("PATH", "/nowhere")
    assert desk.step({"items": [], "whole": True})["items"] == []


# --- a finished answer

def test_a_finished_answer_comes_field_by_field(desk):
    item = {**ITEM, "repo": "octocat/hello", "mine": True, "marks": ["groomed", "picked"], "prs": [PULL], "priority": 2,
            "needs": [{"key": "EX-9", "state": "done"}], "due": "2026-12-30", "repo_path": "docs/ex-1.md",
            "group": {"name": "Cycle 42", "ends": "2026-12-28", "when": "now"}}
    answer = desk.step({"items": [{**item, "colour": "red"}], "whole": False, "keep": {"page": 4}, "said": "27\n open",
                        "colour": "red"})
    assert answer == {"items": [{**item, "closes": "Closes {key}"}], "whole": False, "keep": {"page": 4},
                      "said": "27 open", "left_out": {}}


def test_an_item_carries_the_line_that_its_part_wants_in_a_pull_request(desk):
    toml = READ.replace("key = ", 'closes = "Implements {key}"\nkey = ')
    item, = desk.step({"items": [ITEM], "whole": True}, toml=toml)["items"]
    assert item["closes"] == "Implements {key}"


@pytest.mark.parametrize("field, value", [
    ("repo", "hello"), ("repo", "octocat/*"), ("mine", None), ("mine", "yes"), ("marks", ["picked", "done"]),
    ("prs", ["hello#7"]), ("priority", 0), ("priority", "High"), ("due", "tomorrow"), ("due", "2026-02-30"),
    ("group", "Cycle 42"), ("group", {"when": "now"}), ("repo_path", "")])
def test_an_optional_field_without_its_form_is_dropped(desk, field, value):
    assert desk.one(field, value) == {**ITEM, "closes": "Closes {key}"}


def test_a_group_keeps_what_of_it_can_be_read(desk):
    assert desk.one("group", {"name": "Q1", "ends": "soon", "when": "later"})["group"] == {"name": "Q1"}


@pytest.mark.parametrize("needs, read", [
    ([{"key": "EX-9", "state": "paused"}, {"key": "a thing"}],
     [{"key": "EX-9", "state": "unknown"}, {"key": "a thing", "state": "unknown"}]),
    ("EX-9", [{"key": "its blockers could not be read", "state": "unknown"}]),
    ([{"state": "open"}], [{"key": "its blockers could not be read", "state": "unknown"}])])
def test_a_need_that_can_not_be_read_still_holds_its_item_up(desk, needs, read):
    assert desk.one("needs", needs)["needs"] == read


def test_a_need_that_is_a_sub_item_says_so(desk):
    sub = {"key": "EX-9", "state": "open", "sub": True}
    assert desk.one("needs", [sub])["needs"] == [sub]


@pytest.mark.parametrize("field, value, why", [
    ("key", "EX 1", 'its `key` is "EX 1"'), ("title", " ", 'its `title` is " "'), ("url", "tracker/EX-1", "its `url`"),
    ("state", "paused", 'its `state` is "paused"'), ("word", 3, "its `word` is 3"),
    ("by", {"name": "Mona"}, 'its `by` is {"name": "Mona"}'), ("by", {"name": "Mona", "trusted": "yes"}, "its `by`")])
def test_an_item_without_a_needed_field_is_left_out_and_named(desk, field, value, why):
    lacks = {name: v for name, v in ITEM.items() if name != field}
    answer = desk.step({"items": [{**ITEM, field: value}, {**ITEM, "key": "EX-2"}, {**lacks}], "whole": True})
    assert [item["key"] for item in answer["items"]] == ["EX-2"]
    reasons = [*answer["left_out"].values()]
    assert f"it has no `{field}`" in reasons
    if field != "key":   # both are called EX-1, so one reason stands
        answer = desk.step({"items": [{**ITEM, field: value}], "whole": True})
        assert why in answer["left_out"]["EX-1"]
    else:
        assert why in answer["left_out"]["EX 1"]


def test_an_entry_that_is_no_object_is_called_by_its_number(desk):
    assert desk.step({"items": [ITEM, "EX-2"], "whole": True})["left_out"] == {"number 2 of its items": 'it is "EX-2"'}


def test_signals_and_reviews(desk):
    toml = READ.replace('gives = ["items"]', 'gives = ["signals", "reviews"]')
    about = {"channel": "C0EXAMPLE", "ts": "17.1"}
    answer = desk.step({"whole": True, "signals": [
        {"id": "a", "kind": "words", "prs": [PULL], "text": "can you\nwait?", "at": 17.5, "about": about},
        {"id": "b", "kind": "asked", "key": "EX-1", "by": {"name": "Mona"}},
        {"id": "e", "kind": "words", "key": "EX-1", "by": {"name": "Octo", "trusted": True, "user": True}},
        {"id": "f", "kind": "words", "key": "EX-1", "by": {"name": "Eve", "trusted": False, "user": "yes"}},
        {"id": "c", "kind": "words"}, {"id": "d", "kind": "approved", "prs": [PULL]}],
        "reviews": [{"pr": PULL, "about": about, "at": 17}, {"pr": "hello#7"}]}, toml=toml)
    assert answer["signals"] == [
        {"id": "a", "kind": "words", "prs": [PULL], "text": "can you wait?", "at": 17.5, "about": about},
        {"id": "b", "kind": "asked", "key": "EX-1"},
        {"id": "e", "kind": "words", "key": "EX-1", "by": {"name": "Octo", "trusted": True, "user": True}},
        {"id": "f", "kind": "words", "key": "EX-1", "by": {"name": "Eve", "trusted": False}}]
    assert answer["reviews"] == [{"pr": PULL, "about": about, "at": 17}]
    assert answer["left_out"] == {"c": "it names neither `prs` nor a `key`", "d": 'its `kind` is "approved"',
                                  "hello#7": 'its `pr` is "hello#7"'}
    assert "items" not in answer


# --- what is no answer

@pytest.mark.parametrize("says, why", [
    ({"error": "not signed in:\nrun /mcp"}, "not signed in: run /mcp"),
    ({"error": ""}, "names an error without words"),
    ([], 'did not print one JSON object, but "[]"'),
    ({"whole": True}, "has no list `items`"),
    ({"items": None, "whole": True}, "has no list `items`"),
    ({"items": []}, "does not say whether it is `whole`"),
    ({"calls": []}, "names no call and gives no answer"),
    ({"items": [], "whole": True, "keep": "page 3"}, "wants to keep is no object"),
    ({"items": [], "whole": True, "keep": {"a": "x" * 1_000_001}}, "larger than 1 MB")])
def test_an_answer_that_can_not_count_is_an_error_in_one_line(desk, says, why):
    answer = desk.step(says)
    assert answer.keys() == {"error"} and why in answer["error"] and "\n" not in answer["error"]


@pytest.mark.parametrize("program, why", [
    ("import sys\nsys.exit('no such team')", "broke off with exit code 1: no such team"),
    ("raise SystemExit(3)", "exit code 3: it does not say why"),
    ("print('hello')", "did not print one JSON object, but"),
    ("print('[' * 200_000)", "its reader could not be asked: RecursionError")])
def test_a_program_that_breaks_off_is_an_error(desk, program, why):
    desk.write(program=program)
    part, = desk.parts.active(desk.settings("tracker"))
    assert why in desk.parts.step(part, {})["error"]


def test_a_program_that_does_not_start_is_an_error(desk):
    desk.write(toml=READ.replace('"python3", "read.py"', '"no-such-program"'))
    part, = desk.parts.active(desk.settings("tracker"))
    assert "does not start" in desk.parts.step(part, {})["error"]


def test_a_program_that_does_not_end_is_stopped_with_all_that_it_started(desk, monkeypatch):
    folder = desk.write(toml=READ.replace('"python3", "read.py"', '"sh", "-c", "sleep 50 & echo $! > pid; wait"'))
    part, = desk.parts.active(desk.settings("tracker"))
    monkeypatch.setattr(desk.parts, "SECONDS", 1)
    assert desk.parts.step(part, {}) == {"error": "its reader did not end within 1 seconds"}
    child = int((folder / "pid").read_text())
    for _ in range(50):   # the system takes a moment to clear it away
        try:
            os.kill(child, 0)
        except ProcessLookupError:
            return
        time.sleep(0.1)
    os.kill(child, signal.SIGKILL)
    pytest.fail("the program that the reader started still runs")


# --- calls to a connector

def test_a_reader_may_ask_for_the_tools_that_its_part_names(desk):
    calls = [{"server": "Example Tracker", "tool": "ListIssues", "args": {"limit": 50}},
             {"server": "Example Tracker", "tool": "GetIssue"}]
    assert desk.step({"calls": calls}) == {"calls": [calls[0], {**calls[1], "args": {}}]}


@pytest.mark.parametrize("call, why", [
    ({"server": "Example Tracker", "tool": "CreateIssue", "args": {}}, "refused"),
    ({"server": "Example Chat", "tool": "ListIssues", "args": {}}, "refused"),
    ({"server": "Example Tracker", "tool": "ListIssues", "args": [50]}, "can't be read"),
    ({"server": ["Example Tracker"], "tool": "ListIssues"}, "can't be read"), ("ListIssues", "can't be read")])
def test_any_other_call_is_refused_with_all_of_the_round(desk, call, why):
    allowed = {"server": "Example Tracker", "tool": "ListIssues", "args": {}}
    answer = desk.step({"calls": [allowed, call]})
    assert answer.keys() == {"error"} and why in answer["error"]


# --- the live check

def test_a_live_check_says_of_each_merged_pull_request_whether_it_runs(desk):
    folder = desk.write("runs", toml=LIVE)
    (folder / "says.json").write_text(json.dumps({"keep": {"seen": 1}, "live": [
        {"pr": PULL, "state": "failed", "say": "the deploy\nbroke"}, {"pr": PULL[:-1] + "8", "state": "running"}]}))
    part, = desk.parts.active(desk.settings("runs", more='[part.runs]\nstep = "Look"\n'))
    merged = [{"pr": PULL, "sha": "a7" * 20, "at": 1798120000, "files": ["hello.py"]}]
    answer = desk.parts.ask_live(part, merged, {"seen": 0}, 1798127000.5)
    assert answer == {"live": [{"pr": PULL, "state": "failed", "say": "the deploy broke"}], "keep": {"seen": 1},
                      "said": "", "left_out": {PULL[:-1] + "8": 'its `state` is "running"'}}
    assert json.loads((folder / "told.json").read_text())["ask"] == {
        "contract": 1, "now": 1798127000, "settings": {"step": "Look"}, "merged": merged, "keep": {"seen": 0},
        "answers": []}


@pytest.mark.parametrize("error, errors", [
    ("octocat/notes:\nno such repo", ["octocat/notes: no such repo"]),
    (["octocat/notes:\nno such repo", "x" * 401, 5],
     ["octocat/notes: no such repo", "x" * 400, "its live check names an error without words"])])
def test_a_live_check_may_say_why_some_are_missing_beside_its_answers(desk, error, errors):
    folder, live = desk.write("runs", toml=LIVE), [{"pr": PULL, "state": "live", "say": "it runs"}]
    (folder / "says.json").write_text(json.dumps({"live": live, "error": error}))
    part, = desk.parts.active(desk.settings("runs"))
    answer = desk.parts.ask_live(part, [], {}, 0)
    assert (answer["live"], answer["errors"]) == (live, errors)


def test_an_error_of_a_reader_counts_alone(desk):
    assert desk.step({"items": [ITEM], "whole": True, "error": "signed out"}) == {"error": "signed out"}


def test_a_part_without_a_live_check_says_so(desk):
    desk.write()
    part, = desk.parts.active(desk.settings("tracker"))
    assert desk.parts.ask_live(part, [], {}, 0) == {"error": "the part tracker has no live check"}
