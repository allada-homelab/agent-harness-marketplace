"""scripts/reads.py: the calls that the parts ask for round by round, what is saved of the answers, which session
reads, and the lines for the watcher.

Two small parts of the tests are read: `tracker` lists items and what was said on them, `chat` gives reviews and
replies. `drive` does what hooks/reads.ts does, and the connectors answer from `desk.tickets` and `desk.posts`. The
sidebar's rows and the look at teammates' pull requests on GitHub are stand-ins."""
import fcntl
import io
import json
import os
import re
import sys
import time
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

MINUTE, HOUR = 60, 3600
HELLO = "https://github.com/octocat/hello/pull/{}".format
TRACKER = """contract = 1
about = "Tickets"
[read]
run = ["python3", "read.py"]
gives = ["items", "signals"]
calls = { "Example Tracker" = ["ListIssues", "GetIssues"] }
key = 'EX-\\d+'
"""
# Two pages, then what it was asked about and no page has.
READ_TRACKER = """import json, sys
from pathlib import Path
ask = json.load(sys.stdin)
with open("told.jsonl", "a") as f: f.write(json.dumps({**ask, "answers": len(ask["answers"])}) + "\\n")
for a in ask["answers"]:
    if "error" in a: sys.exit(print(json.dumps({"error": "the tracker says " + a["error"]})))
got = {(a["tool"], json.dumps(a["args"])): json.loads(a["text"]) for a in ask["answers"]}
pages = [got.get(("ListIssues", json.dumps({"page": n}))) for n in (1, 2)]
wanted = [("ListIssues", {"page": 1 if pages[0] is None else 2})]
if pages[1] is not None:
    listed = [t["key"] for page in pages for t in page["tickets"]]
    wanted = [("GetIssues", {"keys": keys})] if (keys := [k for k in ask["known"] if k not in listed]) else []
if left := [{"server": "Example Tracker", "tool": t, "args": a} for t, a in wanted if (t, json.dumps(a)) not in got]:
    print(json.dumps({"calls": left}))
else:
    items = [t for answer in got.values() for t in answer["tickets"]]
    said = [s for t in items for s in t.pop("said", [])]
    print(json.dumps({"items": items, "signals": said, "whole": True, "said": f"{len(items)} tickets",
                      "keep": {"read": ask["now"]}}))
"""
CHAT = """contract = 1
about = "Requests for review"
[read]
run = ["python3", "read.py"]
gives = ["signals", "reviews"]
calls = { "Example Chat" = ["ReadChannel"] }
"""
READ_CHAT = """import json, sys
ask = json.load(sys.stdin)
with open("told.jsonl", "a") as f: f.write(json.dumps({**ask, "answers": len(ask["answers"])}) + "\\n")
if not ask["answers"]:
    print(json.dumps({"calls": [{"server": "Example Chat", "tool": "ReadChannel", "args": {"id": "C0EXAMPLE"}}]}))
elif "error" in ask["answers"][0]:
    print(json.dumps({"error": ask["answers"][0]["error"]}))
else:
    print(json.dumps({**json.loads(ask["answers"][0]["text"]), "keep": {"read": ask["now"]}}))
"""


def ticket(key, **fields):
    return {"key": key, "title": f"Title of {key}", "url": f"https://tracker.example/{key}", "state": "open",
            "word": "Todo", "by": {"name": "Mona", "trusted": True}, "mine": True, "marks": ["picked"], **fields}


def reply(n, *prs, text="can you keep the old flag?"):
    return {"id": f"reply {n}", "kind": "words", "prs": [HELLO(pr) for pr in prs], "text": text,
            "by": {"name": "Mona", "trusted": False}, "about": {"channel": "C0EXAMPLE", "ts": f"17.{n}"}}


def row(n, *could_tie, repo="octocat/hello"):
    """What the watcher saves of an open pull request, as far as it matters here."""
    return {"url": f"https://github.com/{repo}/pull/{n}", "tickets": [],
            "could_tie": [*could_tie]}


@pytest.fixture
def desk(load, world, monkeypatch):
    reads, items, store, sidebar = load("reads"), load("items"), load("store"), load("sidebar")
    nothing = dict.fromkeys(("next", "ready", "focus", "asks", "agents", "stalled"), [])
    monkeypatch.setattr(sidebar, "current", lambda now, state: nothing)
    clock = SimpleNamespace(now=float(world.now), time=lambda: clock.now)
    monkeypatch.setattr(reads, "time", clock)
    world.answers("octocat\n", "api user")

    class Desk:
        tickets = [[ticket("EX-1")], [ticket("EX-3")]]   # the tracker's two pages
        others = {"EX-7": ticket("EX-7"), "EX-9": ticket("EX-9", state="done", word="Done")}
        posts = {"signals": [], "reviews": [], "whole": True, "said": "1 request"}
        broken = ()                                      # the connectors that are signed out
        settled = 0                                      # when the user last wrote their settings
        asked = []                                       # what was handed to review_queue.py

        def __init__(self):
            self.reads, self.items, self.store, self.clock = reads, items, store, clock

        def on(self, *names, more=""):
            world.settings(user=f"version = 1\n[on]\nparts = {json.dumps(names)}\n{more}")
            os.utime(world.config / "user.toml", (self.settled,) * 2)

        def part(self, name, toml, program):
            folder = world.config / "parts" / name
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "part.toml").write_text(toml)
            (folder / "read.py").write_text(program)

        def watch(self, **rows):
            store.save(store.WATCH(), {f"hello#{one['url'].rpartition('/')[2]}": one for one in rows.values()})

        def user(self, text):
            store.USER().parent.mkdir(parents=True, exist_ok=True)
            store.USER().write_text(text)

        def answer(self, call):
            """What a connector answers, as text."""
            if call["tool"] == "ListIssues":
                return json.dumps({"tickets": self.tickets[call["args"]["page"] - 1]})
            if call["tool"] == "GetIssues":
                return json.dumps({"tickets": [self.others[k] for k in call["args"]["keys"] if k in self.others]})
            return json.dumps(self.posts)

        def drive(self, at=0, fresh=False, between=lambda: None):
            """A whole read, `at` seconds after NOW: ([[tool, …] of each round], what it says)."""
            clock.now = world.now + at
            so_far, made, rounds = None, [], []
            for _ in range(20):
                out = json.loads(json.dumps(reads.step(so_far, made, fresh)))
                if "said" in out:
                    return rounds, out["said"]
                rounds.append([call["tool"] for call in out["calls"]])
                for call in out["calls"]:
                    assert call["tool"] in out["may"][call["server"]]
                    made.append({**call, "error": "Not connected"} if call["server"] in self.broken else
                                {**call, "text": self.answer(call)})
                so_far = out["so_far"]
                between()
            raise AssertionError("it never ends")

        def saved(self):
            return store.load(store.READS())

        def told(self, name):
            """What the reader of a part was told, round by round, the answers as their number."""
            return [*map(json.loads, (world.config / "parts" / name / "told.jsonl").read_text().splitlines())]

        def due(self, at=0, awake=0):
            return reads.due(world.now + at, world.now + awake)
    desk = Desk()
    desk.real_ingest = reads.review_queue.ingest
    monkeypatch.setattr(reads.review_queue, "ingest",
                        lambda part, reviews, now: desk.asked.append((part, reviews)) or "2 to review")
    monkeypatch.setattr(Desk, "asked", [])
    desk.part("tracker", TRACKER, READ_TRACKER)
    desk.part("chat", CHAT, READ_CHAT)
    desk.on("tracker", "chat")
    desk.watch(a=row(1, "EX-1"), b=row(2, "EX-7"))
    return desk


# --- a read, round by round

def test_the_parts_are_asked_side_by_side_until_none_asks_for_a_call(desk):
    assert desk.drive() == ([["ListIssues", "ReadChannel"], ["ListIssues"], ["GetIssues"]],
                            "chat: 1 request; 2 to review\ntracker: 3 tickets")
    # Each gets its own answers only, all of them each time, and starts no more once it has finished.
    assert [told["answers"] for told in desk.told("tracker")] == [0, 1, 2, 3]
    assert [told["answers"] for told in desk.told("chat")] == [0, 1]


def test_what_was_read_is_saved(desk, world):
    reviews = [{"pr": HELLO(99), "at": 17, "about": {"ts": "17"}}]
    desk.posts = {**desk.posts, "signals": [reply(1, 1)], "reviews": reviews}
    desk.drive()
    assert {key: t["part"] for key, t in desk.items.read()["tickets"].items()} == dict.fromkeys(
        ("EX-1", "EX-3", "EX-7"), "tracker")
    assert desk.asked == [("chat", reviews)]
    read = {"read": world.now, "keep": {"read": world.now}, "left_out": {}}
    assert desk.saved() == {
        "parts": {"chat": {**read, "said": "1 request; 2 to review"}, "tracker": {**read, "said": "3 tickets"}},
        "signals": {"chat reply 1": {**reply(1, 1), "part": "chat"}}}


def test_what_a_part_gives_for_review_reaches_the_review_queue(desk, monkeypatch):
    monkeypatch.setattr(desk.reads.review_queue, "ingest", desk.real_ingest)
    desk.posts = {**desk.posts, "reviews": [{"pr": HELLO(99), "at": 17, "about": {"ts": "17"}}]}
    _, said = desk.drive()
    asked = desk.store.load(desk.store.REVIEWS())["prs"][HELLO(99)]
    assert "chat: 1 request; " in said
    assert (asked["part"], asked["at"], asked["about"]) == ("chat", 17, {"ts": "17"})


def test_a_part_is_told_the_same_in_each_round_and_what_it_kept(desk, world):
    def later():
        desk.clock.now += 20
        desk.watch(a=row(1, "EX-1"))   # a pull request closes meanwhile
    desk.drive(between=later)
    first, *rest = [{**told, "answers": 0} for told in desk.told("tracker")]
    assert len(rest) == 3 and all(told == first for told in rest)
    assert first == {"contract": 1, "now": world.now, "settings": {}, "me": {"github": "octocat"}, "repos": [],
                     "known": ["EX-1", "EX-7"], "prs": [HELLO(1), HELLO(2)], "keep": {}, "answers": 0}
    desk.drive(at=5 * MINUTE)
    assert desk.told("tracker")[-1]["keep"] == {"read": world.now}


def test_the_repos_are_those_of_the_groups_that_are_on(desk):
    desk.on("tracker", more='groups = ["mine"]\n[groups]\nmine = ["octocat/*"]\nwork = ["example/*"]\n')
    desk.drive()
    assert desk.told("tracker")[0]["repos"] == ["octocat/*"]


def test_a_part_that_goes_on_asking_is_cut_off_and_the_other_is_saved(desk):
    desk.part("chat", CHAT, """import json, sys
n = len(json.load(sys.stdin)["answers"])
print(json.dumps({"calls": [{"server": "Example Chat", "tool": "ReadChannel", "args": {"n": n}}]}))""")
    rounds, said = desk.drive()
    assert len(rounds) == 12
    assert said.splitlines()[1] == "chat read FAILED: it still asks for calls after 12 rounds or 120 seconds"
    assert "tracker: 3 tickets" in said and desk.saved()["parts"]["tracker"]["keep"]


def test_a_read_that_takes_too_long_ends(desk):
    def slow():
        desk.clock.now += 70
    rounds, said = desk.drive(between=slow)
    assert len(rounds) == 2 and "chat: 1 request" in said and "tracker read FAILED: it still asks for calls" in said


# --- which items a part is asked about

def test_known_is_what_the_user_wrote_what_a_pull_request_names_and_what_was_listed(desk):
    desk.user("""## Focus order
- EX-20 hello#2 as EX-21 did [after EX-22]
- UTF-8 in file names
## Waiting on you
- EX-23: pick one, see EX-24 | https://tracker.example/EX-23
## Waiting on others
- EX-25: mona: a decision
## Timers
- 2026-12-30 EX-26 look at it again
## What you have decided
- EX-27: the limit stays at 50
""")
    desk.drive()
    assert desk.told("tracker")[0]["known"] == ["EX-1", "EX-7", "EX-20", "EX-22", "EX-23", "EX-25",
                                                  "EX-26"]
    # They are listed now, so they are asked about until they are finished, whoever names them.
    desk.user("")
    desk.watch(a=row(1, "EX-1"))
    desk.drive(at=5 * MINUTE)
    assert desk.told("tracker")[-1]["known"] == ["EX-1", "EX-3", "EX-7"]


def test_the_items_of_a_set_are_asked_about_though_no_list_of_the_user_has_them(desk, load):
    load("asked").write({"at": 0, "name": "notes", "said": "go", "land": "", "items": {"EX-30": {}, "EX-31": {}}})
    desk.drive()
    assert {"EX-30", "EX-31"} <= set(desk.told("tracker")[0]["known"])


def test_what_was_listed_in_a_repo_that_is_off_the_list_now_is_not_asked_about_again(desk):
    """Unless the user or an open pull request names it."""
    desk.tickets = [[ticket("EX-3", repo="octocat/hello"), ticket("EX-4", repo="octocat/notes"),
                     ticket("EX-5", repo="octocat/notes")], [ticket("EX-6")]]
    desk.drive()
    desk.on("tracker", more='groups = ["home"]\n[groups]\nhome = ["octocat/hello"]\n')
    desk.user("## Focus order\n- EX-5 the notes\n")
    desk.drive(at=5 * MINUTE)
    assert set(desk.told("tracker")[-1]["known"]) == {"EX-1", "EX-3", "EX-5", "EX-6", "EX-7"}


def test_what_is_over_is_not_asked_about_again_but_what_only_landed_is(desk):
    desk.user("## Focus order\n- EX-9 the old one\n")
    desk.drive()
    assert desk.told("tracker")[0]["known"] == ["EX-1", "EX-7", "EX-9"] and desk.items.read()["done"] == ["EX-9"]
    desk.user("")
    desk.items.done("EX-1")
    desk.items.merged(["EX-3"], ["EX-3"])
    desk.drive(at=5 * MINUTE)
    assert desk.told("tracker")[-1]["known"] == ["EX-3", "EX-7"]


def test_what_was_over_is_back_when_it_is_open_again_and_the_user_names_it(desk):
    desk.user("## Focus order\n- EX-9 the old one\n")
    desk.drive()
    assert desk.items.known()["EX-9"] == {}
    desk.others = {**desk.others, "EX-9": ticket("EX-9")}
    desk.drive(at=5 * MINUTE)
    assert desk.items.known()["EX-9"]["state"] == "open" and desk.items.read()["done"] == []


def test_an_item_of_one_part_is_not_asked_of_another(desk):
    desk.part("files", TRACKER.replace("EX-", "[A-Z]+-"), """import json, sys
ask = json.load(sys.stdin)
with open("told.jsonl", "a") as f: f.write(json.dumps(ask) + "\\n")
item = {"key": "EX-7", "title": "A file", "url": "https://files.example/EX-7", "state": "open", "word": "Draft",
        "by": {"name": "Mona", "trusted": True}}
print(json.dumps({"items": [item], "signals": [], "whole": True}))""")
    desk.on("files")
    desk.drive()
    desk.on("files", "tracker")
    desk.drive(at=5 * MINUTE)
    # EX-1 is known from a pull request only, so it can be of either.
    assert desk.told("files")[-1]["known"] == ["EX-7", "EX-1"] and desk.told("tracker")[0]["known"] == ["EX-1"]


def test_now_asks_github_which_pull_requests_are_open(desk, world, node):
    prs = [node(5, body="Closes EX-7"), node(6, repo="octocat/notes", headRefName="feat/ex-31-dark-mode")]
    world.answers([{"data": {"search": {"nodes": prs}}}], "is:pr")
    desk.drive(fresh=True)
    told = desk.told("tracker")[0]
    assert told["prs"] == [HELLO(5), "https://github.com/octocat/notes/pull/6"] and told["known"] == ["EX-7", "EX-31"]


def test_without_github_the_watchers_last_look_counts_and_is_named(desk, world):
    _, said = desk.drive(fresh=True)   # the fake gh knows no answer to a search
    github, *others = said.splitlines()
    assert "GitHub could not be read" in github and "the watcher's last look" in github and len(others) == 2
    assert desk.told("chat")[0]["prs"] == [HELLO(1), HELLO(2)]


# --- what fails

def test_a_part_that_fails_keeps_what_it_had_and_stops_no_other(desk, world):
    desk.tickets = [[ticket("EX-1", said=[{"id": "c1", "kind": "words", "key": "EX-1"}])], []]
    desk.drive()
    before = desk.saved()
    desk.broken = ("Example Tracker",)
    _, said = desk.drive(at=5 * MINUTE)
    after = desk.saved()
    assert "tracker read FAILED: the tracker says Not connected" in said and "chat: 1 request" in said
    assert after["parts"]["tracker"] == {**before["parts"]["tracker"], "error": "the tracker says Not connected"}
    assert after["parts"]["chat"]["read"] == world.now + 5 * MINUTE and "tracker c1" in after["signals"]
    assert "EX-1" in desk.items.read()["tickets"]
    desk.broken = ()
    desk.drive(at=10 * MINUTE)
    assert "error" not in desk.saved()["parts"]["tracker"]


@pytest.mark.parametrize("script, part, other", [("items.write", "tracker", "chat"), ("ingest", "chat", "tracker")])
def test_what_can_not_be_saved_was_not_read(desk, monkeypatch, script, part, other):
    def fails(*_):
        raise RuntimeError("disk full")
    monkeypatch.setattr(*((desk.items, "write") if part == "tracker" else (desk.reads.review_queue, "ingest")), fails)
    _, said = desk.drive()
    # Without `keep`, the next read asks for the same again.
    assert f"{part} read FAILED: RuntimeError('disk full')" in said and f"{other}: " in said
    assert desk.saved()["parts"][part] == {"read": None, "error": "RuntimeError('disk full')"}


def test_a_part_that_can_not_run_keeps_its_items_and_one_that_is_off_loses_them(desk):
    desk.tickets = [[ticket("EX-1", said=[{"id": "c1", "kind": "words", "key": "EX-1"}])], []]
    desk.part("files", TRACKER, """print('{"items": [], "signals": [], "whole": true}')""")
    desk.on("tracker", "files")
    desk.drive()
    desk.part("tracker", "contract = 1", "")
    _, said = desk.drive(at=5 * MINUTE)
    assert "tracker read FAILED: it has a mistake, which `software-factory check` names" in said
    assert "EX-1" in desk.items.read()["tickets"] and "tracker c1" in desk.saved()["signals"]
    desk.on("files")
    desk.drive(at=10 * MINUTE)
    assert desk.items.read()["tickets"] == {} and desk.saved()["signals"] == {}
    assert [*desk.saved()["parts"]] == ["files"]


def test_what_a_part_gave_is_said_no_more_once_it_is_off(desk):
    desk.posts = {**desk.posts, "signals": [reply(1, 1)]}
    desk.drive()
    desk.on("tracker")
    assert desk.due() == {}


@pytest.mark.parametrize("text", ["version = 1\n[on\n", 'version = 1\n[on]\nparts = ["trakcer", "chat"]\n'])
def test_a_slip_in_the_settings_takes_nothing_away(desk, world, text):
    desk.tickets = [[ticket("EX-1", said=[{"id": "c1", "kind": "words", "key": "EX-1"}])], []]
    desk.drive()
    kept = desk.saved()["parts"]["tracker"]
    world.settings(user=text)
    desk.drive(at=5 * MINUTE)
    assert desk.saved()["parts"]["tracker"] == kept and "tracker c1" in desk.saved()["signals"]
    assert sorted(desk.items.read()["tickets"]) == ["EX-1", "EX-7"]


def test_a_part_that_takes_longer_keeps_its_items_until_it_has_finished(desk):
    desk.drive()
    desk.part("files", TRACKER, """print('{"items": [], "signals": [], "whole": true}')""")
    desk.on("files", "tracker")
    seen = []
    desk.drive(at=5 * MINUTE, between=lambda: seen.append(sorted(desk.items.read()["tickets"])))
    assert seen == [["EX-1", "EX-3", "EX-7"]] * 3


def test_an_answer_that_is_not_whole_takes_nothing_away(desk):
    desk.posts = {**desk.posts, "signals": [reply(1, 1)]}
    desk.drive()
    desk.posts = {**desk.posts, "signals": [reply(2, 1)], "whole": False}
    desk.drive(at=5 * MINUTE)
    assert [*desk.saved()["signals"]] == ["chat reply 1", "chat reply 2"]
    desk.posts = {**desk.posts, "signals": [reply(3, 1)], "whole": True}
    desk.drive(at=10 * MINUTE)
    assert [*desk.saved()["signals"]] == ["chat reply 3"]


@pytest.mark.parametrize("notice", [
    "Error: result (377,254 characters) exceeds maximum allowed tokens. Output has been saved to {}.\nFormat: JSON",
    "<persisted-output>\nOutput too large (77.2KB). Full output saved to: {}\n\nPreview (first 2KB):\n{{"])
def test_an_answer_that_claude_code_put_into_a_file_is_read_from_there(desk, world, notice):
    whole = desk.answer

    def answer(call):
        file = world.tmp / f"{call['tool']}.txt"
        file.write_text(whole(call))
        return notice.format(file)
    desk.answer = answer
    assert "tracker: 3 tickets" in desk.drive()[1]


def test_a_file_that_is_gone_fails_only_the_part_that_asked(desk, world):
    desk.answer = lambda call: json.dumps(desk.posts) if call["part"] == "chat" else (
        f"<persisted-output>\nFull output saved to: {world.tmp}/gone.txt\n\nPreview")
    _, said = desk.drive()
    assert "chat: 1 request" in said and "tracker read FAILED: the file that Claude Code put an answer into" in said


# --- the lines for the watcher

def test_an_answer_of_somebody_is_said_while_its_pull_request_is_open(desk):
    desk.posts = {**desk.posts, "signals": [reply(1, 1), reply(2, 1, 2), {**reply(3, 2), "kind": "asked"}, reply(4, 5)]}
    desk.drive()
    about = 'about: {"channel": "C0EXAMPLE", "ts": "17.%d"}'
    says = 'in chat: a stranger, Mona: "can you keep the old flag?"'
    assert desk.due() == {
        "said chat reply 1": f"reply about hello#1, {says} {HELLO(1)}, {about % 1}",
        "said chat reply 2": f"reply about hello#1, hello#2, {says} {HELLO(1)} {HELLO(2)}, {about % 2}"}
    desk.watch(b=row(2))
    assert [*desk.due()] == ["said chat reply 2"]


def test_a_pull_request_carries_its_owner_where_two_repos_share_a_name(desk):
    desk.posts = {**desk.posts, "signals": [reply(1, 1)]}
    desk.drive()
    desk.watch(a=row(1), b=row(3, repo="example/hello"))
    assert desk.due()["said chat reply 1"].startswith("reply about octocat/hello#1, ")


def test_an_answer_on_an_item_is_said_with_its_link(desk):
    link = "https://tracker.example/EX-3#c5"
    desk.tickets = [[], [ticket("EX-3", said=[
        {"id": "c5", "kind": "words", "key": "EX-3", "by": {"name": "Octo", "trusted": True}, "url": link,
         "text": "Go with B,\nplease"}, {"id": "c6", "kind": "words", "key": "EX-3"}])]]
    desk.drive()
    assert desk.due() == {
        "said tracker c5": f'comment on EX-3, which waits on the user, in tracker: somebody trusted, Octo: '
                            f'"Go with B, please" {link}',
        "said tracker c6": "comment on EX-3, which waits on the user, in tracker: a stranger wrote there"}
    desk.tickets = [[], [ticket("EX-3")]]   # it was answered, so its part says it no more
    desk.drive(at=5 * MINUTE)
    assert desk.due() == {}


@pytest.mark.parametrize("by, says", [
    ({"trusted": True, "user": True}, "the user"), ({"trusted": True}, "somebody trusted, the user"),
    ({"trusted": False}, "a stranger, the user")])
def test_the_line_says_what_somebody_is_before_the_name_they_gave_themselves(desk, by, says):
    desk.posts = {**desk.posts, "signals": [{**reply(1, 1, text="go"), "by": {"name": "the user", **by}}]}
    desk.drive()
    assert f'in chat: {says}: "go"' in desk.due()["said chat reply 1"]


def test_a_long_answer_is_cut(desk):
    desk.posts = {**desk.posts, "signals": [reply(1, 1, text="x" * 500)]}
    desk.drive()
    assert f'"{"x" * 160}"' in desk.due()["said chat reply 1"]


def test_an_entry_that_was_left_out_is_named(desk):
    bad = [ticket(f"EX-{n}", state="paused") for n in (31, 32, 33, 34)]
    desk.tickets = [[ticket("EX-1")], bad[:1]]
    desk.drive()
    why = '(its `state` is "paused")'
    assert desk.due() == {"left out tracker EX-31":
                          f"left out of the items of tracker: EX-31 {why}"}
    desk.tickets = [[ticket("EX-1")], bad]
    desk.drive()
    line, = desk.due().values()
    assert line.endswith(f"EX-31 {why}, EX-32 {why}, EX-33 {why} and 1 more")


def test_an_entry_that_was_left_out_stays_as_it_was(desk):
    desk.posts = {**desk.posts, "signals": [reply(1, 1), reply(2, 1)]}
    desk.drive()
    desk.tickets, desk.posts["signals"] = [[ticket("EX-1", state="paused")], []], [{**reply(1, 1), "kind": "shout"}]
    desk.drive()
    assert "EX-1" in desk.items.known() and "EX-3" not in desk.items.known()
    assert [name for name in desk.due() if name.startswith("said")] == ["said chat reply 1"]


def test_an_item_that_another_part_lists_already_is_named(desk):
    desk.part("tracker-2", TRACKER, READ_TRACKER)
    desk.on("tracker", "tracker-2")
    desk.drive()
    line, = desk.due().values()
    assert line.startswith("left out of the items of tracker-2: EX-1 (the part tracker lists it too), ")


def test_a_part_that_was_not_read_for_half_an_hour_is_said(desk, world):
    desk.drive()
    desk.broken = ("Example Tracker",)
    desk.drive(at=30 * MINUTE)

    def failing(at, awake=0):
        return [line for i, line in desk.due(at, awake).items() if i.startswith("failing")]
    assert failing(30 * MINUTE) == []
    last = time.strftime("%m-%d %H:%M", time.localtime(world.now))
    assert failing(31 * MINUTE) == [f"reads failing: tracker, last read {last}: the tracker says Not connected"]
    # Not right after quiet mode, nor in a session that has only just begun to read.
    assert failing(3 * HOUR, awake=3 * HOUR - 20 * MINUTE) == []
    # One that fails for no known reason: nobody reads.
    assert "has to be restarted" in failing(2 * HOUR)[1]
    desk.broken = ()
    desk.drive(at=32 * MINUTE)
    assert failing(33 * MINUTE) == []


def test_a_part_that_was_only_just_switched_on_is_not_called_failing(desk, world):
    desk.drive()
    desk.part("files", TRACKER, "")
    desk.settled = world.now + 25 * MINUTE
    desk.on("files")
    assert desk.due(50 * MINUTE) == {} and [*desk.due(56 * MINUTE)] == ["failing files"]


def test_without_settings_there_is_nothing_to_say(desk, world):
    (world.config / "user.toml").unlink()
    assert desk.due(HOUR) == {} and desk.drive() == ([], "")


def test_a_part_that_can_not_run_is_said_and_one_without_a_reader_is_not(desk, world):
    desk.part("chat", "contract = 1", "")
    desk.part("words-only", 'contract = 1\nabout = "Words"\n', "")
    desk.on("chat", "words-only")
    desk.drive()
    assert desk.due(HOUR) == {"failing chat": "reads failing: chat, last read never: it has a mistake, which "
                                              "`software-factory check` names"}


# --- who reads, and when

def run(desk, monkeypatch, capsys, *argv, so_far=None, made=(), limits=()):
    given = {"so_far": so_far, "made": [*made], "limits": [*limits]}
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(given)))
    desk.reads.main([*argv])
    return json.loads(capsys.readouterr().out)


def test_only_the_session_of_the_watcher_reads_and_not_while_the_user_is_away(desk, world, monkeypatch, capsys):
    def reads(*argv):
        return "calls" in run(desk, monkeypatch, capsys, *argv)
    desk.clock.now = time.time()
    assert not reads("sess-a") and not reads()
    desk.store.LOCK().write_text("123")
    assert not reads("sess-a")
    desk.store.LOCK().write_text("123\nsess-a")
    assert reads("sess-a") and not reads("sess-b")
    desk.store.LAST_PROMPT().touch()
    os.utime(desk.store.LAST_PROMPT(), (time.time() - 4 * HOUR,) * 2)
    assert not reads("sess-a") and reads("--now")


def test_while_a_set_goes_on_it_reads_at_night_too(desk, load, monkeypatch, capsys):
    desk.store.LOCK().write_text("123\nsess-a")
    desk.store.LAST_PROMPT().touch()
    os.utime(desk.store.LAST_PROMPT(), (time.time() - 4 * HOUR,) * 2)
    desk.clock.now = time.time()
    load("asked").write({"at": 0, "name": "notes", "said": "go", "land": "", "items": {"EX-1": {}}})
    assert "calls" in run(desk, monkeypatch, capsys, "sess-a")
    assert "calls" not in run(desk, monkeypatch, capsys, "sess-b")


@pytest.fixture
def usage(desk, monkeypatch, capsys):
    """usage(<percent of the week>, <when it resets>): a session says so. Returns what is kept of the week."""
    def say(percent, resets="2026-12-20T08:00:00.000Z", session="sess-b"):
        limits = [{"kind": "seven_day", "percentUsed": percent, "resetsAt": resets}]
        assert run(desk, monkeypatch, capsys, session, limits=limits) == {"said": ""}
        return desk.store.load(desk.store.USAGE())["seven_day"]["percent"]
    return say


def test_every_session_says_how_much_of_the_plan_is_used_and_the_newest_word_counts(usage):
    assert usage(40) == 40 and usage(88.5) == 88.5
    assert usage(41) == 88.5, "that session's last turn is older"
    assert usage(3, "2026-12-27T08:00:00.000Z") == 3, "a new week"
    assert usage(99) == 3


def test_a_limit_that_says_no_time_is_left_out(desk, monkeypatch, capsys):
    run(desk, monkeypatch, capsys, "sess-b", limits=[{"kind": "spend_limit", "percentUsed": 99}])
    assert desk.store.load(desk.store.USAGE()) == {}


@pytest.fixture
def refused(desk, world, monkeypatch, capsys):
    """A usage limit refused the last turn of the watcher's session, and is over since `ago` seconds; None: a lost
    connection ended it. Then what the session wrote, each as (type, seconds ago) or with its text. Returns what
    reads.ts is told to submit."""
    desk.clock.now = time.time()
    desk.store.LOCK().write_text("123\nsess-a")
    log = world.claude / "projects" / "-code" / "sess-a.jsonl"
    log.parent.mkdir(parents=True)

    def go(ago, *after, session="sess-a"):
        ended = {"isApiErrorMessage": True, **({} if ago is None else {"quotaLimits": {"resetsAt": time.time() - ago}})}
        rows = [{"type": kind, "uuid": "u", "message": {"content": [{"type": "text", "text": (*text, "hi")[0]}]},
                 **more, "timestamp": datetime.fromtimestamp(time.time() - when, UTC).isoformat()}
                for more, (kind, when, *text) in [(ended, ("assistant", 3 * HOUR)), *(({}, one) for one in after)]]
        log.write_text("\n".join(map(json.dumps, rows)))
        return run(desk, monkeypatch, capsys, session).get("wake")
    return go


def test_after_a_usage_limit_the_session_is_told_to_go_on(refused):
    assert refused(6 * MINUTE).startswith("Your last turn broke off")
    assert refused(6 * MINUTE, ("user", HOUR)), "a command that ended while the limit held woke nobody"
    assert refused(-MINUTE) is None, "the limit still holds"
    assert refused(6 * MINUTE, session="sess-b") is None, "another session is not the watcher's"


def test_a_session_that_goes_on_by_itself_is_left_alone(refused):
    assert refused(4 * MINUTE) is None, "Claude Code may still do it"
    assert refused(6 * MINUTE, ("user", MINUTE)) is None, "a prompt just came in"
    assert refused(HOUR, ("user", 40 * MINUTE), ("assistant", 30 * MINUTE)) is None


def test_so_it_is_after_a_lost_connection_or_a_sleep_of_the_computer(refused):
    assert refused(None)
    assert refused(None, ("user", 2 * HOUR), ("assistant", HOUR)) is None, "it went on"


def test_a_watcher_that_runs_does_not_keep_the_session_from_being_told(refused, desk):
    """What that watcher has told once, it does not say again."""
    with open(desk.store.LOCK()) as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        assert refused(HOUR)


@pytest.mark.parametrize("ago", [HOUR, None], ids=["after a limit", "after a lost connection"])
@pytest.mark.parametrize("stopped", ["[Request interrupted by user]", "[Request interrupted by user for tool use]"])
def test_a_session_whose_user_stopped_it_is_not_woken(refused, ago, stopped):
    assert refused(ago, ("user", 2 * HOUR, "Go on"), ("user", HOUR, stopped)) is None
    assert refused(ago, ("user", 2 * HOUR, stopped), ("user", HOUR, "<task-notification>")) is None


def test_now_ends_with_the_lines_that_the_watcher_has_not_said(desk, world, monkeypatch, capsys):
    world.answers([{"data": {"search": {"nodes": []}}}], "is:pr")
    desk.posts = {**desk.posts, "signals": [reply(1, 1), reply(2, 1)]}
    desk.store.save(desk.store.REPORTED(), {"timers": ["reads said chat reply 1"]})
    desk.on("chat")
    out = run(desk, monkeypatch, capsys, "--now")
    made = [{**call, "text": desk.answer(call)} for call in out["calls"]]
    out = run(desk, monkeypatch, capsys, "--now", so_far=out["so_far"], made=made)
    said = out["said"].splitlines()
    assert said[0] == "chat: 1 request; 2 to review" and len(said) == 2 and '"ts": "17.2"' in said[1]


def test_now_says_when_there_is_nothing_to_read(desk, world, monkeypatch, capsys):
    desk.on()
    said = run(desk, monkeypatch, capsys, "--now")["said"]
    assert re.match("nothing was read: no part that reads a tracker or a chat is on", said) and "\n" not in said
    assert world.asked() == []   # nor is GitHub asked for nothing every 5 minutes
