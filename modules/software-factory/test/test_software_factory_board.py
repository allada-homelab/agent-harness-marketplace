"""scripts/board.py: a row for each item of the user's with its open pull requests, what comes next and whose turn that
is.

GitHub, switchboard and the files of the factory are the tests' own, and so are the two parts that are on."""
import os
import sqlite3
from contextlib import closing
from types import SimpleNamespace

import pytest

DAY = 24 * 3600
NOW_IS = {"name": "Sprint 55", "ends": "2026-12-31", "when": "now"}
THEN = {"name": "Sprint 56", "ends": "2027-01-14", "when": "next"}
GREEN = "could merge now"
OPENED = 1798106400   # when conftest's pull requests were opened, 2026-12-24 10:00 UTC


def link(number, repo="octocat/hello"):
    return f"https://github.com/{repo}/pull/{number}"


def named(number, repo="octocat/hello", ref=None):
    return f"[{ref or repo.split('/')[1] + '#' + str(number)}]({link(number, repo)})"


def item(state="open", word="Todo", priority=0, group=NOW_IS, needs=(), **over):
    """An item as items.json has it, but for its title and address. `needs`: (key, state)."""
    return {"part": "linear", "repo": None, "repo_path": None, "due": None, "mine": True, "closes": None, "prs": [],
            "priority": priority, "groomed": False, "picked": False, "needs_input": False, "state": state,
            "status": word, "done": False, "landed": state == "landed", "group": group, "trusted": True,
            "needs": [{"key": key, "state": how} for key, how in needs], "blocked_by": [key for key, _ in needs],
            **over}


@pytest.fixture
def board(load, world, clone, monkeypatch, capsys):
    """board({"EX-1": item()}, node(7)): the lines of the board with these items and open pull requests."""
    part = SimpleNamespace(name="linear", toml={"read": {"gives": ["items"], "key": "[A-Z]+-[0-9]+"}})
    world.settings(user='version = 1\n[on]\nparts = ["linear"]\n')
    chat = SimpleNamespace(name="slack", toml={"read": {"gives": ["signals"]}})
    monkeypatch.setattr(load("parts"), "active", lambda setup: [part, chat])
    monkeypatch.setenv("SWITCHBOARD_HOME", str(world.tmp))
    monkeypatch.setenv("TZ", "UTC")
    module, store = load("board"), load("store")
    monkeypatch.setattr(module.time, "time", lambda: world.now)

    hello = clone("octocat/hello")

    def sessions(*rows, claims=(), folder=hello):
        """Switchboard's file. A session: (name, branch), in `folder`; a claim: (what, session)."""
        (world.tmp / "switchboard.db").unlink(missing_ok=True)
        with closing(sqlite3.connect(world.tmp / "switchboard.db")) as db:
            db.executescript("""CREATE TABLE sessions (id TEXT PRIMARY KEY, name TEXT, pid INTEGER, last_seen REAL,
                ended_at REAL, branch TEXT, doing TEXT, repo TEXT);
                CREATE TABLE leases (resource TEXT PRIMARY KEY, holder TEXT, holder_name TEXT, purpose TEXT, since REAL,
                expires REAL);""")
            db.executemany("INSERT INTO sessions VALUES (?,?,?,?,?,?,'',?)",
                           [(name, name, os.getpid(), world.now, None if name != "over" else 1, branch, folder)
                            for name, branch in rows])
            db.executemany("INSERT INTO leases VALUES (?,?,?,'factory: 3 build',0,?)",
                           [(what, name, name, world.now + (60 if name != "late" else -60)) for what, name in claims])
            db.commit()

    def draw(items=None, *prs, done=(), read=world.now, error=None, pauses=None):
        if items is not None:
            tickets = {key: {"title": f"Say {key}", "url": f"https://tracker.example/{key}", **it}
                       for key, it in items.items()}
            store.save(store.ITEMS(), {**load("items").BEFORE, "written_at": load("items").iso(read),
                                       "tickets": tickets, "done": list(done)})
            store.save(store.READS(), {"parts": {"linear": {"read": read, "error": error}}})
        store.save(store.PAUSES(), pauses or {})
        world.answers([{"data": {"search": {"pageInfo": {"hasNextPage": False}, "nodes": list(prs)}}}], "graphql")
        module.main([])
        return capsys.readouterr().out.splitlines()

    sessions()
    return SimpleNamespace(draw=draw, sessions=sessions, settings=world.settings, answers=world.answers, now=world.now,
                           fail=load("ship").Fail, module=module)


def cells(lines, name):
    """The cells of the row of an item or a pull request, or None."""
    return next((line[2:-2].split(" | ") for line in lines if line.startswith(f"| [{name}](")), None)


def draft(node, number, *, key=None, **over):
    return node(number, isDraft=True, body=f"Part of {key}" if key else "", **over)


# --- the rows of the items

def test_an_item_with_its_pull_requests(board, node):
    lines = board.draw({"EX-1": item("started", "In Progress", 2, due="2026-12-30")},
                       node(7, body="Fixes EX-1"), draft(node, 8, headRefName="feat/ex-1-more"),
                       draft(node, 9, repo="octocat/notes", title="Say it (EX-1)", mergeable="CONFLICTING"))
    assert "## Now: Sprint 55, ends 2026-12-31" in lines
    assert "| Item | Status | Priority | Due | PRs | Next | Who | Waits for |" in lines
    assert cells(lines, "EX-1") == [
        "[EX-1](https://tracker.example/EX-1) Say EX-1", "In Progress", "High", "2026-12-30",
        f"{named(7)} ready, {named(8)} draft, {named(9, 'octocat/notes')} draft",
        f"hello#7: {GREEN}; hello#8: a finished draft; notes#9: conflicts with main", "agent", ""]


def test_one_pull_request_needs_no_name_before_what_is_next(board, node):
    lines = board.draw({"EX-1": item("started", "Doing")}, node(7, body="Part of EX-1"))
    assert cells(lines, "EX-1")[4:] == [f"{named(7)} ready", GREEN, "you", ""]


def test_two_repos_of_one_name_are_told_apart(board, node):
    lines = board.draw({"EX-1": item("started", "Doing")}, node(7, body="Part of EX-1"),
                       node(7, "mona/hello", mergeable="CONFLICTING"))
    assert cells(lines, "EX-1")[4] == f"{named(7, ref='octocat/hello#7')} ready"
    assert cells(lines, "mona/hello#7")[2:] == ["conflicts with main", "agent"]


@pytest.mark.parametrize("it, following", [
    (item(), ["Todo", "", "", "", "not started", "", ""]),
    (item("started", "Doing"),
     ["Doing", "", "", "", "in progress, no open PR: link its PR or say where the work is", "you", ""]),
    (item("landed", "In review"), ["In review", "", "", "", "merged: close it", "agent", ""]),
    (item("landed", "in-review", needs_input=True),
     ["in-review", "", "", "", "merged: it waits for your test", "you", "your input"]),
    (item(groomed=True), ["Todo", "", "", "", "groomed: pick an approach", "you", ""]),
    (item(groomed=True, picked=True), ["Todo", "", "", "", "ready to build", "agent", ""]),
    (item(groomed=True, picked=True, rests=True),
     ["Todo", "", "", "", "say go: one of its pull requests has merged", "you", ""]),
    (item(groomed=True, needs_input=True), ["Todo", "", "", "", "groomed: pick an approach", "you", "your input"]),
    (item(needs=[("EX-5", "open"), ("EX-6", "started"), ("its needs could not be read", "unknown")]),
     ["Todo", "", "", "", "not started", "others", "EX-5 (Todo), EX-6 (started), its needs could not be read"]),
    (item(picked=True, needs=[("EX-6", "open")]),
     ["Todo", "", "", "", "blocked by EX-6 (open)", "others", "EX-6 (open)"])])
def test_an_item_without_a_pull_request(board, it, following):
    assert cells(board.draw({"EX-1": it, "EX-5": item()}), "EX-1")[1:] == following


def test_what_an_item_asks_stands_above_its_pull_request(board, node):
    lines = board.draw({"EX-1": item("started", "Doing", needs_input=True)},
                       node(7, body="Part of EX-1", mergeable="CONFLICTING"))
    assert cells(lines, "EX-1")[5:] == ["conflicts with main", "you", "your input"]


def test_open_sub_items_hold_back_the_start_of_an_item_but_not_its_pull_request(board, node):
    sub = [{"key": "EX-9", "state": "open", "sub": True}]
    open_sub = {"needs": board.module.parts.needs(sub), "blocked_by": ["EX-9"]}   # as a reader gives them
    lines = board.draw({"EX-1": item("started", "Doing") | open_sub, "EX-2": item(picked=True) | open_sub},
                       draft(node, 7, key="EX-1"))
    assert cells(lines, "EX-1")[5:] == ["a finished draft", "you", ""]
    assert cells(lines, "EX-2")[5:] == ["blocked by EX-9 (open)", "others", "EX-9 (open)"]


def test_the_tracker_is_behind_when_an_item_has_a_pull_request_and_was_never_started(board, node):
    lines = board.draw({"EX-1": item(), "EX-2": item("started", "Doing")},
                       draft(node, 7, key="EX-1"), draft(node, 8, key="EX-2"))
    assert [cells(lines, key)[1] for key in ("EX-1", "EX-2")] == ["Todo → mark it as started", "Doing"]


def test_whose_items_are_listed(board, node):
    lines = board.draw({"EX-1": item(), "EX-2": item(mine=None), "EX-3": item(mine=False), "EX-4": item(mine=False)},
                       draft(node, 7, key="EX-4"))
    assert cells(lines, "EX-1")[0].endswith(") Say EX-1") and cells(lines, "EX-2")[0].endswith("EX-2 (unassigned)")
    assert not cells(lines, "EX-3") and cells(lines, "EX-4")[0].endswith(") Say EX-4")


def test_the_order_and_the_groups(board):
    items = {"EX-10": item(priority=2), "EX-9": item(priority=2), "EX-1": item(), "EX-2": item(priority=1),
             "EX-30": item(priority=2, due="2026-12-28"), "EX-4": item(priority=1, group=THEN),
             "octocat/hello#3": item(priority=1, group={"name": "v2 | big", "ends": None, "when": None}),
             "EX-5": item(priority=1, group=None)}
    rows = [line for line in board.draw(items) if line[:3] in ("## ", "| [")]
    assert [line[3:] if line[0] == "#" else line[3:].partition("]")[0] for line in rows] == [
        "Now: Sprint 55, ends 2026-12-31", "EX-2", "EX-30", "EX-9", "EX-10", "EX-1",
        "Next: Sprint 56, ends 2027-01-14", "EX-4", "v2 | big", "octocat/hello#3", "No cycle or milestone", "EX-5"]


def test_a_title_stays_in_its_cell_and_is_cut(board):
    lines = board.draw({"EX-1": item(title="a | b" + "x" * 60, status="Now | then")})
    assert "| [EX-1](https://tracker.example/EX-1) a \\| b" + "x" * 45 + " | Now \\| then | " in "\n".join(lines)


# --- pull requests without an item

def test_a_pull_request_without_an_item_has_its_own_table(board, node):
    lines = board.draw({"EX-1": item()}, node(7, body="About EX-1", title="Say | hello"), draft(node, 8, key="EX-6"),
                       done=["EX-6"])
    at = lines.index("## PRs without an item")
    assert lines[at + 2:at + 6] == ["| PR | State | Next | Who |", "|---|---|---|---|",
                                    f"| {named(7)} Say \\| hello | ready | {GREEN} | you |",
                                    f"| {named(8)} Say hello | draft | a finished draft | you |"]
    assert "listed by no tracker" not in "\n".join(lines)   # EX-1 is only talk there, and EX-6 is over


def test_an_item_that_is_over_is_no_row_any_more(board, node):
    lines = board.draw({"EX-1": item("done", "Done"), "EX-2": item("dropped", "Canceled")}, draft(node, 7, key="EX-1"))
    assert lines[0] == "## PRs without an item" and cells(lines, "hello#7") and lines[-1].startswith("0 items: ")


def test_a_word_that_could_be_an_item_is_said_and_stops_nothing(board, node):
    lines = board.draw({"EX-1": item()}, draft(node, 7, key="EX-77"), draft(node, 8, key="EX-1"), read=OPENED - 1)
    assert cells(lines, "hello#7") and cells(lines, "EX-1")[6] == "you"
    assert ("Named there, but listed by no tracker: EX-77. If one is an item, call software_factory_refresh, then run "
            "this again.") in lines


def test_a_word_that_the_tracker_was_asked_about_is_not_said_again(board, node):
    lines = board.draw({"EX-1": item()}, draft(node, 7, key="NODE-26"), read=OPENED + 1)
    assert cells(lines, "hello#7") and "listed by no tracker" not in "\n".join(lines)


def test_without_items_it_is_the_table_of_pull_requests(board, node):
    lines = board.draw(None, node(7))
    assert lines[0] == "The items of `linear` have never been read: call software_factory_refresh, then run this again"
    assert [line for line in lines if line.startswith("## ")] == ["## PRs without an item"]
    assert lines[-1].startswith("0 items: ") and lines[-1].endswith("; 1 PRs without an item")


# --- what the settings leave out

def test_an_item_of_a_group_that_is_off_shows_only_with_a_pull_request(board, node):
    board.settings(user='version = 1\n[groups]\nhome = ["octocat/*"]\nwork = ["example/*"]\n'
                        '[on]\ngroups = ["home"]\nparts = ["linear"]\n')
    lines = board.draw({"EX-1": item(repo="example/app"), "EX-2": item(repo="example/app"),
                        "EX-3": item(repo="octocat/hello"), "EX-4": item()}, node(7, body="Part of EX-2"))
    assert [key for key in ("EX-1", "EX-2", "EX-3", "EX-4") if cells(lines, key)] == ["EX-2", "EX-3", "EX-4"]


def test_pull_requests_that_the_settings_hide_or_leave_alone(board, node):
    board.settings(user='version = 1\n[on]\nhide = ["octocat/old"]\nleave = ["octocat/notes"]\nparts = ["linear"]\n')
    lines = board.draw({"EX-1": item("started", "Doing")}, node(7, "octocat/old", body="Fixes EX-1"),
                       node(8, "octocat/notes"))
    assert cells(lines, "EX-1")[4] == "" and "old#7" not in "\n".join(lines)
    assert cells(lines, "notes#8")[2:] == [f"left alone, as your settings say ({GREEN})", ""]


# --- pauses

def test_a_pause_makes_it_nobodys_turn_until_it_ends(board, node):
    def pause(left, note=""):
        return {"until": board.now + left, "note": note, "set": 0}

    lines = board.draw({"EX-1": item(picked=True), "EX-2": item("started", "Doing"), "EX-3": item(picked=True)},
                       node(7, body="Fixes EX-2"), node(8),
                       pauses={"EX-1": pause(DAY, "the freeze"), "octocat/hello#7": pause(-DAY),
                               "octocat/hello#8": pause(2 * DAY)})
    assert cells(lines, "EX-1")[5:7] == ["paused until 12-25: the freeze", ""]
    assert cells(lines, "EX-2")[5:7] == ["paused ended 12-23: resume, extend or clear", "you"]
    assert cells(lines, "hello#8")[2:] == ["paused until 12-26", ""]
    assert lines[-1] == ("3 items: 1 for an agent, 1 for you, 0 waiting on others, 1 not started, paused or left "
                         "alone; 1 PRs without an item")


def test_its_first_line_says_that_everything_is_paused(board, load):
    load("store").save(load("store").PAUSE_ALL(), {"set": board.now})
    lines = board.draw({"EX-1": item(picked=True)})
    assert lines[0] == "Everything is paused since 12-24 15:43, until `software-factory pause all --end`"
    assert cells(lines, "EX-1")


def test_a_set_that_goes_on_stands_above_the_table_in_one_line(board, load):
    load("asked").write({"at": board.now, "name": "notes", "said": "go", "land": False, "items": {"EX-1": {}, "EX-2": {}}})
    lines = board.draw({"EX-1": item(groomed=True, picked=True)}, done=["EX-2"])
    assert "Set notes: 1 of 2 done · 1 waits" in lines


# --- what the user holds

RED = {"mergeable": "CONFLICTING"}   # an agent's turn


@pytest.fixture
def order(load):
    """order("- EX-1 [hold]"): the user's Focus order."""
    store = load("store")

    def write(*lines):
        store.USER().parent.mkdir(exist_ok=True)
        store.USER().write_text("\n".join(["## Focus order", "", *lines]))
    return write


def test_what_the_user_holds_waits_for_their_go(board, node, order):
    order("- EX-1 the ramp [hold]", "- EX-2 the export [hold]", "- hello#8 [hold]", "- EX-3 more [hold until May]")
    lines = board.draw({"EX-1": item(picked=True), "EX-2": item("started", "Doing"), "EX-3": item(picked=True)},
                       node(7, body="Fixes EX-2", **RED), node(8, **RED))
    assert [cells(lines, key)[5:7] for key in ("EX-1", "EX-2", "EX-3")] == [
        ["on hold: say go", "you"], ["on hold: say go", "you"], ["its line in user.md can't be read", "you"]]
    assert cells(lines, "hello#8")[2:] == ["on hold: say go", "you"]


def test_a_hold_leaves_the_users_own_step_and_a_pause_as_they_are(board, node, order):
    order("- EX-1 [hold]", "- EX-2 [hold]")
    lines = board.draw({"EX-1": item("started", "Doing"), "EX-2": item(picked=True)}, node(7, body="Part of EX-1"),
                       pauses={"EX-2": {"until": board.now + DAY, "note": "", "set": 0}})
    assert [cells(lines, key)[5:7] for key in ("EX-1", "EX-2")] == [[GREEN, "you"], ["paused until 12-25", ""]]


def test_a_pause_holds_beside_a_second_repo_of_that_name(board, node):
    pause = {"until": board.now + DAY, "note": "", "set": 0}
    lines = board.draw({}, node(7), node(3, "mona/hello"), pauses={"octocat/hello#7": pause})
    assert cells(lines, "octocat/hello#7")[2:] == ["paused until 12-25", ""]


# --- who is at work

def test_the_session_at_work_stands_behind_whose_turn_it_is(board, node):
    board.sessions(("hello-1", "main"), ("hello-2", "feat/8"), ("over", "feat/9"), ("late", "main"),
                   claims=[("ticket:EX-1", "hello-1"), ("ticket:EX-3", "late"), ("pr:octocat/hello#7", "hello-1")])
    lines = board.draw({"EX-1": item(picked=True), "EX-2": item("started", "Doing"), "EX-3": item(picked=True),
                        "EX-4": item("started", "Doing")},
                       node(7), draft(node, 8, key="EX-2"), draft(node, 9, key="EX-4"))
    assert [cells(lines, key)[6] for key in ("EX-1", "EX-2", "EX-3", "EX-4")] == [
        "agent · hello-1", "you · hello-2", "agent", "you"]
    assert cells(lines, "hello#7")[3] == "you · hello-1"


def test_the_session_with_the_claim_on_an_ask_is_at_work_on_its_pull_request(board, node):
    board.sessions(("hello-1", "main"), claims=[("ticket:dark-mode", "hello-1")])
    assert cells(board.draw({}, node(7, headRefName="feat/dark-mode")), "hello#7")[3] == "you · hello-1"


def test_a_session_in_another_repo_is_not_at_work_on_a_branch_of_that_name(board, node, clone):
    board.sessions(("notes-1", "dev"), folder=clone("octocat/notes"))
    lines = board.draw(None, node(7, headRefName="dev"), node(8, "octocat/notes", headRefName="dev"))
    assert (cells(lines, "hello#7")[3], cells(lines, "notes#8")[3]) == ("you", "you · notes-1")


def test_that_nobody_can_say_who_is_at_work_is_said(board, node, monkeypatch, world):
    monkeypatch.setenv("SWITCHBOARD_HOME", str(world.tmp / "none"))
    lines = board.draw({"EX-1": item(picked=True)})
    assert "nobody can say which session works on what" in lines[0] and cells(lines, "EX-1")[6] == "agent"


# --- what it was made from

def test_items_of_an_old_or_failed_read_are_shown_with_a_line_that_says_so(board):
    now = board.now
    assert board.draw({"EX-1": item()}, read=now - 7200)[0].startswith("## Now")
    assert board.draw({"EX-1": item()}, read=now - 7300)[0] == (
        "The items of `linear` are from 2026-12-24 13:41: call software_factory_refresh, then run this again")
    lines = board.draw({"EX-1": item()}, error="it needs you to sign in")
    assert lines[0] == "The items of `linear` are from 2026-12-24 15:43: it needs you to sign in"
    assert cells(lines, "EX-1")


def test_a_mistake_in_the_settings_stands_on_top(board):
    board.settings(user='version = 1\n[on]\nhidden = []\nparts = ["nowhere"]\n[repo."octocat/hello"]\nx = 1\n')
    first, *mistakes, empty, heading = board.draw({"EX-1": item()})[:6]
    assert first == "Mistakes in your settings:" and empty == "" and heading.startswith("## Now")
    for line, wrong in zip(mistakes, ("`hidden`", "`x`", "there is no part nowhere"), strict=True):
        assert line.startswith("- user.toml") and wrong in line


def test_when_github_or_a_file_cannot_be_read_there_is_no_table(board, load, capsys):
    store = load("store")
    board.answers("", "graphql", err="search failed", rc=1)
    with pytest.raises(board.fail, match="search failed"):
        board.draw({"EX-1": item()})
    store.ITEMS().write_text("{")
    with pytest.raises(board.fail, match="items.json can't be read"):
        board.module.main([])
    assert capsys.readouterr().out == ""


def test_it_takes_no_argument(board):
    with pytest.raises(SystemExit):
        board.module.main(["tickets.json"])
