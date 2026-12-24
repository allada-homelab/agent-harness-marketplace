"""transcript-mine's scripted reader, end to end, with stand-ins for `claude` and `uv` on PATH.
What follows the reading, the judge and its report, is test_mine_report.py's."""

import json
import os
import sys
from pathlib import Path

import pytest
from test_review import Index, index  # noqa: F401  the fixture

MODULE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(MODULE / "skills/transcript-mine"))
sys.path.insert(0, str(MODULE / "skills/transcript-sweep"))
import findings as fi  # noqa: E402
import mine as mn  # noqa: E402
import review as rv  # noqa: E402

PLAN = {"loggedIn": True, "authMethod": "claude.ai", "apiProvider": "firstParty",
        "subscriptionType": "max"}
# Logs each call's argv, environment, folder and prompt; answers from answers.json in turn.
CLAUDE = """#!{python}
import json, os, pathlib, sys
here = pathlib.Path({here!r})
if sys.argv[1:] == ["auth", "status"]:
    print((here / "auth.json").read_text())
    raise SystemExit
calls = here / "calls.jsonl"
n = len(calls.read_text().splitlines()) if calls.exists() else 0
with calls.open("a") as log:
    log.write(json.dumps({{"argv": sys.argv[1:], "env": dict(os.environ),
                          "files": os.listdir(), "prompt": sys.stdin.read()}}) + "\\n")
for event in json.loads((here / "answers.json").read_text())[n]:
    sys.stdout.buffer.write((json.dumps(event, ensure_ascii=False) + "\\n").encode(
        "utf-8", "surrogatepass"))  # as Claude Code writes it: nothing escaped
"""
UV = """#!{python}
import json, pathlib, sys
here = pathlib.Path({here!r})
(here / "uv.json").write_text(json.dumps(sys.argv[1:]))
raise SystemExit(int((here / "uv.rc").read_text()))
"""


def found(ord_, quote, **more):
    return {"ord": ord_, "subject": "ruff", "category": "stopped_short", "label": "Lint-Skipped",
            "note": "the lint error was skipped", "quote": quote, "severity": "high",
            "user_acted": True, **more}


def entry(findings=(), s="S1", goal="fix the bug", summary="it was fixed"):
    return {"s": s, "goal": goal, "outcome": "completed", "summary": summary,
            "findings": list(findings)}


def answer(*entries, text=None, cost=0.5, credits=False, status="allowed", **result):
    """The events of one `claude -p --output-format stream-json` call."""
    return [{"type": "system", "subtype": "init", "model": "claude-sonnet-x"},
            {"type": "rate_limit_event",
             "rate_limit_info": {"status": status, "isUsingOverage": credits}},
            {"type": "result", "subtype": "success", "is_error": False, "total_cost_usd": cost,
             "result": text if text is not None else
             "```json\n" + json.dumps({"sessions": list(entries)}) + "\n```", **result}]


LIMIT = answer(text="You've hit your weekly limit · resets Dec 29, 4am", cost=0, is_error=True,
               status="rejected", credits=True)  # the flag stays set when credits run out too
REFUSED = answer(text="API Error: refused under the usage policy", cost=0.3, is_error=True)


class World:
    def __init__(self, root):
        self.root = root
        for name, script in (("claude", CLAUDE), ("uv", UV)):
            path = root / "bin" / name
            path.parent.mkdir(exist_ok=True)
            path.write_text(script.format(python=sys.executable, here=str(root)))
            path.chmod(0o755)
        self.login(PLAN)
        (root / "uv.rc").write_text("0")

    def login(self, status):
        (self.root / "auth.json").write_text(json.dumps(status))

    def answers(self, *calls):
        (self.root / "answers.json").write_text(json.dumps(calls))
        (self.root / "calls.jsonl").unlink(missing_ok=True)

    def calls(self):
        log = self.root / "calls.jsonl"
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    def store(self):
        return fi.open_findings(self.root)

    def rows(self):
        return self.store().execute("SELECT native_id, read_after, read_to FROM session_analyses"
                                    " ORDER BY id").fetchall()


@pytest.fixture(autouse=True)
def no_report(monkeypatch):
    monkeypatch.setattr(mn.mine_report, "write", lambda *args, **kwargs: 0)
    monkeypatch.setattr(mn.mine_report, "JUDGE_DOLLARS", 0)


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}")
    return World(tmp_path)


def talk(index: Index, name, ended="2026-06-02T00:00:00Z", said="skipping the lint error", **more):
    s = index.session(name, ended_at=ended, **more)
    index.user(s, f"fix the bug in {name}")
    index.assistant(s, said)
    return s


def go_on(index, session, user, assistant):
    index.user(session, user)
    index.assistant(session, assistant)
    index.conn.commit()


def run(world, capsys, *args, rc=0):
    assert mn.main(["--dest", str(world.root), "--days", "all", *args]) == rc
    done = capsys.readouterr()
    return done.out + done.err


def test_a_run_records_each_unread_session_once(world, index, capsys):
    talk(index, "one")
    index.close()
    world.answers(answer(entry([found(2, "skipping the lint error")])))

    out = run(world, capsys)

    assert "account: claude.ai login, max plan" in out
    assert "not read yet: 1 sessions, " in out and "nothing is left after it" in out
    assert "read 1 sessions, 1 findings, $0.50 at list price, run id 1" in out
    conn = world.store()
    assert conn.execute("SELECT skill, model, agent, json_extract(args, '$.extraction') FROM runs"
                        ).fetchall() == [("transcript-mine", "claude-sonnet-x", "claude",
                                          mn.EXTRACTION)]
    body = json.loads(conn.execute("SELECT body FROM session_analyses").fetchone()[0])
    assert body["went_badly"] == [{
        "ord": 2, "id": "id-1-2", "quote": "skipping the lint error",
        "note": "the lint error was skipped", "category": "stopped_short", "label": "lint-skipped",
        "severity": "high", "subject": "ruff", "user_acted": True}]
    assert world.rows() == [("one", None, "id-1-2")]

    world.answers()
    assert "not read yet: 0 sessions" in run(world, capsys)
    assert world.calls() == []


def test_the_readers_and_reports_accept_what_a_run_records(world, index, capsys):
    talk(index, "one")
    index.close()
    world.answers(answer(entry([found(2, "skipping the lint error")])))
    run(world, capsys)

    for argv in (["themes", "--run-id", "1"], ["render", "one"], ["analyzed", "one"]):
        assert rv.main(["--dest", str(world.root), *argv]) == 0, argv
        assert capsys.readouterr().out


def test_a_call_can_do_nothing_but_answer(world, index, capsys, monkeypatch):
    talk(index, "one")
    index.close()
    monkeypatch.setenv("CLAUDE_CODE_RETRY_WATCHDOG", "1")
    world.answers(answer(entry()))

    run(world, capsys)

    call = world.calls()[0]
    argv = call["argv"]
    for flag in ("--strict-mcp-config", "--safe-mode", "--disable-slash-commands",
                 "--no-session-persistence"):
        assert flag in argv
    assert argv[argv.index("--tools") + 1] == "" and argv[argv.index("--setting-sources") + 1] == ""
    assert call["files"] == []  # an empty folder: no project instructions
    assert call["env"]["DISABLE_PROMPT_CACHING"] == "1"
    assert "CLAUDE_CODE_RETRY_WATCHDOG" not in call["env"]


def test_only_the_users_own_finished_sessions_are_read(world, index, capsys):
    talk(index, "mine")
    talk(index, "worker", kind="subagent", parent="mine")
    talk(index, "scripted", kind="scripted")
    talk(index, "running", ended="2999-01-01T00:00:00Z")
    index.user(index.session("no-answer", ended_at="2026-06-02T00:00:00Z"), "hi")
    index.close()

    out = run(world, capsys, "--dry-run")
    assert "not read yet: 1 sessions" in out and "then one call that judges them" in out
    assert world.calls() == [] and world.rows() == []


def test_a_resumed_session_gives_only_its_new_part(world, index, capsys):
    s = talk(index, "one")
    index.conn.commit()
    world.answers(answer(entry([found(2, "skipping the lint error")], goal="the first goal")))
    run(world, capsys)
    go_on(index, s, "now add a test", "the test is flaky, ignoring it")
    index.close()
    world.answers(answer(entry([
        found(4, "the test is flaky", label="flaky-ignored"),
        found(2, "skipping the lint error"),  # from the part read before
        found(4, "skipping the lint error")], summary="and tested")))  # its quote is there

    out = run(world, capsys)

    prompt = world.calls()[0]["prompt"]
    assert "[4]" in prompt and "fix the bug in one" not in prompt
    assert "Messages up to [2] were read before" in prompt
    assert "the first goal" in prompt and "the lint error was skipped" in prompt
    assert "2 findings dropped" in out
    assert world.rows() == [("one", None, "id-1-2"), ("one", "id-1-2", "id-1-4")]
    # One report of the session has both parts; a run's own has what that run read.
    whole = rv.latest_analysis(world.store(), "claude", "one", None)[2]
    assert [f["ord"] for f in whole["went_badly"]] == [2, 4] and whole["summary"] == "and tested"
    second = rv.latest_analysis(world.store(), "claude", "one", 2)[2]
    assert [f["ord"] for f in second["went_badly"]] == [4]


def test_an_analysis_from_before_read_marks_counts_up_to_its_date(world, index, capsys):
    s = talk(index, "one")
    go_on(index, s, "now add a test", "done")
    index.conn.executemany("UPDATE messages SET ts = ? WHERE ord = ?", [
        (f"2026-06-0{ord_}T00:00:00.000Z", ord_) for ord_ in (1, 2, 3, 4)])
    index.close()
    conn = world.store()
    run_id = fi.start_run(conn, "transcript-analyze", "m", None, "{}")
    conn.execute("INSERT INTO session_analyses (run_id, harness, native_id, goal, outcome, summary,"
                 " body, created_at) VALUES (?, 'claude', 'one', 'g', 'completed', 's',"
                 " '{\"goal\": \"g\", \"summary\": \"s\", \"went_badly\": [{\"note\": \"old\"}]}',"
                 " '2026-06-02T12:00:00+00:00')", (run_id,))
    conn.commit()
    world.answers(answer(entry()))

    run(world, capsys)

    prompt = world.calls()[0]["prompt"]
    assert "now add a test" in prompt and "fix the bug in one" not in prompt
    whole = rv.latest_analysis(world.store(), "claude", "one", None)[2]
    assert whole["goal"] == "fix the bug" and whole["went_badly"] == [{"note": "old"}]


def test_messages_copied_from_the_session_it_continues_are_not_read_again(world, index, capsys):
    talk(index, "earlier")
    later = talk(index, "later", ended="2026-06-03T00:00:00Z", started_at="2026-06-02T12:00:00Z")
    index.conn.execute("UPDATE messages SET native_id = 'copied-' || ord, norm_key = 'k' || ord")
    go_on(index, later, "go on with it", "done")
    index.conn.execute("UPDATE messages SET norm_key = 'n' || ord WHERE ord > 2")
    index.close()
    world.answers(answer(entry(), entry(s="S2")))

    run(world, capsys)

    prompt = world.calls()[0]["prompt"]
    assert "go on with it" in prompt and "fix the bug in later" not in prompt
    assert "fix the bug in earlier" in prompt


def test_a_finding_without_its_quote_is_dropped_and_an_odd_one_is_cleaned(world, index, capsys):
    talk(index, "one")
    index.close()
    world.answers(answer(entry([
        found(2, "words nobody said"), found("2", "skipping the lint error"), "not an object",
        found(10**30, "skipping the lint error"),
        found(1, "skipping the lint error", category="made-up", severity="huge", subject=None)])))

    assert "4 findings dropped" in run(world, capsys)
    [kept] = rv.latest_analysis(world.store(), "claude", "one", None)[2]["went_badly"]
    assert (kept["ord"], kept["category"], kept["severity"], kept["subject"]) == (
        2, "other", "low", "agent")  # the quote is one message further on


def test_a_usage_limit_stops_the_run_and_the_next_one_goes_on(world, index, capsys, monkeypatch):
    monkeypatch.setattr(mn, "CALL_SESSIONS", 1)
    talk(index, "old", ended="2026-06-01T00:00:00Z")
    talk(index, "new", ended="2026-06-03T00:00:00Z")
    index.close()
    world.answers(answer(entry()), LIMIT)

    out = run(world, capsys, rc=1)

    assert "You've hit your weekly limit · resets Dec 29, 4am" in out
    assert "stopped: the usage limit is reached" in out
    assert "the same command goes on from there" in out
    assert [r[0] for r in world.rows()] == ["new"] and len(world.calls()) == 2  # no retry

    world.answers(answer(entry()))
    run(world, capsys)
    assert [r[0] for r in world.rows()] == ["new", "old"]


def days(index, n):
    """Sessions day1 to dayN, newest last, that ask for one call each."""
    for day in range(1, n + 1):
        talk(index, f"day{day}", ended=f"2026-06-0{day}T00:00:00Z")
    index.close()


def test_a_call_that_dies_says_why(world, index, capsys):
    days(index, 1)
    world.answers()  # the stand-in fails: it has no answer

    assert "call 1/1: nothing usable, $0.00 (so far $0.00): Traceback" in run(world, capsys, rc=1)
    assert world.rows() == []


def test_a_call_that_always_fails_does_not_hold_back_the_others(world, index, capsys, monkeypatch):
    monkeypatch.setattr(mn, "CALL_SESSIONS", 1)
    days(index, 3)
    world.answers(REFUSED, answer(entry()), answer(entry()))

    out = run(world, capsys, rc=1)

    assert "nothing usable, $0.30 (so far $0.30): API Error: refused" in out
    assert "stopped" not in out
    assert [r[0] for r in world.rows()] == ["day2", "day1"]


@pytest.mark.parametrize("bad", [REFUSED, answer(text="sorry, prose", cost=0.3)])
def test_two_calls_in_a_row_that_give_nothing_stop_the_run(world, index, capsys, monkeypatch, bad):
    monkeypatch.setattr(mn, "CALL_SESSIONS", 1)
    days(index, 6)
    world.answers(bad, answer(entry()), bad, bad, answer(entry()))

    assert "reading stopped: two calls in a row gave nothing usable" in run(world, capsys, rc=1)
    assert len(world.calls()) == 4 and [r[0] for r in world.rows()] == ["day5"]


@pytest.mark.parametrize("raw", [
    {"s": "S1"},
    {**entry(), "findings": {"0": found(2, "skipping the lint error")}},
    {**entry(), "goal": " "},
    {**entry(), "summary": None},
    entry([found(2, "words nobody said")]),
])
def test_an_entry_that_is_no_reading_leaves_its_session_unread(world, index, capsys, raw):
    days(index, 1)
    world.answers(answer(raw))

    assert "1 sessions got no usable answer and stay unread" in run(world, capsys, rc=1)
    assert world.rows() == []
    assert world.store().execute("SELECT count(*) FROM runs").fetchone() == (0,)


def test_a_session_indexed_again_during_the_call_keeps_its_findings(world, index, capsys,
                                                                    monkeypatch):
    s = talk(index, "one")
    talk(index, "gone", ended="2026-06-01T00:00:00Z")
    index.conn.execute("UPDATE messages SET text = 'you are skipping the lint error'"
                       " WHERE native_id = 'id-1-1'")  # gets the cited message's old number
    index.conn.commit()
    world.answers(answer(entry([found(2, "skipping the lint error")]), entry(s="S2")))
    ask = mn.ask

    def ingest_then_ask(*question):  # an ingest gives a changed session a new id, and may drop one
        index.conn.execute("PRAGMA foreign_keys = OFF")
        index.conn.execute("INSERT INTO messages (session_id, ord, native_id, on_main_path, role,"
                           " text) VALUES (999, 1, 'new-first', 1, 'system', 'now kept')")
        index.conn.execute("UPDATE messages SET session_id = 999, ord = ord + 1 WHERE session_id = ?",
                           (s,))
        index.conn.execute("UPDATE sessions SET id = 999 WHERE id = ?", (s,))
        index.conn.execute("DELETE FROM sessions WHERE native_id = 'gone'")
        index.conn.commit()
        return ask(*question)
    monkeypatch.setattr(mn, "ask", ingest_then_ask)

    out = run(world, capsys, rc=1)

    index.close()
    assert "dropped" not in out and "1 sessions got no usable answer" in out
    assert world.rows() == [("one", None, "id-1-2")]
    [kept] = rv.latest_analysis(world.store(), "claude", "one", None)[2]["went_badly"]
    assert (kept["ord"], kept["id"]) == (3, "id-1-2")


@pytest.mark.parametrize("change", ["read_to = read_to", "read_to = NULL"])  # NULL: an old row
def test_two_runs_at_once_count_a_finding_once(world, index, capsys, change):
    s = talk(index, "one")
    index.conn.commit()
    world.answers(answer(entry([found(2, "skipping the lint error")])))
    run(world, capsys)
    with world.store() as fconn:
        fconn.execute(f"UPDATE session_analyses SET {change}")
    index.conn.execute("UPDATE messages SET ts = '2026-06-02T00:00:00.000Z'")
    go_on(index, s, "now add a test", "the test is flaky, ignoring it")
    index.close()
    conn, args = rv.connect(world.root), mn.argparse.Namespace(limit=10, days="all",
                                                               allow_paid=False)
    both = [mn.unread(conn, world.store(), None) for _ in range(2)]  # planned before either read
    world.answers(*[answer(entry([found(4, "the test is flaky")]))] * 2)
    for pieces in both:
        mn.read(conn, world.store(), pieces, args, 10)

    whole = rv.latest_analysis(world.store(), "claude", "one", None)[2]
    assert [f["ord"] for f in whole["went_badly"]] == [2, 4]


def test_the_findings_stay_when_the_message_they_end_at_leaves_the_index(world, index, capsys):
    s = talk(index, "one")
    index.conn.commit()
    world.answers(answer(entry([found(2, "skipping the lint error")])))
    run(world, capsys)
    index.conn.execute("UPDATE messages SET ts = '2026-06-02T00:00:00.000Z'")
    index.conn.execute("DELETE FROM messages WHERE native_id = 'id-1-2'")
    go_on(index, s, "now add a test", "the test is flaky, ignoring it")
    index.close()
    world.answers(answer(entry([found(4, "the test is flaky")])))
    run(world, capsys)

    whole = rv.latest_analysis(world.store(), "claude", "one", None)[2]
    assert [f["ord"] for f in whole["went_badly"]] == [2, 4]


@pytest.mark.parametrize("odd", ["\u2028", "\u0085", "\ud83d"])
def test_odd_characters_in_an_answer_do_not_lose_it(world, index, capsys, odd):
    days(index, 1)
    world.answers(answer(text=json.dumps({"sessions": [entry(summary=f"a{odd}b")]},
                                         ensure_ascii=odd == "\ud83d")))

    run(world, capsys)
    assert world.store().execute("SELECT summary FROM session_analyses").fetchone()[0] == (
        "a?b" if odd == "\ud83d" else f"a{odd}b")


def test_a_quote_too_short_to_place_is_no_evidence(world, index, capsys):
    s = talk(index, "one", said="the build is fine")
    go_on(index, s, "no", "fixed")
    index.close()
    world.answers(answer(entry([found(2, "the"), found(3, "no"), found(2, "the build is")])))

    assert "1 findings dropped" in run(world, capsys)
    [first, second] = rv.latest_analysis(world.store(), "claude", "one", None)[2]["went_badly"]
    assert (first["quote"], second["quote"]) == ("no", "the build is")


@pytest.mark.parametrize("limit", ["nan", "0", "-1", "ten"])
def test_a_limit_that_is_no_limit_is_refused(world, capsys, limit):
    with pytest.raises(SystemExit) as exc:
        mn.main(["--limit", limit])
    assert exc.value.code == 2 and "--limit" in capsys.readouterr().err


@pytest.mark.parametrize("status, says", [
    ({**PLAN, "authMethod": "api_key", "apiKeySource": "ANTHROPIC_API_KEY"}, "ANTHROPIC_API_KEY"),
    ({"loggedIn": True, "authMethod": "oauth_token", "apiProvider": "firstParty"}, "oauth_token"),
    ({"loggedIn": True, "authMethod": "third_party", "apiProvider": "bedrock"}, "bedrock"),
])
def test_an_account_that_pays_per_token_needs_the_flag(world, index, capsys, status, says):
    talk(index, "one")
    index.close()
    world.login(status)

    out = run(world, capsys, rc=1)
    assert says in out and "--allow-paid" in out
    assert not (world.root / "uv.json").exists() and world.calls() == []

    world.answers(answer(entry()))
    run(world, capsys, "--allow-paid")
    assert len(world.rows()) == 1


def test_a_logged_out_claude_and_a_missing_one_are_refused(world, monkeypatch):
    world.login({"loggedIn": False})
    with pytest.raises(SystemExit, match="claude auth login"):
        mn.main([])
    monkeypatch.setenv("PATH", "")
    with pytest.raises(SystemExit, match="dispatch readers instead"):
        mn.main([])


def test_usage_credits_stop_the_run_after_the_call_that_used_them(world, index, capsys,
                                                                  monkeypatch):
    monkeypatch.setattr(mn, "CALL_SESSIONS", 1)
    talk(index, "old", ended="2026-06-01T00:00:00Z")
    talk(index, "new", ended="2026-06-03T00:00:00Z")
    index.close()
    world.answers(answer(entry(), credits=True), answer(entry()))

    assert "used paid usage credits" in run(world, capsys, rc=1)
    assert [r[0] for r in world.rows()] == ["new"] and len(world.calls()) == 1

    world.answers(answer(entry(), credits=True))
    run(world, capsys, "--allow-paid")
    assert len(world.rows()) == 2


def test_the_limit_leaves_the_oldest_sessions_for_the_next_run(world, index, capsys, monkeypatch):
    monkeypatch.setattr(mn, "DOLLARS_PER_CHAR", 0.01)
    monkeypatch.setattr(mn, "CALL_SESSIONS", 1)
    days(index, 3)
    [text] = {len(p.text) for p in mn.unread(rv.connect(world.root), world.store(), None)}
    limit = str(text * 0.01 * 2.5)
    world.answers(answer(entry(), cost=0.01), answer(entry(), cost=0.01))

    out = run(world, capsys, "--limit", limit)
    assert "not read yet: 3 sessions" in out and "this run: 2 sessions" in out
    assert "the rest waits for the next run" in out
    assert [r[0] for r in world.rows()] == ["day3", "day2"]


def test_a_run_that_costs_more_than_estimated_still_ends_at_the_limit(world, index, capsys,
                                                                      monkeypatch):
    monkeypatch.setattr(mn, "CALL_SESSIONS", 1)
    talk(index, "old", ended="2026-06-01T00:00:00Z")
    talk(index, "new", ended="2026-06-03T00:00:00Z")
    index.close()
    world.answers(answer(entry(), cost=5), answer(entry()))

    assert "the next call would pass the limit" in run(world, capsys, "--limit", "5")
    assert len(world.calls()) == 1


def test_an_answer_that_is_not_json_leaves_its_sessions_unread(world, index, capsys, monkeypatch):
    monkeypatch.setattr(mn, "CALL_SESSIONS", 2)
    days(index, 4)
    world.answers(answer(text="I could not read these."), answer(entry()))  # and S2 left out

    out = run(world, capsys, rc=1)
    assert "3 sessions got no usable answer and stay unread" in out
    assert [r[0] for r in world.rows()] == ["day2"]


def long_session(index):
    s = talk(index, "long")
    for n in range(3):
        go_on(index, s, f"step {n} " + "x" * 300, f"step {n} went wrong")
    index.close()


def test_a_long_session_is_read_in_parts_that_know_the_earlier_ones(world, index, capsys,
                                                                    monkeypatch):
    monkeypatch.setattr(mn, "CALL_CHARS", 700)
    long_session(index)
    parts = mn.unread(rv.connect(world.root), world.store(), None)
    assert len(parts) == 2 and max(parts[0].ids) == parts[1].after
    world.answers(answer(entry([found(4, "step 0 went wrong")], goal="the first goal")),
                  answer(entry([found(8, "step 2 went wrong")], summary="the whole story")))

    assert "read 1 sessions, 2 findings" in run(world, capsys)

    first, second = (call["prompt"] for call in world.calls())
    assert "step 2" not in first and "step 0" not in second.split("Recorded then")[0]
    assert "the first goal" in second
    assert world.rows() == [("long", None, "id-1-8")]
    whole = rv.latest_analysis(world.store(), "claude", "long", None)[2]
    assert [f["ord"] for f in whole["went_badly"]] == [4, 8]


def test_a_part_without_an_answer_holds_back_the_later_parts(world, index, capsys, monkeypatch):
    monkeypatch.setattr(mn, "CALL_CHARS", 700)
    long_session(index)
    world.answers(answer(text="no"), answer(entry()))

    run(world, capsys, rc=1)
    assert world.rows() == [] and len(world.calls()) == 1


def test_the_refresh_comes_first_and_its_refusal_stops_the_run(world, index, capsys):
    talk(index, "one")
    index.close()
    (world.root / "uv.rc").write_text("75")

    assert "the refresh did not finish" in run(world, capsys, rc=75)
    argv = json.loads((world.root / "uv.json").read_text())
    assert argv[:2] == ["run", "--script"] and Path(argv[2]).is_file()
    assert argv[3:] == ["refresh", "--dest", str(world.root)]
    assert world.calls() == []
