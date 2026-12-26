"""scripts/tools.py against a switchboard file and folders of the dual review that the tests write."""
import json
import os
import shlex
import sqlite3
import subprocess
from contextlib import closing
from types import SimpleNamespace

import pytest

TABLES = """CREATE TABLE sessions (id TEXT PRIMARY KEY, name TEXT, pid INTEGER, last_seen REAL, ended_at REAL,
branch TEXT, doing TEXT, repo TEXT);
CREATE TABLE leases (resource TEXT PRIMARY KEY, holder TEXT, holder_name TEXT, purpose TEXT, since REAL,
expires REAL);"""


NOW = 1798127000   # as in conftest.py


@pytest.fixture
def tools(load):
    return load("tools")


@pytest.fixture
def board(world, clone, monkeypatch):
    """board(sessions, leases): switchboard's file with these rows. A session is in a clone of octocat/hello, unless its
    row ends with another folder. Two are always there: `hello-1`, which runs (this process), and `hello-2`, which has
    ended."""
    monkeypatch.setenv("SWITCHBOARD_HOME", str(world.tmp / "a #board"))
    (world.tmp / "a #board").mkdir()
    file, hello = world.tmp / "a #board" / "switchboard.db", clone("Octocat/hello")

    def write(sessions=(), leases=()):
        file.unlink(missing_ok=True)
        with closing(sqlite3.connect(file)) as db:
            db.executescript(TABLES)
            here = [("live", "hello-1", os.getpid(), world.now, None, "feat/one", ""),
                    ("gone", "hello-2", os.getpid(), world.now, world.now - 60, "feat/two", "")]
            db.executemany("INSERT INTO sessions VALUES (?,?,?,?,?,?,?,?)",
                           [(*one, hello)[:8] for one in (*here, *sessions)])
            db.executemany("INSERT INTO leases VALUES (?,?,?,?,?,?)", leases)
            db.commit()
        return file
    return write


def lease(name, holder="live", purpose="factory: 3 build · say hello", left=600):
    return name, holder, {"live": "hello-1", "gone": "hello-2"}.get(holder, holder), purpose, NOW - 600, NOW + left


def test_a_claim_says_who_holds_it_for_what_and_whether_they_are_there(tools, board, world):
    now = world.now
    board([("idle", "hello-3", None, now - 3600, None, None, None),
           ("old", "hello-4", None, now - 13 * 3600, None, None, None)],
          [lease("ticket:EX-1"), lease("ticket:EX-2", "gone"), lease("pr:hello#7", left=-300),
           lease("ticket:octocat/hello#12", "human:mona"), lease("ticket:EX-3", "idle"), lease("ticket:EX-4", "old"),
           lease("ticket:EX-5", "nobody", None)])
    found = tools.claims(now)
    assert found["ticket:EX-1"] == {"purpose": "factory: 3 build · say hello", "holder": "hello-1", "since": now - 600,
                                    "alive": True, "lapsed": 0}
    assert {name: (its["alive"], its["lapsed"]) for name, its in found.items()} == {
        "ticket:EX-1": (True, 0),
        "ticket:EX-2": (False, 0),              # it ended with its session
        "pr:hello#7": (False, 300),             # its time ran out
        "ticket:octocat/hello#12": (True, 0),   # the user holds it themselves
        "ticket:EX-3": (True, 0),               # a session without a process id, seen an hour ago
        "ticket:EX-4": (False, 0),              # and one seen 13 hours ago
        "ticket:EX-5": (False, 0)}              # a session that switchboard does not know
    assert found["ticket:EX-5"]["purpose"] == ""


def test_only_claims_on_an_item_a_named_pull_request_or_a_task_of_the_factory_count(tools, board, world):
    names = [("ticket:EX-1", "anything"), ("pr:7", "factory: 5 finish"), ("pr:hello#7", None), ("stack", "factory: 3"),
             ("task:demo", "factory: checking · the demo"), ("task:index", "indexing")]
    board((), [lease(name, purpose=purpose) for name, purpose in names])
    assert {*tools.claims(world.now)} == {"ticket:EX-1", "pr:hello#7", "task:demo"}


def test_a_process_of_another_user_counts_as_running(tools, board, world):
    board([("root", "hello-3", 1, world.now, None, "feat/three", None)])
    assert tools.branches(world.now) == {("octocat/hello", "feat/one"): "hello-1",
                                         ("octocat/hello", "feat/three"): "hello-3"}


def test_a_process_that_ended_without_a_word_does_not(tools, board, world):
    over = subprocess.Popen(["true"])
    over.wait()
    board([("dead", "hello-3", over.pid, world.now, None, "feat/three", None)])
    assert tools.branches(world.now) == {("octocat/hello", "feat/one"): "hello-1"}


def test_a_branch_belongs_to_the_repos_that_the_sessions_folder_is_a_clone_of(tools, board, clone, world):
    """A fork knows two. A folder that is gone, or that is in no repo, has none."""
    pid, now = os.getpid(), world.now
    board([("fork", "hello-3", pid, now, None, "dev", "", clone("mona/hello", "octocat/hello.net")),
           ("moved", "hello-4", pid, now, None, "feat/4", "", "/nowhere"),
           ("home", "hello-5", pid, now, None, None, "", None)])
    assert tools.branches(now) == {("octocat/hello", "feat/one"): "hello-1", ("mona/hello", "dev"): "hello-3",
                                   ("octocat/hello.net", "dev"): "hello-3"}


def test_sessions_that_say_what_they_do_are_named_unless_a_claim_says_it(tools, board, world, monkeypatch):
    now, pid = world.now, os.getppid()
    monkeypatch.setattr(tools, "lineage", lambda: {os.getpid()})
    board([("here", "hello-9", os.getpid(), now, None, None, "this session"),
           ("a", "hello-3", pid, now, None, "dev", "tidying"), ("b", "hello-4", pid, now, None, None, "on EX-1"),
           ("c", "hello-5", pid, now - 3700, None, None, "long ago"), ("d", "hello-6", pid, now, now, None, "ended"),
           ("e", "hello-7", pid, now, None, None, "a demo")],
          [lease("ticket:EX-1", "b"), lease("ticket:EX-2", "a", left=-1), lease("task:demo", "e")])
    assert tools.doing_sessions(now) == [
        ("hello-3", "tidying", [("octocat/hello", "dev")]), ("hello-7", "a demo", [])]


def test_the_session_that_asks_is_among_the_processes_above_this_one(tools):
    assert {os.getpid(), os.getppid()} <= tools.lineage()


def test_what_switchboard_has_just_written_is_read_and_its_files_stay_as_they_are(tools, board, world):
    file = board()
    with closing(sqlite3.connect(file)) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("INSERT INTO leases VALUES ('ticket:EX-1', 'live', 'hello-1', 'x', 0, 9e9)")
        db.commit()
        assert file.with_name("switchboard.db-wal").stat().st_size
        assert "ticket:EX-1" in tools.claims(world.now)
    # Its last writer took the two files beside it away, and reading makes none.
    assert "ticket:EX-1" in tools.claims(world.now) and [*file.parent.iterdir()] == [file]


def test_nobody_is_never_said_when_switchboard_cannot_be_asked(tools, load, board, world):
    fail = load("ship").Fail
    with pytest.raises(fail, match="not in use on this computer.*nobody can say which session works on what"):
        tools.claims(world.now)
    file = board()
    file.write_text("no database")
    for ask in (tools.claims, tools.branches, tools.doing_sessions):
        with pytest.raises(fail, match="can't be read .*nobody can say which session works on what"):
            ask(world.now)


def test_the_command_of_a_claim_survives_the_shell(tools):
    purpose = "factory: 3 build · mona's `x` $(y)"
    assert shlex.split(tools.claim("pr:hello#7", purpose), comments=True) == [
        "switchboard", "lease", "pr:hello#7", "acquire", "--ttl", "72h", "--purpose", purpose]


# The dual review

def patch(path, *lines, at=1, base="1111111", now="2222222", mode=""):
    """`base` and `now` are the hashes of the file before the diff and after it: another `base` when a rebase or a merge
    brought in what the base did to it."""
    return "\n".join([f"diff --git a/{path} b/{path}{mode}", f"index {base}..{now} 100644", f"--- a/{path}",
                      f"+++ b/{path}", f"@@ -{at} +{at} @@", f" context {at}", *lines, ""])


def finding(name, **more):
    return {"id": name, "severity": "blocking", "file": "a.py", "line": 3, "title": f"title of {name}", **more}


@pytest.fixture
def reviewed(world):
    """reviewed("20261224-100000", diff): a finished review of hello#7 that read `sha`. What `opus` and `codex` found, and
    more files, by name."""
    def write(start, diff="", sha="old", repo="hello", finished=True, root=world.tmp / "runs", **files):
        folder = root / f"{repo}-pr7-{start}"
        (folder / "round1").mkdir(parents=True)
        about = {"url": f"https://github.com/octocat/{repo}/pull/7", "headRefOid": sha}
        (folder / "pr.json").write_text(json.dumps(about))
        (folder / "diff.patch").write_text(diff)
        (folder / "reviewers.json").write_text(json.dumps({"sides": [{"name": "opus"}, {"name": "codex"}]}))
        for side in ("opus", "codex"):
            if side in files:
                (folder / "round1" / f"{side}.json").write_text(json.dumps({"findings": files[side]}))
        for name in ("decisions", "pairs"):
            if name in files:
                (folder / f"{name}.json").write_text(json.dumps(files[name]))
        if finished:
            (folder / "final.md").touch()
        return folder
    return write


def test_the_newest_finished_review_is_the_one_that_counts(tools, pr, world, reviewed):
    assert tools.review_of(pr()) is None and tools.unreviewed(pr()) is None
    first = reviewed("20261224-100000", patch("a.py", "+x = 1"), sha="one")
    reviewed("20261224-110000", sha="two", finished=False)
    reviewed("20261224-120000", sha="three", repo="notes")
    reviewed("20261224-130000.old", sha="four")   # put aside by hand
    # A rebase moved it, and GitHub writes longer hashes.
    world.answers(patch("a.py", "+x = 1", at=90, base="33333334444", now="55555556666"), "pr diff")
    assert tools.review_of(pr()) == {"folder": first, "sha": "one", "finished": True, "open": [], "changed": []}
    assert [(run["sha"], run["finished"]) for run in tools.runs(pr())] == [("one", True), ("two", False)]
    assert tools.runs(pr())[0]["folder"] == first


def test_code_that_changed_since_is_named_and_docs_and_tests_are_not(tools, pr, world, reviewed):
    """A removed SQL comment is a `---` line."""
    reviewed("20261224-100000", patch("q.sql", "--- one") + patch("a.py", "+x = 1") + patch("test_a.py", "+old"))
    world.answers(patch("q.sql", "--- two") + patch("a.py", "+x = 1") + patch("b.py", "+y = 1") + patch("a.md", "+new"),
                  "pr diff")
    assert tools.unreviewed(pr()) == ["b.py", "q.sql"]
    its = tools.review_of(pr())
    assert (its["changed"], its["open"]) == (["b.py", "q.sql"], [])


def test_a_push_that_moves_a_reviewed_line_changed_the_file(tools, pr, world, reviewed):
    reviewed("20261224-100000", patch("a.py", "+check(user)", at=5) + patch("b.py", "+x = 1"))
    world.answers(patch("a.py", "+check(user)", at=50, base="11111119999", now="5555555") + patch("b.py", "+x = 1"),
                  "pr diff")
    assert tools.unreviewed(pr()) == ["a.py"]


REBASED = {"base": "3333333", "now": "4444444"}


@pytest.mark.parametrize("read, now", [
    (patch("a.py", "+a = 1\fb = 1"), patch("a.py", "+a = 1\fb = 2", **REBASED)),   # a form feed ends no line
    (patch("a.py", "+x"), patch("a.py", "+x", mode="\nold mode 100644\nnew mode 100755", **REBASED)),
    (patch("a.py", "Binary files differ"), patch("a.py", "Binary files differ", **REBASED)),   # its hash shows it
])
def test_code_that_changed_in_a_rebase_is_named(tools, pr, world, reviewed, read, now):
    reviewed("20261224-100000", read)
    world.answers(now, "pr diff")
    assert tools.unreviewed(pr()) == ["a.py"]


def test_code_that_a_new_name_takes_out_of_use_is_named(tools, pr, world, reviewed):
    reviewed("20261224-100000")
    world.answers("diff --git a/a.py b/test_a.py\nsimilarity index 100%\nrename from a.py\nrename to test_a.py\n",
                  "pr diff")
    assert tools.unreviewed(pr()) == ["test_a.py"]


def test_at_the_reviewed_commit_github_is_not_asked(tools, pr, world, reviewed):
    reviewed("20261224-100000", patch("a.py", "+x = 1"), sha=pr()["headRefOid"])
    assert tools.unreviewed(pr()) == [] and world.asked() == []


def test_a_diff_too_large_for_github_to_show_counts_as_changed(tools, load, pr, world, reviewed):
    reviewed("20261224-100000", patch("a.py", "+x = 1"))
    world.answers("", "pr diff", rc=1, err="could not find pull request diff: HTTP 406: Sorry, the diff exceeded the "
                                           "maximum number of files (300).")
    assert tools.unreviewed(pr()) == ["a.py"]


def test_any_other_failure_of_github_is_said(tools, load, pr, world, reviewed):
    reviewed("20261224-100000", patch("a.py", "+x = 1"))
    world.answers("", "pr diff", rc=1, err="HTTP 502")
    with pytest.raises(load("ship").Fail, match="HTTP 502"):
        tools.review_of(pr())


def test_open_is_what_its_judge_left_to_act_on(tools, pr, reviewed):
    head = pr()["headRefOid"]
    ended = {"A-1": "blocking", "B-1": "unresolved", "A-2": "needs-check", "A-3": "non-blocking", "A-4": "nit",
             "B-2": "rejected", "OLD-1": "blocking", "OLD-2": "author-deferred"}
    decided = {**{name: {"as": how, "why": "seen"} for name, how in ended.items()}, "notes": ["blocking"], "head": "a7"}
    reviewed("20261224-100000", sha=head, opus=[finding(f"A-{n}") for n in range(1, 5)],
             codex=[finding("B-1"), finding("B-2")], decisions=decided,
             pairs={"same": [], "carried": [finding("OLD-1"), finding("OLD-2")]})
    its = tools.review_of(pr())
    left = ("A-1", "B-1", "A-2", "A-3", "OLD-1")
    assert [f["title"] for f in its["open"]] == [f"title of {name}" for name in left]
    assert its["changed"] == []
    reviewed("20261224-110000", sha=head, opus=[finding("A-1")], decisions={"A-1": {"as": "dropped-by-judge"}})
    assert tools.review_of(pr())["open"] == []


def test_when_nothing_says_what_became_of_the_findings_all_are_open(tools, pr, reviewed):
    reviewed("20261224-100000", sha=pr()["headRefOid"], opus=[finding("A-1")], codex=[finding("B-1")])
    assert [f["id"] for f in tools.review_of(pr())["open"]] == ["A-1", "B-1"]


@pytest.mark.parametrize("name, said, missing", [
    ("dual-review", "", False),
    ("claude", '[{"id": "dual-agent-pr-review@shop", "enabled": true}]', False),   # installed after the session began
    ("claude", '[{"id": "dual-agent-pr-review@shop", "enabled": false}]', True),
    ("claude", "[]", True),
    ("claude", "an error", False)])   # nobody knows, so no review is let off
def test_whether_a_review_can_run_here(tools, tmp_path, monkeypatch, name, said, missing):
    (tmp_path / name).write_text(f"#!/bin/sh\nprintf '%s' '{said}'\n")
    (tmp_path / name).chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:/usr/bin:/bin")
    assert tools.no_reviewer() == (tools.NO_REVIEWER if missing else "")


def test_who_read_a_pr_are_those_that_answered_and_who_took_over(tools, reviewed):
    folder = reviewed("20261224-100000", opus=[])
    assert tools.readers(folder) == ["opus"]
    (folder / "round1/codex.json").write_text('{"findings": []}')
    (folder / "round1/codex.status").write_text("ok (low evidence)")
    assert tools.readers(folder) == ["opus", "codex"]
    (folder / "round1/codex.status").write_text("ok — by sonnet-2, sonnet/high: codex is out of quota")
    assert tools.readers(folder) == ["opus", "sonnet-2"]
    (folder / "round1/codex.status").write_text("ok — peer: claude-sonnet-5-6/high (fallback: codex out of credits)")   # before 0.13
    assert tools.readers(folder) == ["opus", "sonnet"]


def test_a_run_from_before_the_list_of_reviewers_is_read_too(tools, pr, reviewed):
    folder = reviewed("20261224-100000", sha=pr()["headRefOid"])
    (folder / "reviewers.json").unlink()
    (folder / "round1/claude.json").write_text(json.dumps({"findings": [finding("CC-1")]}))
    (folder / "round1/sonnet.json").write_text(json.dumps({"findings": [finding("SN-1")]}))
    assert [f["id"] for f in tools.review_of(pr())["open"]] == ["CC-1", "SN-1"]
    assert tools.readers(folder) == ["claude", "sonnet"]


def test_the_runs_are_where_the_review_keeps_them(tools, pr, world, reviewed, monkeypatch):
    """The environment, then its settings, this account's first, then those from before 0.13, then its usual place."""
    own, new = world.tmp / ".claude/dual-review", world.tmp / ".config/dual-review"
    new.mkdir(parents=True)
    for sha, root in (("env", world.tmp / "runs"), ("account", world.tmp / "account"), ("user", world.tmp / "user"),
                      ("old", world.tmp / "else"), ("usual", own / "runs")):
        reviewed("20261224-100000", sha=sha, root=root)

    def at():
        return [run["sha"] for run in tools.runs(pr())]

    (own / "settings.json").write_text(json.dumps({"runs": "~/else"}))
    (new / "account.toml").write_text('runs = "~/account"')
    (new / "user.toml").write_text('runs = "~/user"')
    assert at() == ["env"]
    monkeypatch.delenv("DUAL_REVIEW_RUNS")
    assert at() == ["account"]
    (new / "account.toml").write_text("version = 1")
    assert at() == ["user"]
    (new / "user.toml").unlink()
    assert at() == ["usual"]   # the new files end the old one
    (new / "account.toml").unlink()
    assert at() == ["old"]
    (own / "settings.json").unlink()
    assert at() == ["usual"]


def test_a_file_of_the_review_that_cannot_be_read_is_named(tools, load, pr, reviewed):
    folder = reviewed("20261224-100000", sha=pr()["headRefOid"])
    (folder / "round1" / "opus.json").write_text('{"findings": [')
    with pytest.raises(load("ship").Fail, match="opus.json can't be read"):
        tools.review_of(pr())


def test_without_ps_it_says_what_to_install(tools, load, monkeypatch):
    monkeypatch.setenv("PATH", "/nowhere")
    with pytest.raises(load("ship").Fail, match="install the package procps"):
        tools.processes()


@pytest.mark.parametrize("clock, seconds", [("00:05", 5), ("01:02:03", 3723), ("07-17:52:28", 669148)])
def test_how_long_a_process_has_run(tools, monkeypatch, clock, seconds):
    line = f"  42     1 S+   ??       {clock} sleep 1000000\n"
    monkeypatch.setattr(tools.subprocess, "run", lambda *args, **more: SimpleNamespace(stdout=line))
    assert tools.processes() == {42: {"parent": 1, "terminal": False, "age": seconds, "command": "sleep 1000000"}}


def test_an_ended_process_that_its_parent_has_not_cleared_does_not_count(tools):
    with subprocess.Popen(["true"]) as ended, subprocess.Popen(["sleep", "60"]) as runs:
        os.waitid(os.P_PID, ended.pid, os.WEXITED | os.WNOWAIT)   # it has ended, and `ps` still lists it
        every = tools.processes()
        runs.kill()
    assert runs.pid in every and ended.pid not in every
