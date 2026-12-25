"""scripts/sidebar.py: the rows of the board, from the files that the watcher, the readers, switchboard and the main
session write. Every fact here is invented. It is Thursday, 2026-12-24, 15:43 UTC."""
import json
import os
import re
import sqlite3
import sys
import time
from contextlib import closing

import pytest

NOW = 1798127000   # as in conftest.py
MIN, HOUR, DAY = 60, 3600, 86400
PARTS = ("ready", "focus", "yours", "stalled", "agents", "waiting", "next")
TABLES = """CREATE TABLE sessions (id TEXT PRIMARY KEY, name TEXT, pid INTEGER, last_seen REAL, ended_at REAL,
branch TEXT, doing TEXT, repo TEXT);
CREATE TABLE leases (resource TEXT PRIMARY KEY, holder TEXT, holder_name TEXT, purpose TEXT, since REAL,
expires REAL);"""

# What next_action says of a PR, as the watcher saves it.
RED = {"who": "agent", "action": "red: lint"}
DRAFT = {"who": "you", "action": "a finished draft", "step": "draft", "draft": True}
MERGE = {"who": "you", "action": "could merge now", "step": "merge", "approved": True}
APPLY = {"who": "you", "action": "approved and green: comment `deploy apply`", "step": "before_merge", "approved": True}
PICTURES = {"who": "you", "action": "accept the new pictures: screens (2 changes)", "step": "person_checks",
            "approved": True}
PICTURES_FIRST = {"who": "you", "action": "accept the new pictures: screens (1 change); waits for a review"}
REVIEW = {"who": "others", "action": "waits for a review"}


def pr(n, its=(), say=RED, since=0, repo="octocat/hello", **more):
    """A row of watch-state.json: a PR that has been at its next action for `since` seconds."""
    return {"title": f"area: PR {n}", "url": f"https://github.com/{repo}/pull/{n}", "step": "", "draft": False,
            "decision": None, "approved": False, "approval": "", "tickets": its.split() if its else [],
            "branch": f"feat/{n}", "since": NOW - since, **say, **more}


def item(**more):
    """A record of items.json: open, theirs, not groomed."""
    return {"title": "t", "url": None, "part": "my-list", "repo": None, "due": None, "priority": 0, "groomed": False, "picked": False,
            "needs_input": False, "needs": [{"key": key, "state": "open"} for key in more.get("blocked_by", ())],
            "blocked_by": [], "cycle": "now", "mine": True, "trusted": True, "state": "open",
            "status": "Todo", "done": False, "landed": False, "prs": [], **more}


def picked(**more):
    return item(groomed=True, picked=True, **more)


def lease(name, purpose, holder="live", since=10 * MIN, left=10 * MIN):
    return name, holder, {"live": "hello-1", "gone": "hello-2"}.get(holder, holder), purpose, NOW - since, NOW + left


class Board:
    """The files of one board. Each method writes one of them; calling it gives what the sidebar prints."""

    def __init__(self, load, world, clone, monkeypatch):
        self.world, self.sidebar, self.store, self.asked = world, load("sidebar"), load("store"), load("asked")
        self.hello = clone("octocat/hello")
        world.state.mkdir()
        monkeypatch.setenv("SWITCHBOARD_HOME", str(world.tmp))
        self.settings()
        self.people()
        self.prs()

    def settings(self, parts=("my-list",), more=""):
        self.world.settings(user=f"version = 1\n{more}\n[on]\nparts = {json.dumps(parts)}\n")
        for name, gives in {"my-list": '["items"]', "other-list": '["items"]', "my-chat": '["reviews"]',
                            "their-chat": '["reviews"]'}.items():
            folder = self.world.config / "parts" / name
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "part.toml").write_text(
                f'contract = 1\nabout = "invented"\n[read]\nrun = ["true"]\ngives = {gives}\nkey = "EX-[0-9]+"\n')

    def people(self, claims=(), sessions=()):
        """A session is in a clone of octocat/hello, unless its row ends with another folder."""
        file = self.world.tmp / "switchboard.db"
        file.unlink(missing_ok=True)
        with closing(sqlite3.connect(file)) as db:
            db.executescript(TABLES)
            here = [("live", "hello-1", os.getpid(), NOW, None, "main", ""),
                    ("gone", "hello-2", None, NOW, NOW - MIN, "feat/2", "")]
            db.executemany("INSERT INTO sessions VALUES (?,?,?,?,?,?,?,?)",
                           [(*one, self.hello)[:8] for one in (*here, *sessions)])
            db.executemany("INSERT INTO leases VALUES (?,?,?,?,?,?)", claims)
            db.commit()

    def prs(self, looked=0, **rows):
        """`hello_7=pr(7)` is the row hello#7."""
        self.rows({name.replace("_", "#"): row for name, row in rows.items()}, looked)

    def rows(self, rows, looked=0):
        self.store.save(self.store.WATCH(), rows)
        os.utime(self.store.WATCH(), (NOW - looked, NOW - looked))

    def user(self, text):
        self.store.USER().write_text(text)

    def items(self, read=0, done=(), suggested=(), prompt=None, **records):
        """`EX_7=item()` is the item EX-7. Its reader answered `read` seconds ago."""
        self.store.save(self.store.ITEMS(), {
            "pool": list(suggested), "unclear": [],
            "written_at": time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(NOW - read)),
            "tickets": {name.replace("_", "-"): record for name, record in records.items()},
            "done": list(done), "suggested": list(suggested), "groom_prompt": prompt})

    def pauses(self, **ones):
        self.store.save(self.store.PAUSES(), {
            name: {"until": NOW + left, "note": note, "set": NOW - DAY}
            for name, (left, note) in ones.items()})

    def set(self, name, *its, over=""):
        """The user's yes to these items at once, an hour ago; with `over` that this set has ended."""
        line = {"at": NOW - HOUR, "name": name, "over": over} if over else {
            "at": NOW - HOUR, "session": "here", "name": name, "said": "build them", "land": False,
            "items": dict.fromkeys(its, {"title": "", "url": ""})}
        self.asked.write(line)

    def __call__(self, now=NOW):
        return self.sidebar.current(now)


@pytest.fixture
def board(load, world, clone, monkeypatch):
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    yield Board(load, world, clone, monkeypatch)
    monkeypatch.undo()
    time.tzset()


def keys(rows):
    return [row["key"] for row in rows]


def get(rows, key):
    found = [row for row in rows if row["key"] == key]
    assert len(found) == 1, (key, rows)
    return found[0]


def of(row, *fields):
    return tuple(row.get(field) for field in fields)


def fold(out, name):
    return next((one for one in out["folds"] if one["id"] == name), {"label": "", "rows": []})


def everywhere(out):
    """The keys of all rows, one for each item and PR that they name."""
    rows = [row for part in PARTS for row in out[part]] + [row for one in out["folds"] for row in one["rows"]]
    return [key for row in rows for key in row["key"].split()]


def where(out, key):
    """The parts that show it."""
    return [part for part in PARTS for row in out[part] if key in row["key"].split()]


def open_items(*numbers):
    return {f"EX_{n}": item() for n in numbers}


# ---- who is on a PR or an item

@pytest.fixture
def busy(board):
    board.items(**open_items(1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 12))
    board.people([
        lease("ticket:EX-1", "factory: 5 finish"),
        lease("ticket:EX-2", "factory: 5 finish", "gone"),        # its session has ended
        lease("ticket:EX-3", "factory: 5 finish", left=-5 * MIN),
        lease("ticket:EX-4", "factory: 3 build"),                 # a finished draft, and the builder is still on it
        lease("ticket:EX-5", "factory: 4 approve"),               # a finished draft, the user's turn
        lease("ticket:EX-6", "factory: 7 review"),
        lease("ticket:EX-7", "factory: 1 groom · ramp checks"),
        lease("ticket:EX-8", "factory: 1 groom", "gone", left=-HOUR),
        lease("ticket:EX-9", "factory: 2 pick", "gone", left=-HOUR),
        lease("pr:hello#14", "factory: 5 finish · mend the tests of hello#14"),
        lease("pr:hello#99", "factory: 5 finish · mend hello#99", "gone", left=-MIN)],   # no longer open
        [("on-12", "hello-3", os.getpid(), NOW, None, "feat/12", "")])
    board.prs(hello_1=pr(1, "EX-1", since=HOUR), hello_2=pr(2, "EX-2", since=HOUR), hello_3=pr(3, "EX-3", since=MIN),
              hello_4=pr(4, "EX-4", DRAFT), hello_5=pr(5, "EX-5", DRAFT), hello_6=pr(6, "EX-6", REVIEW, 9 * HOUR),
              hello_10=pr(10, "", MERGE), hello_13=pr(13, "", PICTURES), hello_11=pr(11, "EX-11", since=HOUR),
              hello_12=pr(12, "EX-12", since=HOUR), hello_14=pr(14, since=HOUR))
    board.user("## Waiting on you\n\n- EX-9: pick an approach | https://list.example/EX-9 (since 2026-12-14)\n"
               "- Run the backup. (since 2026-12-13)\n\n## Open questions\n\n- not an ask\n")
    return board


def test_a_claimed_pr_is_an_agent_at_work_in_plain_words(busy):
    out = busy()
    assert get(out["agents"], "hello#1") == {
        "key": "hello#1", "title": "PR 1", "what": "finishing", "why": "", "age": "10m", "who": "hello-1",
        "url": "https://github.com/octocat/hello/pull/1", "detail": "EX-1"}
    assert of(get(out["agents"], "hello#14"), "who", "title") == ("hello-1", "mend the tests of hello#14")
    assert of(get(out["agents"], "EX-7"), "what", "title") == ("grooming", "ramp checks")
    assert where(out, "hello#99") == []   # a claim on a PR that is no longer open


def test_a_claim_counts_however_its_pr_is_written(board):
    board.prs(hello_7=pr(7, since=HOUR))
    board.people([lease("pr:octocat/hello#7", "factory: 5 finish · fix(api): mend the tests")])
    assert [of(row, "key", "title") for row in board()["agents"]] == [("hello#7", "mend the tests")]


def test_a_step_that_nobody_is_on_is_stalled_with_its_prompt(busy):
    stalled = busy()["stalled"]
    assert get(stalled, "hello#2")["meta"] == "hello-2's claim ended with its session"
    assert get(stalled, "hello#2")["prompt"] == ("Run the software factory on EX-2: red: lint "
                                                 "(https://github.com/octocat/hello/pull/2).")
    assert get(stalled, "hello#11")["meta"] == "no agent on it"
    assert of(get(stalled, "EX-8"), "what", "meta", "prompt") == (
        "grooming", "hello-2's claim lapsed 1h ago",
        "Run the software factory on EX-8: it was at factory: 1 groom when its claim lapsed.")
    assert keys(stalled) == ["hello#2", "hello#11", "EX-8"]   # not EX-9: that stage is the user's


def test_a_pr_without_an_item_is_named_itself_in_the_prompt(board):
    board.prs(hello_7=pr(7, "", {"who": "agent", "action": "answer 2 review comments"}, HOUR))
    assert board()["stalled"][0]["prompt"] == ("Run the software factory on hello#7: answer 2 review comments "
                                               "(https://github.com/octocat/hello/pull/7).")
    assert board()["stalled"][0]["what"] == "answer 2 review comments"


def test_a_claim_on_an_item_without_a_pr_has_the_claims_words_else_the_orders(board):
    board.items(**open_items(1, 2, 3, 4))
    board.user("## Focus order\n\n- EX-1 lint\n- EX-2 ramp\n- EX-4 export\n")
    board.people([lease("ticket:EX-1", "factory: 1 groom · the linter", "gone"),
                  lease("ticket:EX-2", "factory: 1 groom", "gone"),
                  lease("ticket:EX-3", "factory: 2 pick"),               # not in the order, so here
                  lease("ticket:EX-4", "factory: 2 pick", "gone")])     # that stage is the user's, so it did not stall
    out = board()
    assert [of(row, "key", "title") for row in out["stalled"]] == [("EX-1", "the linter"), ("EX-2", "ramp")]
    assert [of(row, "key", "what") for row in out["agents"]] == [("EX-3", "waiting on your pick")]
    assert keys(out["next"]) == ["EX-4"]


def test_a_step_owed_for_less_than_15_minutes_is_queued(busy):
    out = busy()
    assert get(out["agents"], "hello#3")["what"] == "queued · 1m · red: lint"
    assert where(out, "hello#3") == ["agents"]
    busy.prs(hello_3=pr(3, "EX-3", since=30))
    assert get(busy()["agents"], "hello#3")["what"] == "queued · <1m · red: lint"


def test_an_open_session_on_the_branch_is_at_work(busy):
    out = busy()
    assert of(get(out["agents"], "hello#12"), "who", "what", "age", "detail") == (
        "hello-3", "session on its branch", "", "EX-12")
    assert where(out, "hello#12") == ["agents"]


def test_a_finished_draft_is_the_users_once_its_builder_has_left(busy):
    out = busy()
    assert where(out, "hello#4") == ["agents"]
    assert where(out, "hello#5") == ["focus"]
    assert get(out["focus"], "hello#5") == {
        "key": "hello#5", "title": "PR 5", "what": "read it and approve", "why": "", "age": "",
        "url": "https://github.com/octocat/hello/pull/5", "detail": "draft · EX-5 · hello-1: factory: 4 approve"}


def test_a_wait_for_a_review_is_on_others_though_its_claim_is_alive(busy):
    out = busy()
    assert of(get(out["waiting"], "hello#6"), "what", "age") == ("waits for a review", "9h")
    assert where(out, "hello#6") == ["waiting"]


def test_ready_holds_what_only_the_users_last_step_keeps_from_landing(busy):
    out = busy()
    assert [of(row, "key", "what") for row in out["ready"]] == [
        ("hello#10", "could merge now"), ("hello#13", "accept the new pictures: screens (2 changes), then it is green")]
    assert not {"hello#10", "hello#13"} & set(keys(out["focus"]))


def test_ready_takes_a_step_before_the_merge_and_shows_what_an_approval_says(board):
    board.prs(hello_7=pr(7, "", APPLY), hello_8=pr(8, "", MERGE, approval='@mona: "no autofocus"'),
              hello_9=pr(9, "", MERGE, who=""))   # their settings leave this repo alone
    out = board()
    assert [of(row, "key", "what") for row in out["ready"]] == [
        ("hello#7", "approved and green: comment `deploy apply`"),
        ("hello#8", 'could merge now · first read @mona: "no autofocus"')]
    assert where(out, "hello#9") == ["waiting"]


def test_a_finished_draft_says_what_to_read_before_the_yes(board):
    board.prs(hello_7=pr(7, "", DRAFT, approval="why it did not land by itself: it deletes a file"))
    assert [row["what"] for row in board()["focus"]] == [
        "read it and approve · first read why it did not land by itself: it deletes a file"]


def test_asks_come_from_waiting_on_you_oldest_first(busy):
    out = busy()
    assert [row["key"] or row["what"] for row in out["focus"]] == ["hello#5", "Run the backup.", "EX-9"]
    assert get(out["focus"], "EX-9") == {"key": "EX-9", "title": "", "what": "pick an approach", "why": "",
                                         "age": "12-14", "url": "https://list.example/EX-9", "tags": ["not groomed"]}
    assert "not an ask" not in json.dumps(out)


def test_what_holds_up_a_finished_pull_request_comes_first_and_the_offer_to_groom_last(board, load):
    iso = load("items").iso
    board.items(**open_items(1, 2, 4, 5), prompt={
        "at": iso(NOW - 9 * HOUR), "not_groomed": 4, "shown_until": iso(NOW + HOUR)})
    board.prs(hello_7=pr(7, "EX-2", REVIEW), hello_8=pr(8, "EX-4", DRAFT), hello_9=pr(9, "EX-5", RED, draft=True))
    board.people([lease("ticket:EX-2", "factory: question · in French too?"),
                  lease("ticket:EX-5", "factory: question · which color?")])
    board.user("## Focus order\n\n- EX-1 a\n- EX-5 b\n- EX-2 c\n- EX-4 d\n\n## Waiting on you\n\n- EX-1: pick a limit\n"
               "- Run the backup.\n- In the docs too? | https://list.example/EX-4\n")
    assert [row["what"] for row in board()["asks"]] == [
        "answer: in French too?", "read it and approve", "In the docs too?",
        "pick a limit", "answer: which color?", "Run the backup.",
        "groom the backlog: 4 not groomed"]


def test_the_old_heading_is_read_too(board):
    board.user("## Waiting on him\n\n- Run the backup.\n\n## Waiting on you\n\n- Call the bank.\n")
    assert [row["what"] for row in board()["focus"]] == ["Run the backup.", "Call the bank."]


def test_titles_lose_their_area_and_keep_every_word(board):
    short = board.sidebar.short
    assert short("fix(semantic_layer): count accounts") == "count accounts"
    assert short("area: " + "word " * 20) == ("word " * 20).strip()


def test_an_ask_is_not_about_the_item_that_its_link_leads_to(board):
    board.items(**open_items(1, 9))
    board.people([lease("ticket:EX-9", "factory: 1 groom")])
    board.user("## Waiting on you\n\n- EX-1: do the same as here | https://list.example/EX-9\n")
    out = board()
    assert where(out, "EX-1") == ["focus"] and where(out, "EX-9") == ["agents"]


def test_a_gap_beside_a_pr_is_an_ask_of_its_own_until_it_is_answered(board):
    gap = "Gap beside hello#7: renaming a file has the same mistake. this PR / new PR / item"
    board.user(f"## Waiting on you\n\n- {gap} | https://github.com/octocat/hello/pull/7 (since 2026-12-24)\n")
    board.prs(hello_7=pr(7, say=REVIEW))
    assert [row["what"] for row in board()["focus"]] == [gap] and keys(board()["waiting"]) == ["hello#7"]
    board.prs()   # merged
    assert [row["what"] for row in board()["focus"]] == [gap]


def test_a_question_of_a_worker_is_an_ask_and_a_result_being_checked_is_work(board):
    board.items(EX_1=picked(), EX_2=picked(), EX_3=item())
    board.user("## Focus order\n\n- EX-1 lint\n- EX-2 key rotation\n- EX-3 ramp\n\n## Waiting on you\n\n"
               "- EX-3: pick a limit (since 2026-12-15)\n- Run the backup. (since 2026-12-13)\n")
    board.people([lease("ticket:EX-1", "factory: question · on the host or in the container?", since=5 * MIN),
                  lease("ticket:EX-2", "factory: checking · key rotation", since=3 * MIN)])
    out = board()
    assert [of(row, "key", "title", "what", "age") for row in out["focus"]] == [
        ("EX-1", "lint", "answer: on the host or in the container?", "5m"), ("EX-3", "ramp", "pick a limit", "12-15"),
        ("", "", "Run the backup.", "12-13")]
    assert of(get(out["agents"], "EX-2"), "what", "title") == ("checking worker result", "key rotation")
    assert keys(out["next"]) == [] and keys(out["agents"]) == ["EX-2"]


def test_a_claim_on_an_item_puts_its_pr_among_the_agents_in_the_claims_words(board):
    board.items(EX_93=picked())
    board.prs(hello_58=pr(58, "EX-93", since=MIN))
    board.people([lease("ticket:EX-93", "factory: 5 finish · mend 12 tests (hello#58)", since=MIN)])
    out = board()
    assert [of(row, "key", "title", "what", "who") for row in out["agents"]] == [
        ("hello#58", "mend 12 tests", "finishing", "hello-1")]
    assert everywhere(out) == ["hello#58"]
    board.people()
    board.prs(hello_58=pr(58, "EX-93", since=20 * MIN))
    out = board()
    assert get(out["stalled"], "hello#58")["meta"] == "no agent on it" and everywhere(out) == ["hello#58"]


def test_a_finished_draft_that_asks_something_says_so_before_the_approval(board):
    board.prs(hello_1=pr(1, "", {**DRAFT, "action": 'a finished draft; asks you: "in French too?"'}))
    assert [row["what"] for row in board()["focus"]] == ['read it and approve; asks you: "in French too?"']


@pytest.mark.parametrize("say", [DRAFT, RED])
def test_a_claim_on_an_ask_without_an_item_puts_its_pr_among_the_agents(board, say):
    board.prs(hello_8=pr(8, "", say, 20 * MIN, branch="feat/dark-mode"))
    board.people([lease("ticket:dark-mode", "factory: 3 build · dark mode")])
    out = board()
    assert [of(row, "key", "title", "what", "who") for row in out["agents"]] == [
        ("hello#8", "dark mode", "building", "hello-1")]
    assert everywhere(out) == ["hello#8"]


def test_the_first_of_two_claims_is_shown(board):
    board.prs(hello_7=pr(7, "EX-1", since=HOUR))
    for first, second in ((20, 10), (10, 20)):
        board.people([lease("ticket:EX-1", "factory: 3 build", since=first * MIN),
                      lease("pr:hello#7", "factory: 5 finish", "two", since=second * MIN)],
                     [("two", "hello-9", os.getpid(), NOW, None, "main", "")])
        assert board()["agents"][0]["what"] == ("building" if first > second else "finishing")


def test_a_question_about_an_item_is_asked_on_the_row_of_its_pr(board):
    board.items(EX_1=picked(), EX_3=item())
    board.prs(hello_7=pr(7, "EX-1", since=HOUR))
    board.user("## Focus order\n\n- EX-1 lint [due 2026-12-26]\n\n## Waiting on you\n\n- EX-3: pick a limit\n")
    board.people([lease("ticket:EX-1", "factory: question · which one?", since=5 * MIN),
                  lease("ticket:EX-3", "factory: 1 groom")])   # no second row beside the ask
    out = board()
    assert [of(row, "key", "what", "why", "age") for row in out["focus"]] == [
        ("hello#7", "answer: which one?", "due Sat 12-26", "5m"), ("EX-3", "pick a limit", "", "")]
    assert everywhere(out) == ["hello#7", "EX-3"]


def test_a_question_about_an_item_with_two_prs_is_asked_once(board):
    board.items(EX_1=picked())
    board.prs(hello_7=pr(7, "EX-1", since=HOUR), hello_8=pr(8, "EX-1", since=HOUR))
    board.people([lease("ticket:EX-1", "factory: question · which one?", since=5 * MIN)])
    out = board()
    assert [of(row, "key", "what") for row in out["focus"]] == [("hello#7", "answer: which one?")]
    assert where(out, "hello#8") == ["next"]


def test_a_question_about_an_ask_without_an_item_is_one_row(board):
    board.user("## Waiting on you\n\n- dark-mode: blue or green? (since 2026-12-24)\n")
    board.people([lease("ticket:dark-mode", "factory: question · blue or green?", since=5 * MIN)])
    assert [of(row, "key", "what") for row in board()["focus"]] == [("", "dark-mode: blue or green?")]
    board.prs(hello_8=pr(8, branch="feat/dark-mode"))
    assert [of(row, "key", "what") for row in board()["focus"]] == [("hello#8", "answer: blue or green?")]
    # The session that asked is closed: its claim asks nothing any more, so the line has to.
    board.people([lease("ticket:dark-mode", "factory: question · blue or green?", "gone")])
    assert ("", "dark-mode: blue or green?") in [of(row, "key", "what") for row in board()["focus"]]


def test_a_claim_on_a_task_is_a_row_of_its_own(board):
    board.people([lease("task:demo-deck", "factory: checking · a deck about queries", since=4 * MIN),
                  lease("task:other", "indexing")])   # another tool's
    assert [of(row, "key", "title", "what", "age", "who") for row in board()["agents"]] == [
        ("demo-deck", "a deck about queries", "checking worker result", "4m", "hello-1")]


# ---- the watcher, the pauses and the lines that can't be read

def test_a_watcher_that_stopped_comes_first(busy):
    assert "PR watcher" not in keys(busy()["focus"])
    os.utime(busy.store.WATCH(), (NOW - 30 * MIN, NOW - 30 * MIN))
    assert of(busy()["focus"][0], "key", "what", "age") == ("PR watcher", "stopped: PR rows may be out of date", "30m")


def test_no_files_at_all_is_only_the_watchers_row(board):
    board.settings(parts=[])
    board.store.WATCH().unlink()
    watcher = {"key": "PR watcher", "title": "", "what": "has not run: no PR rows", "why": "", "age": "", "url": ""}
    assert board() == {
        "paused": "", "ready": [], "focus": [watcher], "asks": [watcher], "yours": [], "stalled": [],
        "start": {"build": [], "groom": []},
        "next": [], "agents": [], "waiting": [], "coming": [], "folds": [], "links": {}, "sets": [],
        "pulse": [{"text": "watcher ?"}, {"text": "workers 0 build/0"}, {"text": "0 groom/0"}]}


def test_without_switchboard_nobody_can_say_who_is_on_what(board, load):
    (board.world.tmp / "switchboard.db").unlink()
    with pytest.raises(load("ship").Fail, match="switchboard is not in use"):
        board()


def test_a_pause_folds_its_items_and_prs_into_one_line(busy):
    busy.pauses(**{"EX-1": (3 * DAY, "search work"), "hello#10": (DAY, ""), "EX-8": (DAY, "")})
    out = busy()
    assert where(out, "hello#1") == where(out, "hello#10") == where(out, "EX-8") == []
    assert keys(fold(out, "paused")["rows"]) == ["EX-8", "hello#10", "EX-1"]   # the soonest end first
    assert fold(out, "paused")["label"] == "paused to 12-25"
    assert fold(out, "paused")["rows"][2] == {"key": "EX-1", "title": "search work", "what": "paused until 12-27",
                                              "why": "", "age": "", "url": ""}
    busy.pauses(**{"EX-1": (DAY, "search work: no time"), "EX-8": (2 * DAY, "search work: later")})
    assert fold(busy(), "paused")["label"] == "search work paused to 12-25"
    busy.pauses(**{"EX-1": (DAY, "search work"), "EX-8": (2 * DAY, "flag cleanup")})
    assert fold(busy(), "paused")["label"] == "paused to 12-25"


def test_an_ask_about_a_paused_item_waits_too(busy):
    busy.pauses(**{"EX-9": (DAY, "")})
    assert where(busy(), "EX-9") == []


def test_a_pause_that_ended_asks_what_now_and_hides_nothing(busy):
    busy.pauses(**{"EX-2": (-2 * HOUR, "flag cleanup"), "EX-3": (-2 * HOUR, "flag cleanup")})
    out = busy()
    assert of(get(out["focus"], "EX-2 +1"), "title", "what", "age", "detail") == (
        "flag cleanup", "paused ended 12-24: resume, extend or clear", "2h", "EX-2 EX-3")
    assert where(out, "hello#2") == ["stalled"]


def test_a_pause_of_what_is_over_is_no_row_and_holds_nothing(board):
    """hello#7 has merged, and EX-1 is done. What waited for the pull request may start, long before the pause ends."""
    board.items(EX_2=picked(), done=["EX-1"])
    board.pauses(**{"octocat/hello#7": (DAY, "search work"), "EX-1": (-HOUR, "search work")})
    board.user("## Focus order\n\n- EX-2 the export [after hello#7]\n")
    out = board()
    assert out["focus"] == [] and out["folds"] == []
    assert of(get(out["next"], "EX-2"), "what", "tags") == ("ready to start", ["ready"])


def test_their_order_may_name_an_item_as_its_file_writes_it(board):
    board.items(done=["hello#EX-3"], **{"hello#EX-1a": picked(), "hello#EX-2": picked(), "hello#EX-4": picked(),
                                        "hello#docs": picked()})
    board.user("## Focus order\n\n- EX-1a EX-4 pair\n- EX-2 docs again [after EX-1a]\n- docs first\n- EX-3 over\n")
    assert [of(row, "key", "title", "blocked") for row in board()["next"]] == [
        ("hello#EX-1a", "pair", None), ("hello#EX-2", "docs again", "blocked by hello#EX-1a (todo)"),
        ("hello#docs", "first", None)]


def test_a_mistake_in_user_md_costs_only_its_own_line(board):
    board.items(EX_1=picked(), EX_2=picked(), EX_3=picked(), EX_4=picked(), EX_5=picked(), EX_6=picked(),
                EX_7=picked(), EX_8=picked(), EX_9=picked())
    board.user("""## Focus order

- EX-1 one [due Friday]
- EX-2 two
- EX-3 three [soon]
- EX-4 four [after EX-1 and EX-2]
- EX-5 five [hold] [hold]
- EX-7 seven [hold until Friday]
- EX-8 eight [you or mona]
- EX-9 nine [due 2026-12-24..26]
- EX-6 six
- [notes](https://a.example) stay a link

## Agent targets

Target build agents: 9
Target groom agents: two

## Timers

- tomorrow EX-2 look again
- 2026-02-30 EX-2 no such day
- 2026-12-30..2026-12-29 EX-2 backwards

## Waiting on you

- EX-2: pick (since yesterday)
- Call the bank. (since 2026-99-99)
""")
    out = board()
    wrong = out["focus"][0]
    assert wrong["key"] == "user.md"
    for said in ('"EX-1 one [due Friday]": [due Friday] has to look like [due 2026-12-30], and only once',
                 '"EX-3 three [soon]": there is no [soon], only [due 2026-12-30], [planned 2026-12-30..2027-01-02], '
                 "[after EX-9], [hold], [you]",
                 '"EX-4 four [after EX-1 and EX-2]": [after EX-1 and EX-2] has to look like [after EX-9]',
                 '"EX-5 five [hold] [hold]": [hold] has to look like [hold], and only once',
                 '"EX-7 seven [hold until Friday]": [hold until Friday] has to look like [hold], and only once',
                 '"EX-8 eight [you or mona]": [you or mona] has to look like [you], and only once',
                 '"EX-9 nine [due 2026-12-24..26]": [due 2026-12-24..26] has to look like [due 2026-12-30]',
                 '"tomorrow EX-2 look again": a timer starts with 2026-12-30T09:00Z',
                 '"2026-02-30 EX-2 no such day": a timer', '"2026-12-30..2026-12-29 EX-2 backwards": a timer',
                 '"Target groom agents: two": a target looks like',
                 '"Call the bank. (since 2026-99-99)": the day has to look like (since 2026-12-30)'):
        assert said in wrong["what"], said
    assert "notes" not in wrong["what"]
    # Nothing starts on a line that says something nobody could read; the others go on.
    assert [of(row, "key", "what", "tags") for row in out["next"]][:7] == [
        (f"EX-{n}", "its line in user.md can't be read", ["on hold"]) for n in (1, 3, 4, 5, 7, 8, 9)]
    assert keys(out["start"]["build"]) == ["EX-6"]
    assert [of(row, "key", "what") for row in out["focus"][1:]] == [
        ("EX-2", "pick (since yesterday)"), ("", "Call the bank.")]


def test_a_healthy_user_md_has_no_row_about_itself(busy):
    assert "user.md" not in keys(busy()["focus"])


# ---- a whole day: the Focus order, asks and waits, low and paused work

ORDER = """## Focus order

- EX-29 test day Sat 12-26 [due 2026-12-26] [hold] [after hello#69]
- EX-45 + EX-80 hello#69 outcome cards
- EX-92 lint
- EX-60 key rotation [due 2027-01-03] [after hello#69]
- EX-32 ramp queries
- EX-46 one-batch ramp [after EX-29]
- EX-47 ramp doc
- low: EX-48 EX-49 EX-50 EX-51 EX-52 M10 drafts

## Waiting on you

- EX-45 + EX-80: accept the pictures on hello#69 | https://github.com/octocat/hello/pull/69 (since 2026-12-15)
- EX-30: accept the pictures on hello#42 | https://github.com/octocat/hello/pull/42 (since 2026-12-14)
- Run the backup. (since 2026-12-13)
- EX-32: pick the limit | https://list.example/EX-32 (since 2026-12-15)

## Waiting on others

- hello#69: mona: a stronger mark? | https://github.com/octocat/hello/pull/69#c1 (since 2026-12-15)
- EX-47: hubot: who owns the doc | https://github.com/octocat/notes/pull/31 (since 2026-12-14)
- hello#42: mona: an answer on a merged PR (since 2026-12-14)
"""
GROOM = lease("ticket:EX-92", "factory: 1 groom · the linter fails in the container", since=12 * MIN)


@pytest.fixture
def day(board):
    board.items(**open_items(29, 30, 32, 45, 46, 47, 48, 49, 50, 51, 52, 60, 80, 92, 1, 2))
    say = lease("ticket:EX-45", "factory: 4 approve and test · outcome cards (hello#69)", since=14 * MIN)
    board.people([say, ("ticket:EX-80", *say[1:]), GROOM])
    board.prs(hello_69=pr(69, "EX-45 EX-80", PICTURES_FIRST, 10 * MIN, title='EX-45: show "not run" on a write'),
              hello_93=pr(93, "EX-48", DRAFT, 10 * HOUR), hello_98=pr(98, "EX-49", since=10 * HOUR),
              hello_103=pr(103, "EX-50", since=5 * MIN), hello_107=pr(107, "EX-51", since=10 * HOUR),
              hello_13=pr(13, "EX-1", DRAFT, 10 * HOUR), hello_71=pr(71, "EX-2", PICTURES, 10 * HOUR),
              hello_58=pr(58, "", DRAFT, 10 * HOUR))
    board.pauses(**dict.fromkeys(("EX-1", "EX-2"), (7 * DAY, "search work: skipped for now")))
    board.user(ORDER)
    return board


def test_every_item_and_pr_of_a_day_is_one_row(day):
    out = day()
    assert sorted(everywhere(out)) == sorted(set(everywhere(out)))


def test_focus_follows_the_users_order_and_an_ask_off_it_stays(day):
    out = day()
    assert [row["key"] or row["what"] for row in out["focus"]] == ["hello#69", "hello#58", "EX-32", "Run the backup."]
    assert of(out["focus"][0], "title", "what", "why", "age", "detail") == (
        "outcome cards", "accept the new pictures: screens (1 change); waits for a review", "", "10m",
        "ready · EX-45 EX-80 · hello-1: factory: 4 approve and test · outcome cards (hello#69) · waiting on mona: a "
        "stronger mark?")
    assert out["ready"] == []   # it still waits for its review
    assert of(out["focus"][2], "title", "what", "url") == (
        "ramp queries", "pick the limit", "https://list.example/EX-32")
    assert "EX-30" not in everywhere(out)   # its PR is merged


def test_next_is_the_order_without_what_another_part_shows(day):
    out = day()
    assert keys(out["next"]) == ["EX-29", "EX-60", "EX-46"]
    assert of(out["next"][0], "title", "what", "why", "warn", "tags") == (
        "test day", "say go", "due Sat 12-26", True, ["on hold"])
    assert of(out["next"][1], "why", "warn") == ("due Sun 01-03", None)
    assert [of(row, "what", "tags", "blocked") for row in out["next"][1:]] == [
        ("", ["blocked"], "blocked by hello#69 (in review)"), ("", ["blocked"], "blocked by EX-29 (on hold)")]
    assert "after" not in " ".join(row["what"] + row["why"] for part in PARTS for row in out[part])


def test_agents_say_what_they_do_and_since_when(day):
    assert [of(row, "key", "title", "what", "age") for row in day()["agents"]] == [
        ("EX-92", "the linter fails in the container", "grooming", "12m")]


def test_a_wait_without_another_row_is_a_row(day):
    out = day()
    assert of(get(out["waiting"], "EX-47"), "title", "what", "age") == ("ramp doc", "hubot: who owns the doc", "12-14")
    assert keys(out["waiting"]) == ["EX-47"]


@pytest.mark.parametrize("name, more", [("hello#7", {}),
                                        ("octocat/hello#7", {"mona/hello#3": pr(3, repo="mona/hello")})])
def test_a_paused_pr_stays_folded_when_a_second_repo_of_its_name_joins(board, name, more):
    board.pauses(**{"octocat/hello#7": (DAY, "")})
    board.rows({name: pr(7), **more})
    assert [keys(fold["rows"]) for fold in board()["folds"]] == [[name]]


def test_the_folds_hold_only_low_and_paused_work(day):
    out = day()
    low = fold(out, "low")
    assert low["label"] == "M10 drafts (low)"
    assert sorted(keys(low["rows"])) == ["EX-52", "hello#103", "hello#107", "hello#93", "hello#98"]
    assert get(low["rows"], "hello#98")["what"] == "red: lint" and get(low["rows"], "EX-52")["what"] == "no PR"
    assert out["stalled"] == []
    assert fold(out, "paused")["label"] == "search work paused to 12-31"
    assert [one["id"] for one in out["folds"]] == ["low", "paused"]


def test_an_agent_at_work_and_a_pr_on_others_leave_next(day):
    day.people([lease("ticket:EX-60", "factory: 3 build · key rotation", since=14 * MIN), GROOM])
    rows = day.store.load(day.store.WATCH())
    rows["hello#69"].update(who="others", action="still running: tests")
    day.rows(rows)
    out = day()
    assert sorted(everywhere(out)) == sorted(set(everywhere(out)))
    assert keys(out["agents"]) == ["EX-60", "EX-92"]
    assert get(out["waiting"], "hello#69")["what"] == "still running: tests · mona: a stronger mark?"
    assert where(out, "hello#69") == ["waiting"]
    assert [of(row, "key", "what", "tags", "blocked") for row in out["next"]] == [
        ("EX-29", "say go", ["on hold"], "blocked by hello#69 (in review)"),
        ("EX-46", "", ["blocked"], "blocked by EX-29 (on hold)")]


def test_a_low_line_without_words_still_has_a_name_for_its_fold(board):
    board.items(EX_1=item())
    board.user("## Focus order\n\n- low: EX-1\n")
    assert fold(board(), "low")["label"] == "low (low)"


def test_a_low_line_that_names_nothing_is_not_lost(board):
    board.user("## Focus order\n\n- low: tidy the desk\n")
    assert [of(row, "title", "what") for row in fold(board(), "low")["rows"]] == [("tidy the desk", "no PR")]


# ---- tags

@pytest.fixture
def tags(board):
    board.user("""## Focus order

- EX-11 not groomed yet
- EX-12 brief out
- EX-13 approach picked
- EX-14 blocked one
- EX-15 held one [hold]
- EX-16 groomed, not picked
- UTF-8 is no item

## Waiting on you

- EX-12: pick an approach | https://list.example/EX-12 (since 2026-12-15)
- EX-93: read and test hello#58, flip to ready | https://github.com/octocat/hello/pull/58 (since 2026-12-15)
""")
    board.prs(hello_58=pr(58, "EX-93", DRAFT, 10 * MIN))
    board.records = {"EX_11": item(), "EX_12": item(groomed=True, needs_input=True), "EX_13": picked(),
                     "EX_14": picked(blocked_by=["EX-34", "EX-99"]), "EX_15": picked(), "EX_16": item(groomed=True),
                     "EX_20": item(title="audit log export", due="2026-12-25", priority=2), "EX_21": item(),
                     "EX_93": item()}
    board.items(suggested=["EX-20", "EX-13"], **board.records)
    return board


def test_each_row_of_next_has_its_state_and_a_suggested_one_comes_last(tags):
    out = tags()
    assert [of(row, "key", "tags", "what") for row in out["next"]] == [
        ("EX-11", ["not groomed"], "needs grooming"), ("EX-13", ["ready"], "ready to start"),
        ("EX-14", ["blocked"], ""), ("EX-15", ["on hold"], "say go"), ("", None, "on none of your lists"),
        ("EX-20", ["suggested", "not groomed"], "confirm to add to your order")]
    assert out["next"][4]["title"] == "UTF-8 is no item"
    assert get(out["next"], "EX-14")["blocked"] == "blocked by EX-34, EX-99"
    assert of(get(out["next"], "EX-20"), "title", "why", "warn") == ("audit log export", "due Fri 12-25", True)
    assert "tagsNote" not in out


def test_an_item_that_needs_input_is_an_ask_in_one_row(tags):
    out = tags()
    assert [of(row, "key", "what", "tags") for row in out["focus"]] == [
        ("hello#58", "read it and approve", None), ("EX-12", "pick an approach", ["needs input"]),
        ("EX-16", "give your input", ["needs input"])]
    assert where(out, "EX-12") == ["focus"]


def test_an_item_that_needs_input_is_no_ask_where_something_else_stops_it(board):
    asks = item(groomed=True, needs_input=True)
    board.items(EX_1=asks, EX_2=asks, EX_3=asks, EX_4=asks)
    board.user("## Focus order\n\n- EX-1 at work\n- EX-2 held [hold]\n- EX-3 paused\n- low: EX-4 some day\n")
    board.people([lease("ticket:EX-1", "factory: 1 groom")])
    board.pauses(**{"EX-3": (DAY, "")})
    out = board()
    assert [row["what"] for row in out["focus"]] == ["nothing can start · EX-2: say go"]
    assert everywhere(out) == ["EX-1", "EX-2", "EX-4", "EX-3"]
    # A question about a held item is still one, and does not say that the item is on hold.
    board.user("## Focus order\n\n- EX-2 held [hold]\n\n## Waiting on you\n\n- EX-2: which limit?\n")
    assert [of(row, "key", "what", "tags") for row in board()["focus"]] == [("EX-2", "which limit?", ["needs input"])]


def test_a_pr_that_a_line_of_waiting_on_you_names_keeps_its_own_row(tags):
    assert where(tags(), "hello#58") == ["focus"] and [one["id"] for one in tags()["folds"]] == []


def test_old_reads_give_no_tags_but_the_users_own(tags):
    tags.items(read=3 * HOUR, suggested=["EX-20"], **tags.records)
    out = tags()
    assert [of(row, "key", "tags", "what") for row in out["next"]] == [
        ("EX-11", None, ""), ("EX-13", None, ""), ("EX-14", None, ""), ("EX-15", ["on hold"], "say go"),
        ("EX-16", None, ""), ("", None, "")]
    assert out["tagsNote"] == "tags stale" and out["start"] == {"build": [], "groom": []}


def test_one_part_that_is_not_read_any_more_costs_only_its_items(tags):
    tags.settings(parts=["my-list", "other-list"])
    records = {**tags.records, "EX_13": picked(part="other-list"), "EX_20": item(part="other-list")}
    tags.items(suggested=["EX-20", "EX-21"], **records)
    tags.store.save(tags.store.READS(), {"parts": {"other-list": {"read": NOW - 3 * HOUR}, "my-list": {"read": NOW}}})
    out = tags()
    assert get(out["next"], "EX-13").get("tags") is None and get(out["next"], "EX-11")["tags"] == ["not groomed"]
    assert keys(out["next"])[-1] == "EX-21" and "EX-20" not in keys(out["next"])
    assert out["tagsNote"] == "tags stale"


def test_before_the_first_read_the_tags_are_missing_only_where_a_list_is_on(tags):
    tags.store.ITEMS().unlink()
    tags.settings(parts=["my-chat"])
    assert "tagsNote" not in tags()
    tags.settings(parts=["my-list"])
    out = tags()
    assert out["tagsNote"] == "tags stale"
    assert {tuple(row.get("tags") or ()) for row in out["next"]} == {(), ("on hold",)}


@pytest.mark.parametrize(("asked", "until", "shown"), [(HOUR, HOUR, [("groom the backlog: 4 not groomed", "1h")]),
                                                       (HOUR, -MIN, []), (25 * HOUR, -HOUR, [])])
def test_the_question_to_groom_shows_until_it_is_dismissed_or_a_day_old(tags, load, asked, until, shown):
    iso = load("items").iso
    tags.items(prompt={"at": iso(NOW - asked), "not_groomed": 4, "shown_until": iso(NOW + until)}, **tags.records)
    assert [of(row, "what", "age") for row in tags()["focus"] if row["what"].startswith("groom")] == shown


def test_a_question_about_points_has_its_buttons(board):
    board.items(EX_45=item())
    board.user("## Waiting on you\n\n- EX-45: outcome on the card · set points? (recommended 3: 180 lines, 2 days) "
               "[points 1,2,3,5] | https://list.example/EX-45 (since 2026-12-15)\n")
    ask = get(board()["focus"], "EX-45")
    assert of(ask, "title", "what", "url", "age") == (
        "outcome on the card", "set points? (recommended 3: 180 lines, 2 days)", "https://list.example/EX-45", "12-15")
    assert [(one["label"], one["prompt"]) for one in ask["choices"]] == [
        ("1", "set EX-45 to 1 point"), ("2", "set EX-45 to 2 points"), ("3 (rec)", "set EX-45 to 3 points"),
        ("5", "set EX-45 to 5 points"), ("skip", "skip points for EX-45")]


def test_what_an_item_of_the_order_says_when_nobody_is_on_it(board):
    board.user("## Focus order\n\n" + "".join(f"- EX-{n} x\n" for n in range(1, 9)))
    board.items(EX_1=item(), EX_2=picked(state="started", status="In Progress"), EX_3=picked(),
                EX_4=picked(blocked_by=["EX-9"]), EX_5=picked(mine=False), EX_6=picked(trusted=False),
                EX_7=picked(state="landed", status="In Review", done=True, landed=True), EX_8=picked(rests=True),
                EX_9=item(status="In Review"))
    assert [of(row, "tags", "what") for row in board()["next"]] == [
        (["not groomed"], "needs grooming"), (["ready"], "in progress"), (["ready"], "ready to start"),
        (["blocked"], ""),
        (["ready"], "say go: it is assigned to someone else"),
        (["ready"], "say go: someone outside your team wrote it"), (None, "merged: close it"),
        (["ready"], "say go: one of its pull requests has merged")]


def test_a_line_of_the_order_whose_items_are_all_done_is_no_row_and_no_date(board):
    """EX-1 left the lists, and EX-2 is done since the last read. EX-3 still has a pull request, EX-5 is open."""
    board.items(EX_2=picked(state="done", done=True), EX_5=picked(), done=["EX-1", "EX-3", "EX-4"])
    board.prs(hello_7=pr(7, "EX-3", REVIEW))
    board.user("""## Focus order

- EX-1 the ramp [due 2026-12-25]
- EX-2 + EX-1 the export [planned 2026-12-26]
- EX-3 the import [due 2026-12-27]
- EX-4 + EX-5 the page [due 2026-12-28]
- low: EX-1 the rest
""")
    out = board()
    assert [of(row, "key", "title") for row in out["next"]] == [("EX-4", "the page")]
    assert keys(out["coming"]) == ["EX-3", "EX-4 EX-5"]
    assert get(out["waiting"], "hello#7")["title"] == "the import" and out["folds"] == []


def test_the_users_own_date_counts_before_the_trackers(board):
    board.items(EX_1=item(due="2026-12-25"), EX_2=item(due="2026-12-25"), EX_3=item())
    board.user("## Focus order\n\n- EX-1 a\n- EX-2 b [due 2026-12-28]\n- EX-3 c\n")
    assert [of(row, "why", "warn") for row in board()["next"]] == [
        ("due Fri 12-25", True), ("due Mon 12-28", None), ("", None)]


def test_a_suggested_item_that_shows_already_is_not_suggested(board):
    board.items(EX_7=item(blocked_by=["EX-6"]), **open_items(1, 2, 3, 4, 5, 6),
                suggested=[f"EX-{n}" for n in range(1, 8)])
    board.prs(hello_7=pr(7, "EX-1", REVIEW))
    board.people([lease("ticket:EX-2", "factory: 1 groom")])
    board.pauses(**{"EX-5": (DAY, "")})
    board.user("## Waiting on you\n\n- EX-3: pick a limit\n\n## Waiting on others\n\n- EX-4: mona signs\n")
    out = board()
    assert [of(row, "key", "tags") for row in out["next"]] == [
        ("EX-6", ["suggested", "not groomed"]), ("EX-7", ["suggested", "blocked"])]
    assert sorted(everywhere(out)) == ["EX-2", "EX-3", "EX-4", "EX-5", "EX-6", "EX-7", "hello#7"]


def test_past_three_asks_an_item_of_the_order_says_your_turn_on_its_line(board):
    board.items(EX_1=item(), EX_2=item(), EX_3=item(), EX_4=item(groomed=True, needs_input=True))
    order = "## Focus order\n\n- EX-1 a\n- EX-2 b\n- EX-3 c\n- EX-4 d\n"
    board.user(order)
    out = board()
    assert of(out["focus"][0], "key", "what", "tags") == ("EX-4", "give your input", ["needs input"])
    assert "EX-4" not in keys(out["next"])
    asks = "\n## Waiting on you\n\n- EX-1: a\n- EX-2: b\n- EX-3: c\n"
    board.user(f"{order}{asks}")
    out = board()
    assert keys(out["focus"]) == ["EX-1", "EX-2", "EX-3"]
    assert get(out["next"], "EX-4")["what"] == "your turn: give your input"
    assert [of(row, "key", "what") for row in out["asks"][3:]] == [("EX-4", "give your input")]
    # needs.py finds the link of each of them by its own name.
    board.items(EX_5=item(url="https://list.example/EX-5"), **open_items(1, 2, 3, 4))
    board.user(order.replace("EX-4", "EX-4 EX-5") + asks + "- EX-5: d\n")
    out = board()
    assert keys(out["next"]) == ["EX-4"] and keys(out["asks"][3:]) == ["EX-5"]
    assert out["links"] == {"EX-5": "https://list.example/EX-5"}


def test_a_second_ask_about_an_item_whose_first_is_shown_stays_beside_it(board):
    board.items(**open_items(1, 2))
    board.user("## Focus order\n\n- EX-1 a\n- EX-2 b\n\n## Waiting on you\n\n- EX-1: one (since 2026-12-14)\n"
               "- EX-1: two\n- EX-2: three (since 2026-12-14)\n- EX-2: four\n")
    out = board()
    assert [row["what"] for row in out["focus"]] == ["one", "two", "three", "four"]
    assert out["next"] == []


def test_the_line_of_an_ask_past_the_third_also_says_who_else_is_waited_on(board):
    board.items(**open_items(1, 2, 3, 5), EX_4=item(groomed=True, needs_input=True))
    order = "## Focus order\n\n" + "".join(f"- EX-{n} item {n}\n" for n in range(1, 6))
    asks = "\n## Waiting on you\n\n" + "".join(f"- EX-{n}: pick {n}\n" for n in (1, 2, 3, 5))
    board.user(f"{order}{asks}\n## Waiting on others\n\n- EX-4: mona sends the numbers\n- EX-5: mona signs\n")
    board.people([lease("ticket:EX-4", "factory: 2 pick")])
    assert [of(row, "key", "what") for row in board()["next"]] == [
        ("EX-4", "your turn: give your input · waiting on your pick · waiting on mona sends the numbers"),
        ("EX-5", "your turn: pick 5 · waiting on mona signs")]
    # With pull requests of the item, the wait stands with the one that others hold up.
    board.prs(notes_8=pr(8, "EX-5", REVIEW, repo="octocat/notes"), hello_7=pr(7, "EX-5", DRAFT))
    out = board()
    assert keys(out["asks"]) == ["hello#7", "EX-1", "EX-2", "EX-3", "EX-4"]
    assert get(out["waiting"], "notes#8")["what"] == "waits for a review · mona signs"


# ---- what waits on others, what is held, what is blocked

@pytest.mark.parametrize("minutes", [7, 20])
def test_a_wait_on_others_wins_over_an_agents_step(board, minutes):
    board.items(EX_29=item(), EX_46=item(), EX_93=item())
    board.prs(hello_58=pr(58, "EX-93", since=minutes * MIN))
    board.user("""## Focus order

- EX-29 test day [hold]
- EX-46 one-batch ramp [after EX-29]

## Waiting on others

- hello#58: two heads; the fix of mona https://github.com/octocat/hello/pull/25, then the checks again | \
https://github.com/octocat/hello/pull/58 (since 2026-12-15)
""")
    out = board()
    assert of(get(out["waiting"], "hello#58"), "what", "tags", "blocked", "url", "age", "detail") == (
        "two heads; the fix of mona hello#25, then the checks again", ["blocked"], "blocked by hello#25",
        "https://github.com/octocat/hello/pull/58", "12-15", "ready · EX-93 · " + (
            "queued · 7m · red: lint" if minutes == 7 else "red: lint"))
    assert out["folds"] == out["agents"] == out["stalled"] == []
    assert not {"prompt", "meta"} & get(out["waiting"], "hello#58").keys()
    assert [of(row, "key", "what", "tags", "blocked") for row in out["next"]] == [
        ("EX-29", "say go", ["on hold"], None), ("EX-46", "", ["blocked"], "blocked by EX-29 (on hold)")]
    # EX-29 is over, and the PR's item has a need of its own.
    board.items(EX_46=picked(), EX_93=item(blocked_by=["EX-80"]), EX_80=item(), done=["EX-29"])
    out = board()
    assert of(get(out["next"], "EX-46"), "what", "blocked") == ("ready to start", None)
    assert get(out["waiting"], "hello#58")["blocked"] == "blocked by hello#25, EX-80 (todo)"
    assert "tagsNote" not in out
    board.user("## Waiting on others\n\n- hello#58: two heads\n")
    assert get(board()["waiting"], "hello#58")["age"] == f"{minutes}m"   # the line has no date


def test_a_line_about_a_pr_that_is_open_no_more_is_dropped(board):
    board.items(**open_items(1, 2, 3, 4))
    board.prs(hello_7=pr(7, "EX-3", DRAFT))
    board.user("""## Waiting on you

- hello#5: read it
- EX-1: read it | https://github.com/octocat/hello/pull/5
- EX-2: pick one, as in hello#5
- EX-3: read it

## Waiting on others

- hello#6: mona looks at it
- EX-4: a change of theirs | https://github.com/octocat/notes/pull/31
""")
    out = board()
    assert [of(row, "key", "what") for row in out["focus"]] == [("hello#7", "read it and approve")]
    assert keys(out["waiting"]) == ["EX-4"]
    board.store.WATCH().unlink()   # nobody can say what is open
    out = board()
    assert keys(out["focus"]) == ["PR watcher", "hello#5", "EX-1", "EX-2", "EX-3"]
    assert keys(out["waiting"]) == ["hello#6", "EX-4"]


def test_held_work_is_neither_stalled_nor_queued(board):
    board.items(EX_31=item(), EX_32=item())
    board.user("## Focus order\n\n- EX-31 ramp [hold]\n- EX-32 export [hold]\n")
    board.prs(hello_311=pr(311, "EX-31", since=HOUR), hello_312=pr(312, "EX-31", since=MIN))
    board.people([lease("ticket:EX-32", "factory: 1 groom", "gone", 2 * HOUR, -HOUR)])
    out = board()
    assert out["stalled"] == out["agents"] == []
    assert [of(row, "key", "what", "tags", "url") for row in out["next"]] == [
        ("hello#312", "say go", ["on hold"], "https://github.com/octocat/hello/pull/312"),
        ("EX-32", "say go", ["on hold"], ""),
        ("hello#311", "", ["on hold"], "https://github.com/octocat/hello/pull/311")]
    assert "then: red: lint" in out["next"][0]["detail"]


def test_a_claim_that_ran_out_a_day_ago_is_history(board):
    board.items(EX_1=item())
    board.people([lease("ticket:EX-1", "factory: 1 groom", "gone", 2 * DAY, -DAY)])
    assert board()["stalled"] == []


def test_open_sub_items_hold_back_the_start_of_an_item_but_not_its_draft(board):
    sub = [{"key": "EX-9", "state": "open", "sub": True}]
    open_sub = {"needs": board.sidebar.parts.needs(sub), "blocked_by": ["EX-9"]}   # as a reader gives them
    board.items(EX_1=picked(**open_sub), EX_2=picked(**open_sub))
    board.prs(hello_7=pr(7, "EX-1", DRAFT))
    board.user("## Focus order\n\n- EX-1 the ramp\n- EX-2 the export\n")
    out = board()
    assert keys(out["focus"]) == ["hello#7"]
    assert get(out["next"], "EX-2")["tags"] == ["blocked"]


def test_a_blocked_items_draft_is_no_ask_but_its_items_one_row(board):
    board.items(EX_97=picked(state="started", status="In Progress"), EX_98=picked(), EX_10=picked(blocked_by=["EX-11"]),
                EX_11=item(), EX_20=item(blocked_by=["EX-11"]), EX_30=picked(), EX_40=picked())
    drafts = {f"notes_{n}": pr(n, its, DRAFT, HOUR, "octocat/notes")
              for n, its in ((6, "EX-98"), (7, "EX-10"), (8, "EX-20"), (9, "EX-30"), (11, "EX-40"))}
    board.prs(**drafts)
    board.user("""## Focus order

- EX-97 key rotation: switch, turn the old key off [you]
- EX-98 key rotation: delete the old key [after EX-97] [you]
- EX-10 vendor cleanup
- EX-30 audit export
- EX-40 free one

## Waiting on others

- EX-30: mona: lands EX-11 first | https://list.example/EX-30 (since 2026-12-15)
""")
    out = board()
    assert keys(out["focus"]) == ["notes#11"]
    assert [of(row, "key", "tags", "blocked", "url") for row in out["yours"]] == [
        ("EX-97", None, None, ""),
        ("notes#6", ["blocked"], "blocked by EX-97 (in progress)", "https://github.com/octocat/notes/pull/6")]
    assert "then: read it and approve" in out["yours"][1]["detail"]
    assert [of(row, "key", "tags", "blocked") for row in out["next"]] == [
        ("notes#7", ["blocked"], "blocked by EX-11 (todo)"), ("notes#8", ["blocked"], "blocked by EX-11 (todo)")]
    board.user("## Waiting on others\n\n- EX-20: mona tries it\n")
    assert of(get(board()["waiting"], "notes#8"), "what", "blocked") == ("mona tries it", "blocked by EX-11 (todo)")
    assert [row["detail"] for row in out["next"]] == [f"draft · EX-{n} · then: read it and approve" for n in (10, 20)]
    assert get(out["waiting"], "EX-30")["blocked"] == "blocked by EX-11 (todo)"
    assert sorted(everywhere(out)) == ["EX-30", "EX-97", "notes#11", "notes#6", "notes#7", "notes#8"]


def test_a_blocked_pr_beside_another_row_of_its_item_is_a_row_of_its_own(board):
    board.items(**open_items(1, 2, 11, 12), EX_99=item())
    board.prs(hello_1=pr(1, "EX-1"), hello_2=pr(2, "EX-2", DRAFT), hello_11=pr(11, "EX-11", DRAFT),
              hello_12=pr(12, "EX-12", DRAFT))
    board.user("## Focus order\n\n- EX-1 EX-2 pair [after EX-99]\n- EX-11 EX-12 duo [after EX-99]\n")
    out = board()
    assert sorted(of(row, "key", "tags") for row in out["next"]) == [
        ("hello#11", ["blocked"]), ("hello#12", ["blocked"]), ("hello#2", ["blocked"])]
    assert out["stalled"] == []
    # Also when the line would be that PR's row, if the other one had not taken it.
    board.user("## Focus order\n\n- EX-2 EX-1 pair [after EX-99]\n")
    out = board()
    assert where(out, "hello#2") == ["next"] and where(out, "hello#1") == ["agents"]


def test_past_three_asks_a_pr_that_its_items_line_does_not_show_stays(board):
    board.items(**open_items(1, 2, 3, 4, 5))
    board.prs(**{f"hello_{n}": pr(n, f"EX-{n}", DRAFT) for n in range(1, 6)}, hello_6=pr(6, "EX-5", DRAFT),
              notes_66=pr(66, "EX-4", REVIEW, repo="octocat/notes"))
    board.user("## Focus order\n\n" + "".join(f"- EX-{n} item {n}\n" for n in range(1, 6)))
    out = board()
    assert keys(out["focus"]) == [f"hello#{n}" for n in range(1, 6)] and out["stalled"] == []
    assert [of(row, "key", "what") for row in out["next"]] == [("hello#6", "your turn: read it and approve")]
    assert keys(out["waiting"]) == ["notes#66"]


def test_an_approved_pr_says_so_in_its_detail_and_as_a_blocker(board):
    board.items(EX_1=item(), EX_2=item())
    board.prs(hello_7=pr(7, "", MERGE, decision="REVIEW_REQUIRED"),
              hello_8=pr(8, "", REVIEW, decision="REVIEW_REQUIRED"))
    board.user("## Focus order\n\n- EX-1 follow-up [after octocat/hello#7]\n- EX-2 more [after hello#9]\n")
    out = board()
    assert get(out["next"], "EX-2").get("blocked") is None   # hello#9 is open no more
    assert get(out["ready"], "hello#7")["detail"] == "ready · approved"
    assert get(out["waiting"], "hello#8")["detail"] == "ready · review required"
    assert get(out["next"], "EX-1")["blocked"] == "blocked by hello#7 (approved)"


def test_what_a_row_is_about_and_what_is_over_blocks_nothing(board):
    board.items(EX_1=item(), EX_2=item(blocked_by=["EX-1", "EX-5"]), EX_5=item(state="landed", done=True, landed=True))
    board.prs(hello_7=pr(7, "EX-1 EX-2", DRAFT))
    board.user("## Waiting on others\n\n- EX-1: mona has to look at hello#7\n")
    out = board()
    assert [of(row, "key", "blocked") for row in out["focus"]] == [("hello#7", None)]
    assert get(out["focus"], "hello#7")["detail"] == "draft · EX-1 EX-2 · waiting on mona has to look at hello#7"


def test_a_wait_does_not_block_what_its_line_is_about(board):
    board.items(**open_items(1, 2))
    board.prs(hello_7=pr(7, "EX-1", DRAFT))
    board.user("## Waiting on others\n\n- EX-1 EX-2: mona tries EX-2 first\n")
    assert [of(row, "key", "blocked") for row in board()["focus"]] == [("hello#7", None)]


def test_a_line_that_names_an_open_pr_beside_its_item_is_that_prs_row(board):
    board.items(EX_2=item(), EX_9=item(), done=["EX-1", "EX-3"])
    board.prs(hello_8=pr(8, "", RED, HOUR))
    board.user("## Focus order\n\n- EX-1 + EX-2 hello#8 ramp [hold]\n- EX-3 + EX-9 more\n")
    assert [of(row, "key", "detail", "tags") for row in board()["next"]] == [
        ("hello#8", "ready · then: red: lint", ["on hold"]), ("EX-3", None, ["not groomed"])]


def test_lines_without_a_name_do_not_share_their_blockers(board):
    board.items(EX_1=item(), EX_2=item())
    board.user("## Focus order\n\n- write the talk [after EX-1]\n- tidy the desk\n\n## Waiting on others\n\n"
               "- mona lands EX-2 first\n- hubot answers\n\n## Waiting on you\n\n- Run the backup.\n")
    out = board()
    assert [of(row, "title", "blocked") for row in out["next"]] == [
        ("write the talk", "blocked by EX-1 (todo)"), ("tidy the desk", None)]
    assert [row.get("blocked") for row in out["waiting"]] == ["blocked by EX-2 (todo)", None]
    assert "blocked" not in out["focus"][0]


def test_nothing_can_start_names_the_users_ends_of_the_chains(board):
    order = "## Focus order\n\n- EX-97 key rotation\n- EX-98 soak [after EX-97]\n- EX-46 ramp up\n"
    records = {"EX_60": item(status="In Review", mine=False), "EX_97": picked(blocked_by=["EX-60"]), "EX_98": picked(),
               "EX_46": picked(blocked_by=["EX-32", "EX-29"]), "EX_32": item(groomed=True, needs_input=True),
               "EX_29": item()}
    board.user(order)
    board.items(**records)
    out = board()
    assert [row["what"] for row in out["focus"]] == ["nothing can start · EX-32: needs input · EX-29: not groomed"]
    assert out["asks"] == out["focus"]
    assert [row["tags"] for row in out["next"]] == [["blocked"]] * 3
    board.user(f"{order}\n## Waiting on you\n\n- EX-32: read it and save the queries (since 2026-12-15)\n")
    assert keys(board()["focus"]) == ["EX-32"]
    # items.py notes at once that EX-60 is over.
    board.user(order)
    sys.modules["items"].done("EX-60")
    out = board()
    assert of(out["next"][0], "key", "tags", "blocked") == ("EX-97", ["ready"], None) and out["focus"] == []


def test_nothing_can_start_also_names_a_draft_and_what_is_on_hold(board):
    board.items(EX_1=picked(), EX_2=picked(), EX_3=item())
    board.prs(hello_7=pr(7, "EX-3", DRAFT), hello_8=pr(8, "", REVIEW))
    board.user("## Focus order\n\n- EX-1 a [after hello#7]\n- EX-2 b [hold]\n- low: EX-3 c\n"
               "- EX-1 again [after hello#8]\n")
    assert [row["what"] for row in board()["focus"]] == [
        "nothing can start · hello#7: read it and approve · EX-2: say go"]
    assert board()["next"][0]["blocked"] == "blocked by hello#7 (draft), hello#8 (in review)"


def test_nothing_can_start_follows_each_chain_to_its_end(board):
    def said(order, **records):
        board.user(f"## Focus order\n\n{order}")
        board.items(**records)
        return [row["what"] for row in board()["focus"]]
    chain = {"EX_1": picked(blocked_by=["EX-2"]), "EX_2": item(blocked_by=["EX-3"])}
    assert said("- EX-1 a\n", **chain, EX_3=item()) == ["nothing can start · EX-3: not groomed"]
    assert said("- EX-1 a\n", **chain, EX_3=item(blocked_by=["EX-2"])) == ["nothing can start · EX-3: not groomed"]
    assert said("- EX-1 a\n- EX-3 c [hold]\n", **chain, EX_3=item()) == ["nothing can start · EX-3: say go"]
    # A worker can start on EX-3, or it is somebody else's: nothing for the user to do.
    assert said("- EX-1 a\n", **chain, EX_3=picked()) == said("- EX-1 a\n", **chain, EX_3=item(mine=False)) == []


# ---- the matrix: every open PR is one visible row

def test_a_pr_that_a_mistake_in_the_rules_loses_is_shown_and_says_so(board, monkeypatch):
    board.items(EX_1=item(blocked_by=["EX-2"]))
    board.prs(hello_7=pr(7, "EX-1", DRAFT))
    board.user("## Focus order\n\n- EX-1 a\n")
    assert where(board(), "hello#7") == ["next"]
    monkeypatch.setattr(board.sidebar, "tagged", lambda line, tags: {**line, "key": ""})
    assert of(get(board()["stalled"], "hello#7"), "title", "meta") == ("a", board.sidebar.UNPLACED)

def test_each_open_pr_is_one_row_where_who_acts_next_puts_it(board):
    says = {"agent": RED, "you": DRAFT, "ship": MERGE, "others": REVIEW}
    claims = {"none": None, "agent": ("factory: 5 finish", "live", HOUR), "user": ("factory: 4 approve", "live", HOUR),
              "lapsed": ("factory: 5 finish", "gone", -MIN),
              "question": ("factory: question · which one?", "live", HOUR), "session": None}
    cases, rows, leases, sessions, order, on_user, on_others = [], {}, [], [], [], [], []
    for n, case in enumerate(((who, claim, at, owed, line) for who in says for claim in claims
                              for at in ("none", "order", "low") for owed in (MIN, HOUR)
                              for line in ("none", "others", "you")), 1000):
        who, claim, at, owed, line = case
        key, link = f"EX-{n}", f"https://github.com/octocat/hello/pull/{n}"
        rows[f"hello#{n}"] = pr(n, key, says[who], owed)
        if claims[claim]:
            purpose, holder, left = claims[claim]
            leases.append(lease(f"ticket:{key}", purpose, holder, left=left))
        if claim == "session":
            sessions.append((f"s{n}", f"session-{n}", os.getpid(), NOW, None, f"feat/{n}", ""))
        if at != "none":
            order.append(f"- {'low: ' if at == 'low' else ''}{key} item {n}")
        if line == "others":
            on_others.append(f"- hello#{n}: mona: review it | {link} (since 2026-12-15)")
        if line == "you":
            on_user.append(f"- {key}: look at hello#{n} | {link} (since 2026-12-15)")
        cases.append((n, *case))
    board.items(**open_items(*(case[0] for case in cases)))
    board.rows(rows)
    board.people(leases, sessions)
    board.user("\n\n".join(["## Focus order", "\n".join(order), "## Waiting on you", "\n".join(on_user),
                            "## Waiting on others", "\n".join(on_others)]))
    out = board()
    shown = [(part, row) for part in PARTS for row in out[part]]
    shown += [(one["id"], row) for one in out["folds"] for row in one["rows"]]
    at_ = {}
    for part, row in shown:
        for key in row["key"].split():
            at_.setdefault(key, []).append(part)
    wrong = []
    for n, who, claim, at, owed, line in cases:
        hits = at_.get(f"hello#{n}", []) + at_.get(f"EX-{n}", [])
        if len(hits) != 1 or (hits[0] in ("low", "paused") and at != "low"):
            wrong.append(("not one visible row", n, who, claim, at, owed, line, hits))
        # An ask past the first three is in `next`.
        elif line == "others" and hits[0] not in ("waiting", "ready", "focus", "next", "low"):
            wrong.append(("the line of Waiting on others did not win", n, who, claim, at, owed, hits))
        elif (who == "agent" and claim not in ("agent", "session", "question") and line != "others" and at != "low"
              and hits[0] != ("agents" if owed < 15 * MIN else "stalled")):
            wrong.append(("a step that nobody is on is queued, then stalled", n, claim, at, owed, line, hits))
    wrong += [("no rule placed it", row["key"]) for _, row in shown if row.get("meta") == board.sidebar.UNPLACED]
    assert len(cases) == 432 and wrong == []
    assert {one["id"] for one in out["folds"]} == {"low"}


# ---- what is coming, the pulse, and what may start

def test_coming_up_is_the_timers_and_the_dates_of_the_order(board):
    board.items(**open_items(90, 91, 97, 29, 46, 32))
    board.user("""## Timers

- 2026-12-24T19:34Z EX-97 the old key can go
- 2026-12-24T13:43Z EX-90 passed two hours ago
- 2026-12-23T14:43Z EX-91 passed a day ago
- 2026-12-26 EX-29 test day
- 2026-12-27..2026-12-29 EX-46 migration window
- 2027-01-23 hello#69 far out

## Focus order

- EX-29 test day [due 2026-12-26]
- EX-46 all domains [planned 2026-12-27..29]
- EX-32 ramp queries [planned 2026-12-28]
- EX-90 old keys [due 2026-12-29]
""")
    assert [of(row, "age", "key", "title", "what", "warn") for row in board()["coming"]] == [
        ("now", "EX-90", "passed two hours ago", "", True), ("in 3h50m", "EX-97", "the old key can go", "", None),
        ("Sat", "EX-29", "test day", "", None), ("Sun–Tue", "EX-46", "migration window", "", None),
        ("Mon", "EX-32", "ramp queries", "planned", None)]   # the sixth and seventh wait
    assert board(NOW + DAY)["coming"][-1]["what"] == "due"
    board.user("## Timers\n\n- 2026-12-24 EX-91 today\n- 2027-01-23 hello#69 far out\n"
               "- 2026-12-25T18:00Z call the bank\n- not a time EX-1 x\n")
    out = board()
    assert [of(row, "age", "key", "title", "warn") for row in out["coming"]] == [
        ("now", "EX-91", "today", True), ("Fri 18:00", "", "call the bank", None),
        ("01-23", "hello#69", "far out", None)]
    assert '"not a time EX-1 x": a timer' in out["focus"][0]["what"]


@pytest.mark.parametrize(("left", "said"), [(30, "in <1m"), (5 * MIN, "in 5m"), (2 * HOUR, "in 2h"),
                                            (3 * HOUR + 50 * MIN, "in 3h50m")])
def test_a_time_within_a_day_is_what_is_left_of_it(board, left, said):
    assert board.sidebar.when_words(NOW + left, NOW + left, NOW) == said


def test_a_timers_time_is_utc_and_all_that_is_shown_is_this_computers(board, monkeypatch):
    monkeypatch.setenv("TZ", "America/New_York")   # it is 10:43 there
    time.tzset()
    board.user("## Timers\n\n- 2026-12-26T01:30Z call the bank\n- 2026-12-25 a day off\n")
    assert [of(row, "age", "title") for row in board()["coming"]] == [
        ("Fri", "a day off"), ("Fri 20:30", "call the bank")]
    assert board(NOW + 13 * HOUR)["coming"][0]["age"] == "Fri"   # 23:43, not yet
    assert board(NOW + 14 * HOUR)["coming"][0]["age"] == "now"


def test_the_pulse_says_when_the_watcher_looked_and_who_works(board):
    board.prs(looked=4 * MIN)
    for n in (1, 2, 3):
        (board.world.tmp / f"code/hello/.claude/worktrees/ex-{n}").mkdir(parents=True)
    (board.world.tmp / "code/notes").mkdir()
    (board.world.tmp / "code/hello/.claude/worktrees/stray-file").write_text("")
    board.settings(more='clones = ["~/code/*"]')
    board.people([lease("ticket:EX-1", "factory: 3 build · a"), lease("ticket:EX-2", "factory: 3 build · b", "gone"),
                  lease("ticket:EX-3", "factory: 1 groom · c"), lease("ticket:EX-4", "factory: 5 finish · d"),
                  lease("pr:hello#5", "factory: 3 build · e"), lease("task:deck", "factory: 3 build · f")])
    board.user("## Agent targets\n\nTarget build agents: 2\nTarget groom agents: 1\n")
    assert board()["pulse"] == [{"text": "watcher ✓ 4m ago"}, {"text": "workers 1 build/2"}, {"text": "1 groom/1"},
                                {"text": "worktrees 3"}]
    board.prs(looked=52 * MIN)
    board.user("")
    assert board()["pulse"][:3] == [{"text": "watcher 52m ago", "warn": True}, {"text": "workers 1 build/0"},
                                    {"text": "1 groom/0"}]


def test_the_pulse_counts_what_merged_and_does_not_run_yet(board):
    def said():
        return [one["text"] for one in board()["pulse"] if "live" in one["text"]]
    assert said() == []
    board.store.save(board.store.LIVE(), {"prs": {str(n): {"state": state} for n, state in enumerate(
        ("waiting", "live", "failed", "unknown", "none"))}})
    assert said() == ["2 merged, not live"]


ELIGIBLE = {"EX_1": picked(), "EX_3": item(), "EX_11": picked(), "EX_12": picked(blocked_by=["EX-13"]),
            "EX_13": item(), "EX_14": picked(), "EX_15": item(), "EX_16": picked(), "EX_17": picked(), "EX_18": item()}
TARGETS = """## Agent targets

Target build agents: 3
Target groom agents: 2

## Focus order

- EX-1 claimed
- EX-11 one
- EX-12 blocked
- EX-13 bare
- EX-14 held [hold]
- EX-15 bare two
- EX-3 claimed groom
- EX-16 mine [you]
"""


@pytest.fixture
def places(board):
    board.items(suggested=["EX-17", "EX-18"], **ELIGIBLE)
    board.people([lease("ticket:EX-1", "factory: 3 build · a"), lease("ticket:EX-3", "factory: 1 groom · c")])
    board.user(TARGETS)
    return board


def test_each_free_place_takes_the_next_row_of_the_order(places):
    # Never one that is blocked, held, theirs to do, only suggested, or claimed.
    assert {kind: keys(rows) for kind, rows in places()["start"].items()} == {"build": ["EX-11"], "groom": ["EX-13"]}
    assert places()["start"]["build"] == [{"key": "EX-11", "title": "one"}]


@pytest.mark.parametrize("more", [{"state": "started"}, {"trusted": False}, {"mine": False}, {"rests": True}])
def test_no_worker_starts_by_itself_on_what_is_not_open_trusted_and_theirs(places, more):
    places.items(**{**ELIGIBLE, "EX_11": picked(**more)})
    assert places()["start"]["build"] == []


@pytest.mark.parametrize("line, starts", [
    ('[steps]\nhome = { off = "none" }', []), ('[repo."octocat/hello"]\nreview = "huge"', []),
    ('[repo."octocat/notes"]\nreview = "huge"', ["EX-11"])])
def test_nothing_starts_by_itself_where_a_line_of_the_settings_cannot_be_read(places, line, starts):
    places.items(**{**ELIGIBLE, "EX_11": picked(repo="octocat/hello")})
    places.settings(more=f'[groups]\nhome = ["octocat/*"]\n{line}')
    out = places()
    assert keys(out["start"]["build"]) == starts
    assert out["focus"][0]["key"] == "settings" and "nothing starts by itself" in out["focus"][0]["what"]


def test_no_worker_starts_by_itself_on_an_item_of_a_part_whose_newest_read_failed(places):
    def read(**failed):
        places.store.save(places.store.READS(), {"parts": {"my-list": {"read": NOW, **failed}, "other-list": {
            "read": NOW, "error": "signed out"}}})
        return keys(places()["start"]["build"])

    assert [read(), read(error="signed out")] == [["EX-11"], []]


def test_nothing_starts_by_itself_after_a_look_that_missed_a_pull_request(places):
    """Its item looks free then. The watcher keeps it among those that the session was told of."""
    places.prs(hello_7=pr(7))
    places.store.save(places.store.REPORTED(), {"prs": {"hello#7": pr(7), "hello#8": pr(8, "EX-11")}})
    assert places()["start"] == {"build": [], "groom": []}
    places.store.save(places.store.REPORTED(), {"prs": {"hello#7": pr(7)}})
    assert keys(places()["start"]["build"]) == ["EX-11"]


def test_no_worker_starts_by_itself_on_an_item_of_a_group_that_is_off(places):
    places.items(**{**ELIGIBLE, "EX_11": picked(repo="octocat/hello")})
    places.settings(more='[groups]\nhome = ["mona/*"]\nwork = ["octocat/*"]')
    assert keys(places()["start"]["build"]) == ["EX-11"]
    places.world.settings(account='version = 1\n[on]\ngroups = ["home"]\n')
    assert places()["start"]["build"] == []


def test_an_item_that_nobody_is_assigned_to_may_start(places):
    places.items(**{**ELIGIBLE, "EX_11": picked(mine=None)})
    assert keys(places()["start"]["build"]) == ["EX-11"]


def test_an_item_with_a_claim_at_the_users_stage_does_not_start(places):
    places.people([lease("ticket:EX-11", "factory: 2 pick"), lease("ticket:EX-13", "factory: 1 groom", left=-DAY)])
    out = places()
    assert get(out["next"], "EX-11")["what"] == "waiting on your pick"
    assert {kind: keys(rows) for kind, rows in out["start"].items()} == {"build": ["EX-1"], "groom": ["EX-13", "EX-15"]}


def test_an_item_whose_ask_waits_on_its_line_does_not_start(places):
    places.people()
    asks = "\n## Waiting on you\n\n- EX-1: a\n- EX-11: b\n- EX-12: c\n"
    places.user(f"{TARGETS}{asks}")
    assert keys(places()["start"]["groom"]) == ["EX-13", "EX-15"]
    places.user(f"{TARGETS}{asks}- EX-13: how much of it?\n")
    out = places()
    assert get(out["next"], "EX-13")["what"] == "your turn: how much of it?"
    assert keys(out["start"]["groom"]) == ["EX-15", "EX-3"]


@pytest.mark.parametrize("line, said", [
    ("## Waiting on you\n\n- EX-1 EX-11: one change or two?", "your turn: one change or two?"),
    ("## Waiting on others\n\n- EX-1 EX-11: mona picks the limit", "waiting on mona picks the limit")])
def test_no_item_that_a_waiting_line_is_about_starts(places, line, said):
    places.people()
    places.user(f"{TARGETS}\n{line}\n")
    out = places()
    assert get(out["next"], "EX-11")["what"] == said and out["start"]["build"] == []


def test_an_item_after_a_name_that_no_tracker_knows_waits_too(places):
    places.people()
    places.user(f"{TARGETS}\n## Waiting on you\n\n- EX-77 + EX-1 EX-78 EX-11: which limit?\n")
    out = places()
    assert of(out["focus"][0], "key", "what") == ("EX-1 EX-11", "EX-77 EX-78: which limit?")
    assert out["start"]["build"] == []


def test_no_item_of_an_ask_past_the_third_starts(places):
    places.people()
    places.user("Target build agents: 3\n\n## Focus order\n\n- EX-3 a\n- EX-13 b\n- EX-15 c\n- EX-1 d\n- EX-11 e\n\n"
                "## Waiting on you\n\n- EX-3: a\n- EX-13: b\n- EX-15: c\n- EX-1 EX-11: which limit?\n")
    out = places()
    assert keys(out["asks"][3:]) == ["EX-1 EX-11"] and out["start"]["build"] == []
    assert get(out["next"], "EX-11")["what"] == "your turn: which limit?"


def test_the_items_of_one_line_of_the_order_start_together_or_not_at_all(places):
    places.people([lease("ticket:EX-16", "factory: 2 pick")])
    places.user("Target build agents: 3\n\n## Focus order\n\n- EX-11 EX-16 pair\n")
    out = places()
    assert get(out["next"], "EX-11")["what"] == "waiting on your pick" and out["start"]["build"] == []


def test_an_item_whose_pr_is_paused_gets_no_second_worker(places):
    places.prs(hello_7=pr(7, "EX-11", RED, HOUR))
    places.pauses(**{"hello#7": (DAY, "")})
    out = places()
    assert get(out["next"], "EX-11")["what"] == "hello#7 is paused" and out["start"]["build"] == []


def test_an_item_that_has_a_pr_does_not_start(places):
    places.people()
    drafts = {f"hello_{n}": pr(n, f"EX-{n}", DRAFT) for n in (1, 11, 12)}
    places.prs(**drafts, hello_13=pr(13, "EX-13", DRAFT))
    places.items(**{**ELIGIBLE, "EX_12": picked()})
    out = places()
    assert of(get(out["next"], "hello#13"), "what", "tags") == ("your turn: read it and approve", ["not groomed"])
    assert keys(out["start"]["groom"]) == ["EX-15", "EX-3"]


def test_in_quiet_mode_no_worker_starts(places):
    places.store.LAST_PROMPT().touch()
    os.utime(places.store.LAST_PROMPT(), (NOW - 4 * HOUR, NOW - 4 * HOUR))
    out = places()
    assert out["start"] == {"build": [], "groom": []} and out["pulse"][-1] == {"text": "quiet since 14:44"}


FINISHED = {"who": "you", "action": "a finished draft", "step": "draft"}
CAN_MERGE = {"who": "you", "action": "could merge now", "step": "merge"}


@pytest.mark.parametrize("kind, percent, why", [("seven_day", 90, "90% of the week is used"),
                                                ("five_hour", 85, "85% of the five hours is used")])
def test_near_a_limit_of_the_plan_nothing_starts_that_the_user_did_not_ask_for(places, kind, percent, why):
    places.set("notes", "EX-17")
    def used(share, resets):
        places.store.save(places.store.USAGE(), {kind: {"percent": share, "resets": resets}})
        return places()
    out = used(percent, NOW + HOUR)
    assert starts(out) == {"build": ["EX-17"], "groom": []}
    assert out["pulse"][-1] == {"text": f"no starts by themselves: {why}"}
    assert starts(used(percent - 1, NOW + HOUR))["groom"] == ["EX-13"]
    assert starts(used(percent, NOW - 1))["groom"] == ["EX-13"], "that window is over"


def test_nor_while_twelve_finished_pull_requests_wait_for_a_yes(places):
    waiting = {f"hello_{n}": pr(n, say=CAN_MERGE if n % 2 else FINISHED) for n in range(1, 13)}
    places.prs(**waiting)
    assert starts(places()) == {"build": [], "groom": []}
    assert places()["pulse"][-1] == {"text": "no starts by themselves: 12 finished PRs wait for your yes"}
    places.pauses(**{"hello#1": (DAY, "")})
    assert starts(places())["build"] == ["EX-11"], "a paused one waits for nothing"
    places.prs(**{**waiting, "hello_1": pr(1, say={**CAN_MERGE, "who": "agent"})})
    places.pauses()
    assert starts(places())["build"] == ["EX-11"], "one that may land without asking waits for no yes"


def test_without_a_target_nothing_would_start_so_no_line_says_that_it_waits(board):
    board.prs(**{f"hello_{n}": pr(n, say=FINISHED) for n in range(1, 13)})
    assert not [line for line in board()["pulse"] if "no starts" in line["text"]]


def test_while_everything_is_paused_nothing_starts_and_no_step_is_owed(places):
    places.set("notes", "EX-17")
    places.prs(hello_7=pr(7, since=HOUR))
    before = places()
    assert starts(before)["build"] and keys(before["stalled"]) == ["hello#7"]
    places.store.save(places.store.PAUSE_ALL(), {"set": NOW})
    out = places()
    assert out["paused"] == "Everything is paused since 12-24 15:43, until `software-factory pause all --end`"
    assert starts(out) == {"build": [], "groom": []} and out["stalled"] == []
    assert of(get(out["agents"], "hello#7"), "what", "prompt", "meta") == (
        "paused · red: lint", None, None)


# ---- a set: several items that the user started with one yes

def starts(out):
    return {kind: keys(rows) for kind, rows in out["start"].items()}


def go_away(board):
    """The user's last prompt was four hours ago."""
    board.store.LAST_PROMPT().touch()
    os.utime(board.store.LAST_PROMPT(), (NOW - 4 * HOUR, NOW - 4 * HOUR))


def test_the_items_of_a_set_start_without_a_target_and_without_a_place_in_the_order(board):
    board.items(EX_1=picked(title="Read faster"), EX_2=item(), EX_3=picked())
    board.set("notes", "EX-1", "EX-2")
    assert board()["start"] == {"build": [{"key": "EX-1", "title": "Read faster", "set": "notes"}],
                                "groom": [{"key": "EX-2", "title": "t", "set": "notes"}]}


def test_they_start_in_quiet_mode_too_and_nothing_else_does(places):
    places.set("notes", "EX-16", "EX-17")   # EX-16 is `[you]` in the order
    go_away(places)
    assert starts(places()) == {"build": ["EX-17"], "groom": []}


def test_an_item_that_waits_for_another_starts_once_that_one_has_landed(board):
    board.set("notes", "EX-1", "EX-2")
    board.items(EX_1=picked(), EX_2=picked(blocked_by=["EX-1"]))
    assert starts(board())["build"] == ["EX-1"]
    board.items(EX_1=picked(state="landed", done=True, landed=True), EX_2=picked(blocked_by=["EX-1"]))
    assert starts(board())["build"] == ["EX-2"]


@pytest.mark.parametrize("more", [
    {"trusted": False}, {"needs_input": True}, {"mine": False}, {"state": "started"}, {"blocked_by": ["EX-99"]},
    {"picked": False}, {"done": True}], ids=str)
def test_an_item_of_a_set_that_may_not_start_does_not(board, more):
    board.items(EX_1=item(**{"groomed": True, "picked": True, **more}))
    board.set("notes", "EX-1")
    assert starts(board())["build"] == []


def test_an_item_on_hold_paused_or_with_an_open_pr_does_not_start_either(board):
    board.items(EX_1=picked(), EX_2=picked(), EX_3=picked(), EX_4=picked())
    board.set("notes", "EX-1", "EX-2", "EX-3", "EX-4")
    board.user("## Focus order\n\n- EX-1 held [hold]\n")
    board.prs(hello_3=pr(3, "EX-3"), hello_4=pr(4, "EX-4"))
    board.pauses(**{"EX-2": (DAY, ""), "hello#4": (DAY, "")})
    assert starts(board())["build"] == []


def test_a_mistake_in_the_settings_stops_a_set_too(board):
    board.items(EX_1=picked(repo="octocat/hello"))
    board.set("notes", "EX-1")
    board.settings(more='[repo."octocat/hello"]\nreview = "huge"')
    assert starts(board())["build"] == []


def test_one_that_landed_but_is_open_in_its_tracker_stays_in_sight_until_it_is_closed(board):
    board.items(EX_1=picked(state="landed", done=True, landed=True), EX_2=picked())
    board.set("notes", "EX-1", "EX-2")
    assert [of(row, "key", "what") for row in board()["next"]] == [("EX-1", "merged: close it")]


def test_one_that_waits_for_the_users_own_test_says_so(board):
    board.items(EX_1=picked(state="landed", done=True, landed=True, needs_input=True))
    board.user("## Focus order\n\n- EX-1 one\n")
    assert get(board()["next"], "EX-1")["what"] == "merged: it waits for your test"


def test_a_set_that_has_ended_starts_nothing(board):
    board.items(EX_1=picked())
    board.set("notes", "EX-1")
    board.set("notes", over="ended by you")
    out = board()
    assert starts(out)["build"] == [] and out["sets"] == []


def test_five_of_a_set_run_at_once_or_as_many_as_the_users_target_says(board):
    board.items(**{f"EX_{n}": picked() for n in range(1, 9)})
    board.set("notes", *(f"EX-{n}" for n in range(1, 9)))
    board.people([lease("ticket:EX-1", "factory: 3 build · a"), lease("ticket:EX-9", "factory: 1 groom · b")])
    assert starts(board())["build"] == ["EX-2", "EX-3", "EX-4"]
    board.user("## Agent targets\n\nTarget build agents: 2\n")
    assert starts(board())["build"] == ["EX-2"]


def test_those_that_were_stopped_keep_their_places_until_somebody_takes_them_up(board):
    """After `pause all --end`, or a crash that ended the workers, no five more start beside them."""
    board.items(**{f"EX_{n}": picked() for n in range(1, 9)})
    board.set("notes", *(f"EX-{n}" for n in range(1, 9)))
    board.people([lease(f"ticket:EX-{n}", "factory: 3 build · a", "gone") for n in range(1, 5)])
    board.prs(hello_4=pr(4, "EX-4", {"who": "agent", "action": "red: test"}))
    assert keys(board()["stalled"]) == ["EX-1", "EX-2", "EX-3"], "hello#4 has waited for minutes only"
    assert starts(board())["build"] == ["EX-5"]


def test_the_claim_of_one_that_is_finished_takes_no_place(board):
    board.items(EX_1=picked(), EX_2=picked())
    board.user("## Agent targets\n\nTarget build agents: 1\n")
    board.set("notes", "EX-1", "EX-2")
    board.people([lease("ticket:EX-1", "factory: 3 build · a", "gone")])
    board.prs(hello_1=pr(1, "EX-1", say=FINISHED))
    assert starts(board())["build"] == ["EX-2"]


def test_builds_and_studies_of_a_set_share_the_five(board):
    board.items(**{f"EX_{n}": picked() for n in range(1, 5)}, **{f"EX_{n}": item() for n in range(5, 9)})
    board.set("notes", *(f"EX-{n}" for n in range(1, 9)))
    assert starts(board()) == {"build": ["EX-1", "EX-2", "EX-3", "EX-4"], "groom": ["EX-5"]}


def test_nothing_starts_while_nobody_knows_which_pull_requests_are_open(places):
    places.set("notes", "EX-17")
    assert starts(places()) == {"build": ["EX-17", "EX-11"], "groom": ["EX-13"]}
    places.prs(looked=21 * MIN)
    assert starts(places()) == {"build": [], "groom": []}
    places.store.WATCH().unlink()
    assert starts(places()) == {"build": [], "groom": []}


def test_nothing_starts_after_a_look_that_missed_a_pull_request(places):
    """Its item looks free then. The watcher keeps it among those that the session was told of."""
    places.set("notes", "EX-17")
    places.store.save(places.store.REPORTED(), {"prs": {"hello#99": pr(99, "EX-17")}})
    assert starts(places()) == {"build": [], "groom": []}


def test_a_set_makes_no_place_for_what_is_not_in_it(board):
    board.items(EX_1=picked(), EX_2=picked())
    board.user("## Focus order\n\n- EX-1 first\n- EX-2 second\n")
    board.set("notes", "EX-2")
    assert starts(board())["build"] == ["EX-2"]


def test_a_set_comes_before_what_the_user_did_not_ask_for(places):
    places.items(**{**ELIGIBLE, "EX_21": picked(), "EX_22": picked()})
    places.set("notes", "EX-21")
    assert starts(places())["build"] == ["EX-21", "EX-11"]


def test_one_the_user_put_last_starts_with_its_set(board):
    board.items(EX_1=picked())
    board.user("## Focus order\n\n- low: EX-1 tidy up\n")
    board.set("notes", "EX-1")
    assert starts(board())["build"] == ["EX-1"]


def test_what_stalls_of_a_set_says_which_set_it_is_of(board):
    board.items(EX_1=picked(), EX_2=picked())
    board.set("notes", "EX-1")
    board.prs(hello_1=pr(1, "EX-1", {"who": "agent", "action": "red: test"}, since=HOUR),
              hello_2=pr(2, "EX-2", {"who": "agent", "action": "red: test"}, since=HOUR))
    assert [(row["key"], row.get("set")) for row in board()["stalled"]] == [("hello#1", "notes"), ("hello#2", None)]


def test_a_set_is_one_row_that_says_how_far_it_is(board):
    board.items(done=["EX-1"], EX_2=picked(), EX_3=picked(), EX_4=picked(blocked_by=["EX-3"]), EX_5=picked(),
                EX_6=item(needs_input=True), EX_7=picked(trusted=False), EX_8=picked())
    board.set("notes", *(f"EX-{n}" for n in range(1, 9)))
    board.people([lease("ticket:EX-2", "factory: 3 build · a")])
    board.prs(hello_3=pr(3, "EX-3", {"who": "others", "action": "still running: test"}), hello_5=pr(5, "EX-5", MERGE))
    board.pauses(**{"EX-8": (DAY, "")})
    out = board()
    assert of(out["sets"][0], "key", "what", "age") == (
        "notes", "1 of 8 done · 2 at work · 1 waits · 1 paused · on you: EX-5, EX-6, EX-7", "1h")
    assert {one["key"]: one["how"] for one in out["sets"][0]["items"]} == {
        "EX-1": "done", "EX-2": "at work", "EX-3": "at work", "EX-4": "waits", "EX-5": "you", "EX-6": "you",
        "EX-7": "you", "EX-8": "paused"}
    # What the user has to do stands where it always does, and the rest of the set only in its own row.
    assert keys(out["ready"]) == ["hello#5"] and keys(out["focus"]) == ["EX-6"] and out["next"] == []


def test_one_whose_worker_a_usage_limit_stopped_does_not_stand_as_at_work(board):
    board.items(EX_1=picked(), EX_2=picked())
    board.set("notes", "EX-1", "EX-2")
    board.people([lease("ticket:EX-1", "factory: 3 build · a"), lease("ticket:EX-2", "factory: 3 build · b")])
    board.store.save(board.store.STOPPED(), {"EX-1": NOW + 3 * HOUR, "EX-2": NOW - MIN})
    out = board()
    assert get(out["agents"], "EX-1")["what"] == "stopped by a usage limit, over in 3h"
    assert out["sets"][0]["what"] == "0 of 2 done · 1 at work · 1 stopped"
    assert of(out["sets"][0]["items"][0], "how", "what") == ("stopped", "by a usage limit, over in 3h")


def test_the_row_of_a_set_says_why_an_item_does_not_start(board):
    def says(read=0, more="", on="", **my_list):
        board.items(read, EX_1=picked(repo="octocat/hello"))
        board.world.settings(user=f'version = 1\n{more}[on]\nparts = ["my-list"]\n{on}')
        board.store.save(board.store.READS(), {"parts": {"my-list": {"read": NOW, **my_list}}})
        return of(board()["sets"][0]["items"][0], "how", "what")

    board.set("notes", "EX-1")
    assert says() == ("waits", "ready to start")
    assert says(error="signed out") == says(read=3 * HOUR) == ("waits", "its tracker could not be read")
    assert says(more='[repo."octocat/hello"]\nreview = "huge"\n') == ("you", "mend your settings first")
    assert says(more='[groups]\nhome = ["mona/*"]\n', on='groups = ["home"]\n') == (
        "you", "its repo is in no group that is on")


def test_sub_items_hold_back_the_start_of_an_item_but_not_its_pull_request(board):
    sub = {"key": "EX-2", "state": "open", "sub": True}
    board.items(EX_1=picked(blocked_by=["EX-2"], needs=[sub]), EX_2=picked())
    board.set("notes", "EX-1", "EX-2")
    assert board()["sets"][0]["items"][0]["by"] == ["EX-2"] and starts(board())["build"] == ["EX-2"]
    board.prs(hello_1=pr(1, "EX-1", MERGE))
    assert board()["sets"][0]["items"][0]["by"] == []


def test_an_item_whose_pull_request_is_paused_stands_as_paused(board):
    board.items(EX_1=picked())
    board.set("notes", "EX-1")
    board.prs(hello_1=pr(1, "EX-1"))
    board.pauses(**{"hello#1": (DAY, "")})
    assert board()["sets"][0]["what"] == "0 of 1 done · 1 paused"


def test_an_ask_of_a_set_never_moves_to_a_line_that_is_not_drawn(board):
    board.items(**{f"EX_{n}": item(needs_input=True) for n in range(1, 6)})
    board.set("notes", *(f"EX-{n}" for n in range(1, 6)))
    out = board()
    assert keys(out["focus"]) == ["EX-1", "EX-2", "EX-3", "EX-4", "EX-5"]


def test_an_item_of_a_set_that_is_in_the_order_keeps_its_line_there(places):
    places.set("notes", "EX-11", "EX-17")
    assert "EX-11" in keys(places()["next"]) and "EX-17" not in keys(places()["next"])


def test_what_the_user_does_themselves_has_a_part_of_its_own(board):
    board.items(EX_29=item(), EX_97=picked(state="started", status="In Progress"), EX_98=picked(), EX_10=picked(),
                EX_11=picked(), EX_12=item(groomed=True, needs_input=True), EX_32=item())
    board.user("""## Timers

- 2026-12-24T19:14Z EX-97 the old key can go (4h after the change)
- 2026-12-25T21:43Z EX-97 delete the old key
- 2026-12-26 EX-29 test day

## Waiting on you

- EX-11: answer the vendor | https://list.example/EX-11 (since 2026-12-15)

## Focus order

- EX-29 test day [due 2026-12-26]
- EX-97 key rotation: switch, turn the old key off [you]
- EX-98 key rotation: delete the old key [after EX-97]
- EX-10 a new vendor token [you] [after EX-29]
- EX-11 vendor follow-up [you]
- EX-12 look through the old keys [you] [due 2026-12-28]
- EX-32 ramp queries
""")
    out = board()
    # An ask on one stays an ask; a mark `needs input` on one is none. Neither is ever `ready` or `not groomed`.
    assert [of(row, "key", "what", "tags", "blocked") for row in out["yours"]] == [
        ("EX-97", "next: the old key can go (4h after the change) · in 3h30m", None, None),
        ("EX-10", "", ["blocked"], "blocked by EX-29 (todo)"), ("EX-12", "", None, None)]
    assert [of(row, "key", "tags") for row in out["focus"]] == [("EX-11", None)]
    assert keys(out["next"]) == ["EX-29", "EX-98", "EX-32"]
    board.people([lease("ticket:EX-12", "factory: 2 pick")])
    assert get(board()["yours"], "EX-12")["what"] == "waiting on your pick"


# ---- other repos and sessions

@pytest.fixture
def wide(board):
    board.items(EX_62=item(), EX_97=item(), EX_1=item())
    board.rows({"hello#89": pr(89, "", REVIEW, HOUR), "hello#30": pr(30, "", REVIEW, HOUR),
                "notes#5": pr(5, "", REVIEW, HOUR, "octocat/notes"), "notes#6": pr(6, "", DRAFT, HOUR, "octocat/notes"),
                "notes#10": pr(10, "", APPLY, HOUR, "octocat/notes"), "app#45": pr(45, "", MERGE, HOUR, "example/app"),
                ".setup#19": pr(19, "", RED, HOUR, "mona/.setup"), "notes#20": pr(20, "", RED, HOUR, "octocat/notes"),
                "notes#33": pr(33, "", DRAFT, HOUR, "octocat/notes", branch="feat/notes-33")})
    board.user("## Focus order\n\n- EX-62 the stop mark\n- EX-97 key rotation [you]\n\n## Waiting on others\n\n- EX-97 "
               "notes#5: mona: look at the old key | https://github.com/octocat/notes/pull/5 (since 2026-12-15)\n")

    def session(id, seen, branch, doing, ended=None):
        return id, f"hello-{id}", None, NOW - seen, ended, branch, doing
    board.people([lease("pr:notes#20", "factory: 5 finish · mend notes#20"),
                  lease("ticket:EX-1", "factory: 1 groom", "cl")], [
        ("me", "hello-me", os.getpid(), NOW, None, "main", "factory: EX-62 watch"),   # the one that draws the sidebar
        session("ce", 600, "feat/x", "reviewing https://github.com/octocat/hello/pull/89"),
        session("rl", 300, "main", "EX-62: the mark after a reload"), session("wt", 60, "main", "tidying worktrees"),
        session("ib", 60, "feat/y", "notes#33 onto main"), session("ot", 60, "main", "pairing on app#999"),
        session("br", 60, "feat/30", "polishing the copy"), session("cl", 60, "main", "EX-1 groom"),
        session("hl", 60, "main", "helping with EX-1"),
        session("tl", 60, "main", "reading https://github.com/example/tool/pull/3"),
        session("qt", 2 * HOUR, "main", "EX-97 soak check"), session("en", 60, "main", "EX-97 ended", NOW - 30)])
    return board


def test_prs_of_every_repo_are_rows_under_their_repos_name(wide):
    out = wide()
    assert sorted(everywhere(out)) == sorted(set(everywhere(out)))
    assert get(out["waiting"], "notes#5")["what"] == "waits for a review · mona: look at the old key"
    assert get(out["focus"], "notes#6")["what"] == "read it and approve"
    assert [of(row, "key", "what") for row in out["ready"]] == [
        ("app#45", "could merge now"), ("notes#10", "approved and green: comment `deploy apply`")]
    assert "https://github.com/mona/.setup/pull/19" in get(out["stalled"], ".setup#19")["prompt"]
    assert get(out["agents"], "notes#20")["who"] == "hello-1"
    wide.pauses(**{"notes#6": (DAY, "")})
    assert where(wide(), "notes#6") == [] and keys(fold(wide(), "paused")["rows"]) == ["notes#6"]


def test_what_a_session_says_puts_it_on_the_item_or_pr_it_names(wide):
    out = wide()
    assert {row["key"]: row["what"] for row in out["agents"] if row["key"]} == {
        "hello#89": "hello-ce · reviewing https://github.com/octocat/hello/pull/89",
        "EX-62": "hello-rl · EX-62: the mark after a reload", "notes#33": "hello-ib · notes#33 onto main",
        "app#999": "hello-ot · pairing on app#999",     # a PR that is not theirs
        "tool#3": "hello-tl · reading https://github.com/example/tool/pull/3",
        "hello#30": "hello-br · polishing the copy",    # names nothing, on that PR's branch
        "notes#20": "finishing", "EX-1": "grooming"}    # one with a claim shows by its claim
    assert [of(row, "title", "what") for row in out["agents"] if not row["key"]] == [("hello-wt", "tidying worktrees")]
    assert where(out, "hello#89") == where(out, "EX-62") == where(out, "notes#33") == ["agents"]
    assert get(out["agents"], "app#999")["url"] == "https://github.com/example/app/pull/999"
    assert get(out["agents"], "tool#3")["url"] == "https://github.com/example/tool/pull/3"
    assert out["links"]["https://github.com/example/tool/pull/3"] == "https://github.com/example/tool/pull/3"
    # Quiet for over an hour, ended, or the one that draws the sidebar.
    assert not any(name in json.dumps(out) for name in ("hello-qt", "hello-en", "EX-62 watch"))


@pytest.mark.parametrize("say, part", [(MERGE, "ready"), (DRAFT, "focus"), (REVIEW, "agents")])
def test_what_waits_for_the_user_stays_theirs_while_a_session_has_the_branch_open(board, say, part):
    """The terminal may be idle for days."""
    board.prs(hello_7=pr(7, "", say))
    board.people(sessions=[("idle", "hello-3", os.getpid(), NOW - 7 * DAY, None, "feat/7", "")])
    assert where(board(), "hello#7") == [part]


@pytest.mark.parametrize("doing", ["", "tidying"])
def test_a_session_in_another_repo_is_not_on_a_branch_of_that_name(board, clone, doing):
    board.prs(hello_7=pr(7, "", REVIEW, branch="dev"))
    board.people(sessions=[("else", "notes-1", os.getpid(), NOW, None, "dev", doing, clone("octocat/notes"))])
    assert where(board(), "hello#7") == ["waiting"]


# ---- names and their links

def test_links_lead_to_each_item_and_pr_that_a_row_names(board):
    url = "https://list.example/{}".format
    board.items(EX_1=item(url=url("EX-1")), EX_2=item(url=url("EX-2")), EX_3=item(url=url("EX-3")),
                EX_4=item(url=url("EX-4"), title="after EX-3 is out"), EX_5=item(url=url("EX-5")),
                EX_6=item(url=url("EX-6")), EX_8=item(url=url("EX-8")), EX_9=item(), suggested=["EX-4"])
    board.prs(hello_7=pr(7, "", DRAFT), hello_9=pr(9, "EX-8"))
    board.user("""## Focus order

- EX-1 rotate, then notes#3 [after EX-2]
- low: hello#8 leftovers of octocat/notes#4
- low: EX-8 leftovers of notes#6

## Timers

- 2026-12-28 EX-5 look at app#12

## Waiting on you

- Compare EX-6 with EX-9 (since 2026-12-15)

## What you have decided

- https://github.com/octocat/notes/pull/77 stays
""")
    # Only the label of the fold has the words of EX-8's line: its row has those of the claim.
    board.people([lease("ticket:EX-8", "factory: 3 build · the last of it")])
    out = board()
    assert out["links"] == {
        **{f"hello#{n}": f"https://github.com/octocat/hello/pull/{n}" for n in (7, 8, 9)},
        "notes#3": "https://github.com/octocat/notes/pull/3", "notes#6": "https://github.com/octocat/notes/pull/6",
        "octocat/notes#4": "https://github.com/octocat/notes/pull/4",
        **{f"EX-{n}": url(f"EX-{n}") for n in range(1, 7)}}   # nobody knows where EX-9 is
    # A repo that only the settings name gives app#12 its address.
    board.settings(more='[groups]\nmine = ["example/app", "example/lib-*"]')
    assert board()["links"]["app#12"] == "https://github.com/example/app/pull/12"


def test_a_line_of_the_settings_that_cannot_be_read_costs_no_link(board):
    board.items(EX_1=item())
    board.user("## Focus order\n\n- EX-1 after app#12\n")
    board.settings(more='[groups]\nmine = ["example/app"]\n[repo."octocat/hello"]\nreview = "huge"')
    out = board()
    assert keys(out["focus"]) == ["settings"]
    assert out["links"] == {"app#12": "https://github.com/example/app/pull/12"}


def test_two_repos_of_one_name_keep_their_owners_apart(board):
    board.items(EX_1=item())
    board.rows({"octocat/hello#7": pr(7, "", DRAFT), "example/hello#7": pr(7, "", MERGE, repo="example/hello")})
    board.user("## Focus order\n\n- EX-1 after octocat/hello#7, octocat/hello#9 and hello#7\n")
    out = board()
    assert keys(out["focus"]) == ["octocat/hello#7"] and keys(out["ready"]) == ["example/hello#7"]
    assert out["links"] == {"octocat/hello#7": "https://github.com/octocat/hello/pull/7",
                            "octocat/hello#9": "https://github.com/octocat/hello/pull/9",
                            "example/hello#7": "https://github.com/example/hello/pull/7"}   # hello#7 could be either


def test_an_issue_is_an_item_though_it_is_written_like_a_pr(board):
    issue = "octocat/hello#12"
    board.items(**{issue: picked(url="https://github.com/octocat/hello/issues/12")})
    board.prs(hello_7=pr(7, issue, REVIEW))
    board.user("## Focus order\n\n- hello#12 empty lines\n\n## Waiting on you\n\n"
               "- hello#12: pick an approach (since 2026-12-14)\n")
    assert everywhere(board()) == ["hello#7"]
    board.prs()
    out = board()
    assert keys(out["focus"]) == [issue]   # no PR that has been closed: an item, whose ask stays
    assert out["links"][issue] == "https://github.com/octocat/hello/issues/12"
    board.user("## Agent targets\n\nTarget build agents: 1\n\n## Focus order\n\n- hello#12 empty lines\n")
    assert keys(board()["start"]["build"]) == [issue]


def test_a_number_alone_names_no_pr(board):
    board.prs(hello_7=pr(7, "", DRAFT))
    board.items(EX_1=item())
    board.user("## Focus order\n\n- EX-1 follow-up of #7\n\n## Waiting on you\n\n- Look at #9 again.\n")
    out = board()
    assert keys(out["focus"]) == ["hello#7", ""] and out["focus"][1]["what"] == "Look at #9 again."
    assert "#7" not in out["links"]


# ---- teammates' pull requests

def asked(n, status, hours, repo="octocat/hello", **more):
    return f"https://github.com/{repo}/pull/{n}", {"title": f"area: PR {n}", "author": "mona", "size": "+13/-6",
                                                   "draft": False, "status": status, "part": "my-chat",
                                                   "at": NOW - hours * HOUR, **more}


def test_reviews_that_a_part_gave_are_gone_while_it_is_off(board):
    board.settings(parts=["my-chat"])
    board.store.save(board.store.REVIEWS(), {"checked": NOW, "prs": dict([
        asked(1, "open", 2), asked(2, "open", 1, part="their-chat")])})
    assert keys(board()["reviews"]) == ["hello#1"]


def test_reviews_show_the_oldest_first_then_the_unread_then_the_done(board):
    board.settings(parts=["my-chat"])
    board.store.save(board.store.REVIEWS(), {"checked": NOW, "prs": dict([
        asked(3, "reviewed", 2.5), asked(1, "open", 2, draft=True), asked(7, "open", 72, "octocat/notes"),
        asked(2, "unchecked", 0.02, title="", author="", size=""),
        asked(5, "reviewed", 1.4, again="a7", pending={"comments": 2}), asked(4, "open", 1, pending={"comments": 0}),
        asked(6, "reviewed", 1, pending={"comments": 1})])})
    out = board()
    assert [of(row, "key", "title", "what", "age", "lines", "done", "warn", "drafted", "approvable") for row in
            out["reviews"]] == [
        ("notes#7", "+13/-6 PR 7", "mona", "3d", 19, None, None, None, None),
        ("hello#1", "+13/-6 PR 1", "mona · draft", "2h", 19, None, None, None, None),
        ("hello#5", "+13/-6 PR 5", "mona · pushed since your review", "1h", 19, None, None, True, None),
        ("hello#4", "+13/-6 PR 4", "mona", "1h", 19, None, None, None, True),
        ("hello#2", "", "unchecked: GitHub did not show it", "1m", 0, None, True, None, None),
        ("hello#3", "+13/-6 PR 3", "mona · ✓ reviewed", "2h", 19, True, None, None, None),
        ("hello#6", "+13/-6 PR 6", "mona · ✓ reviewed", "1h", 19, True, None, None, None)]
    assert out["links"]["notes#7"] == out["reviews"][0]["url"] == "https://github.com/octocat/notes/pull/7"
    board.store.save(board.store.REVIEWS(), {"checked": NOW, "prs": dict([
        asked(1, "unchecked", 2), asked(1, "open", 1, "example/hello")])})
    assert [of(row, "key", "what") for row in board()["reviews"]] == [
        ("example/hello#1", "mona"), ("octocat/hello#1", "unchecked: GitHub did not show it")]


def test_reviews_say_when_the_chat_was_read_long_ago(board):
    def note(**read):
        board.store.save(board.store.READS(), {"parts": read})
        return board().get("reviewsNote")
    assert "reviews" not in board() and "reviewsNote" not in board()
    board.store.save(board.store.REVIEWS(), {"checked": None, "prs": {}})
    assert board()["reviews"] == []
    assert note() is None   # no chat is on
    board.settings(parts=["my-chat", "my-list"])
    assert note(**{"my-chat": {"read": NOW - 3 * HOUR}, "my-list": {"read": NOW}}) == "read 3h ago"
    assert note(**{"my-chat": {"read": NOW - HOUR}, "my-list": {"read": NOW - 3 * HOUR}}) is None
    assert note() == "never read"
    board.settings(parts=["my-chat", "their-chat"])
    assert note(**{"my-chat": {"read": NOW}, "their-chat": {"read": NOW - 5 * HOUR}}) == "read 5h ago"


@pytest.mark.parametrize("name", ["REVIEWS", "WATCH", "PAUSES", "LIVE"])
def test_a_file_that_cannot_be_read_is_named(board, load, name):
    file = getattr(board.store, name)()
    file.write_text("{not json")
    with pytest.raises(load("ship").Fail, match=re.escape(file.name)):
        board()


# ---- for the files that call it

def test_items_can_ask_with_a_state_that_is_not_saved_yet(board, load):
    items = load("items")
    board.user("## Focus order\n\n- EX-1 one\n")
    given = {"items": [{"key": "EX-1", "title": "say hello", "url": "https://list.example/EX-1", "state": "open",
                        "word": "Todo", "by": {"name": "mona", "trusted": True}, "mine": True, "marks": ["picked"]},
                       {"key": "EX-2", "title": "say bye", "url": "https://list.example/EX-2", "state": "open",
                        "word": "Todo", "by": {"name": "mona", "trusted": True}, "mine": True, "due": "2026-12-30"}],
             "whole": True}
    state = items.write({"my-list": given}, NOW)
    assert state["suggested"] == ["EX-2"]
    assert keys(board()["next"]) == ["EX-1", "EX-2"]
    assert keys(board.sidebar.current(NOW, {**state, "suggested": []})["next"]) == ["EX-1"]


def test_the_command_prints_one_json(board, capsys, monkeypatch):
    monkeypatch.setattr(board.sidebar.time, "time", lambda: NOW)
    board.sidebar.main([])
    assert json.loads(capsys.readouterr().out) == board()
