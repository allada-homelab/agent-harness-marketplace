"""What transcript-mine does after the reading: count, ask one judge, check it, write the report.
The whole command runs, with test_mine's stand-ins for `claude` and `uv`."""

import json

import pytest
from test_mine import LIMIT, REFUSED, answer, entry, found, run, talk, world  # noqa: F401
from test_review import index  # noqa: F401  the fixture

import mine as mn
import mine_report as mr
import review as rv

SAID = "skipping the lint error"


def change(*evidence, title="Run the linter in a hook", known=None, **more):
    return {"where": "ruff", "title": title, "problem": "The lint error is skipped.",
            "change": "Lint before each commit.", "evidence": list(evidence), "known": known, **more}


def judged(*changes, **more):
    return answer(text=json.dumps({"changes": list(changes)}), **more)


def read(*more, n=1):
    """The reader's answer for n sessions with one finding each."""
    return answer(*(entry([found(2, SAID, **dict(more))], s=f"S{i}") for i in range(1, n + 1)))


def failing(index, name, said="Exit code 2\nboom: no such table users", tool="Bash", **more):
    s = talk(index, name, **more)
    ord_ = index.call(s, tool, "{}", is_error=1, result=said)
    index.conn.commit()
    return ord_ + 1


def report(world):
    [path] = world.root.glob("work/run-*/report.md")
    return path.read_text()


def reports(world):
    return world.store().execute("SELECT count(*) FROM runs WHERE skill = ?",
                                 (mr.SKILL,)).fetchone()[0]


def table(world):
    return report(world).split("## Failures and hook messages that came back")[1]


def known(world, **item):
    path = world.root / "ledgers" / "ruff" / "ledger.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"target": "ruff", "items": [
        {"title": "The linter is skipped", "status": "shipped", "version": "1.2.0",
         "at": "2026-07-01T00:00:00+00:00", **item}]}))
    return ["--known", str(world.root / "ledgers")]


def test_one_command_reads_judges_and_writes_what_to_change(world, index, capsys):
    for day in (1, 2, 3):
        at = failing(index, f"day{day}", ended=f"2026-06-0{day}T00:00:00Z",
                     said=f"Exit code 2\nTraceback\nboom: no table users_{day} in /tmp/a{day}/b/c")
    index.close()
    world.answers(read(n=3), judged(change("F1", "F2", "T1"), cost=0.4))

    out = run(world, capsys)

    assert "then one call that judges them for the report, at most $" in out
    assert "judging 3 findings and 2 failures that came back, about $" in out
    assert "## 1. Run the linter in a hook" in out and "- **Where:** ruff" in out
    assert "- **Problem:** The lint error is skipped." in out
    assert "- **Change:** Lint before each commit." in out
    assert ("- **How often:** 3 sessions, 2026-06-01 to 2026-06-03; counted 3 times; 2 findings"
            " read; the user had to act in 2") in out
    assert "- **Sessions:** day1, day2, day3" in out
    assert "- **Example:** `expand day3 2`" in out
    assert "- 1 findings are in none of these changes" in out
    assert "- 1 lines of the table are in none of them" in out
    assert out.count("Judge: claude-sonnet-x, $0.40 at list price") == 1
    text = report(world)
    assert text.startswith("# What to change, 20")
    assert (f"| 3 | 3 | 2026-06-01 | 2026-06-03 | Bash: boom: no table users_3 in /tmp/a3/b/c |"
            f" `day3 {at}` |") in table(world)
    assert "users_3" not in out  # the table is for the file
    assert rv.main(["--dest", str(world.root), "expand", "day3", str(at)]) == 0
    assert "boom: no table users_3" in capsys.readouterr().out


def test_the_judge_gets_findings_and_the_table_and_nothing_else(world, index, capsys):
    for n in range(3):
        failing(index, f"s{n}")
    index.close()
    world.answers(read(n=3), judged(change("F1")))

    run(world, capsys)

    reader, judge = world.calls()
    own = {"sonnet": "opus", mn.SYSTEM: mr.SYSTEM}
    assert judge["argv"] == [own.get(arg, arg) for arg in reader["argv"]]  # as isolated
    assert judge["files"] == []
    assert "the user had to act | ruff | lint-skipped: the lint error was skipped" in judge["prompt"]
    assert "T1 | 3 sessions, 2026-06-02 | 3 | Bash: boom: no such table users" in judge["prompt"]
    assert "fix the bug in" not in judge["prompt"] and SAID not in judge["prompt"]


def test_what_the_judge_cannot_prove_is_dropped_and_counted(world, index, capsys):
    talk(index, "one")
    index.close()
    world.answers(read(), judged(
        change("F1", "F9", "T7", known="K3"), change("F8", title="made up"), change(title="bare"),
        change("F1", title=" "), "not an object", change("F1", problem=None, title="incomplete")))

    out = run(world, capsys)

    assert "## 1. Run the linter in a hook" in out and "## 2." not in out
    assert "made up" not in out and "bare" not in out
    assert "- 5 proposed changes were dropped" in out
    assert "- 4 ids that do not exist were cited and left out" in out


@pytest.mark.parametrize("bad", [
    REFUSED, answer(text="sorry, prose"), answer(text="{}"), judged(change("F9")),
    answer(text='{"changes": {"0": 1}}')])
def test_an_answer_the_judge_did_not_give_costs_no_finding(world, index, capsys, bad):
    talk(index, "one")
    index.close()
    world.answers(read(), bad)

    assert "no report: the judge gave nothing usable" in run(world, capsys, rc=1)
    assert reports(world) == 0 and not list(world.root.glob("work/*"))

    world.answers(judged(change("F1")))
    assert "## 1. Run the linter in a hook" in run(world, capsys)  # and nothing was read twice
    assert reports(world) == 1


def test_no_change_is_an_answer(world, index, capsys):
    talk(index, "one")
    index.close()
    world.answers(read(), judged())

    out = run(world, capsys)
    assert "Nothing to change." in out and "- 1 findings are in none of these changes" in out
    assert reports(world) == 1


def test_a_usage_limit_stops_before_or_at_the_judge(world, index, capsys, monkeypatch):
    monkeypatch.setattr(mn, "CALL_SESSIONS", 1)
    talk(index, "one")
    talk(index, "two")
    index.close()
    world.answers(read(), LIMIT)
    assert "stopped: the usage limit is reached" in run(world, capsys, rc=1)
    assert len(world.calls()) == 2  # none to judge the first one's finding

    world.answers(read(), LIMIT)
    out = run(world, capsys, rc=1)
    assert "no report" in out and "stopped: the usage limit is reached" in out
    assert reports(world) == 0


def test_calls_that_always_fail_do_not_hold_back_the_report(world, index, capsys, monkeypatch):
    monkeypatch.setattr(mn, "CALL_SESSIONS", 1)
    for day in (1, 2, 3):
        talk(index, f"day{day}", ended=f"2026-06-0{day}T00:00:00Z")
    index.close()
    world.answers(read(), REFUSED, REFUSED, judged(change("F1")))

    out = run(world, capsys, rc=1)
    assert "two calls in a row gave nothing usable" in out and "## 1. Run the linter" in out


def test_a_report_paid_from_credits_is_kept_and_said(world, index, capsys):
    talk(index, "one")
    index.close()
    world.answers(read(), judged(change("F1"), credits=True))

    out = run(world, capsys, rc=1)
    assert "## 1. Run the linter in a hook" in out and "used paid usage credits" in out
    assert reports(world) == 1


def test_the_next_report_has_what_is_new(world, index, capsys):
    for n in range(3):
        failing(index, f"s{n}")
    world.answers(read(n=3), judged(change("F1")))
    run(world, capsys)

    world.answers()
    assert "no report: nothing went wrong since the last one" in run(world, capsys)
    assert world.calls() == []

    failing(index, "later", ended="2026-06-09T00:00:00Z")  # before that report, indexed after it
    index.close()
    world.answers(answer(entry([found(2, SAID, note="again")])), judged(change("F1", "T1")))
    out = run(world, capsys)
    assert "judging 1 findings and 2 failures that came back" in out
    prompt = world.calls()[1]["prompt"]
    assert "lint-skipped: again" in prompt and "the lint error was skipped" not in prompt
    assert "T1 | 4 sessions" in prompt  # the older ones still count


def test_an_older_session_read_later_still_makes_a_problem_come_back(world, index, capsys):
    for n in (1, 2, 3):
        talk(index, f"day{n}", ended=f"2026-06-0{n}T00:00:00Z")
    index.close()
    world.answers(answer(*(entry([found(2, SAID)], s=f"S{i}") for i in (1, 2))),
                  judged(change("F1")))
    run(world, capsys, rc=1)  # no answer for day1

    world.answers(read(), judged(change("F1", "T1")))
    assert "judging 1 findings and 1 failures that came back" in run(world, capsys)
    assert "T1 | 3 sessions, 2026-06-01 to 2026-06-03 | 3 | readers named it: lint-skipped" in (
        world.calls()[1]["prompt"])


def test_the_table_counts_a_failure_once_per_session_of_the_users(world, index, capsys):
    s = "PreToolUse:Bash hook error: [guard --strict 3]: Blocked: use the wrapper"
    for n in range(3):
        failing(index, f"main{n}", said="Exit code 1\nusage text here\nerror: bad flag --x"
                                        "\nShell cwd was reset to /w")
        failing(index, f"worker{n}", said=s, kind="subagent", parent="main0" if n < 2 else "main1")
        failing(index, f"script{n}", said="Exit code 1\nonly scripts fail like this",
                kind="scripted")
        failing(index, f"quiet{n}", said="Exit code 124")
        index.system(index.session(f"hinted{n}", ended_at="2026-06-02T00:00:00Z"),
                     f"PostToolUse hook additional context: Take the lease {n} first")
    failing(index, "worker3", said=s, kind="subagent", parent="main2")
    for (session,) in index.conn.execute("SELECT id FROM sessions WHERE native_id IN"
                                         " ('main0', 'main1')").fetchall():  # one too few
        index.call(session, "Bash", "{}", is_error=1, result="error: only in two")
    index.close()
    world.answers(answer(*(entry(s=f"S{i}") for i in range(1, 7))), judged())

    run(world, capsys)

    rows = [line for line in table(world).splitlines() if line[:3].strip("| ").isdigit()]
    assert sorted(row.split(" | ")[4] for row in rows) == [
        "Bash: error: bad flag --x", "hook: Blocked: use the wrapper",
        "hook: Take the lease 2 first"]
    assert [row for row in rows if row.startswith("| 3 | 4 |") and "Blocked" in row]


def test_a_continued_session_and_a_second_copy_count_once(world, index):
    first = talk(index, "first")
    index.call(first, "Bash", "{}", is_error=1, result="error: bad flag --x")
    again = talk(index, "again", ended="2026-06-03T00:00:00Z", started_at="2026-06-02T12:00:00Z")
    index.call(again, "Bash", "{}", is_error=1, result="error: bad flag --x")
    index.conn.execute("UPDATE messages SET native_id = 'copied-' || ord, norm_key = 'k' || ord")
    index.call(again, "Bash", "{}", is_error=1, result="error: bad flag --x")
    talk(index, "other")
    failing(index, "copy", said="error: bad flag --x")
    index.conn.execute("UPDATE sessions SET native_id = 'other' WHERE native_id = 'copy'")
    index.close()

    [line] = mr.failures(rv.connect(world.root), None)  # and no row of the second "other"
    assert [event[1:] for event in line.events] == [("first", "first", 4), ("first", "again", 6)]


def test_the_example_of_a_session_with_two_logs_opens(world, index, capsys):
    for n in range(4):
        failing(index, f"s{n}", ended=f"2026-06-0{n + 1}T00:00:00Z")
    index.conn.execute("UPDATE sessions SET native_id = 's2' WHERE native_id = 's3'")
    index.close()
    world.answers(answer(*(entry(s=f"S{i}") for i in range(1, 5))), judged(change("T1")))

    out = run(world, capsys)
    assert f"--dest {world.root} expand`." in out and "- **Example:** `expand 3 4`" in out
    assert rv.main(["--dest", str(world.root), "expand", "3", "4"]) == 0
    assert "no such table users" in capsys.readouterr().out


@pytest.mark.parametrize("status", [
    "[exit code: 1]", "Command exited with code 1",
    "[output truncated; full output: /tmp/a/b.log]\n[exit code: 1]",
    "[Showing lines 9-12 of 12. Full output: /tmp/a/b.log]\n\nCommand exited with code 1"])
def test_dsh_and_pi_name_the_exit_code_last(world, index, status):
    for n, body in enumerate(["", "", "", "building the target\nerror: bad flag --x\n\n"]):
        failing(index, f"s{n}", said=body + status, tool="bash")
    index.close()

    [line] = mr.failures(rv.connect(world.root), None)  # and none for the silent ones
    assert line.text == "bash: error: bad flag --x"


def test_a_script_and_its_workers_are_not_the_users(world, index):
    talk(index, "script", kind="scripted")
    failing(index, "worker", kind="subagent", parent="script")
    index.close()
    assert mr.failures(rv.connect(world.root), None) == []


def test_the_window_holds_for_all_but_what_was_read_here_and_not_reported(world, index, capsys):
    for n in range(3):
        failing(index, f"s{n}")
    index.close()
    world.answers(read(n=3), LIMIT)
    run(world, capsys, rc=1)
    with world.store() as fconn:  # one that another skill read
        fconn.execute("INSERT INTO runs (skill, model, started_at, args)"
                      " VALUES ('transcript-analyze', 'm', 'now', '{}')")
        fconn.execute("UPDATE session_analyses SET run_id = 2 WHERE native_id = 's0'")

    world.answers(judged(change("F1")))  # days later they are older than the window
    assert "judging 2 findings and 0 failures" in run(world, capsys, "--days", "30")


def test_a_problem_the_readers_named_in_several_sessions_is_a_finding(world, index, capsys):
    for n in range(3):
        talk(index, f"s{n}")
    index.close()
    world.answers(read(n=3), judged(change("F1", "T1")))

    out = run(world, capsys)
    assert "T1 | 3 sessions, 2026-06-02 | 3 | readers named it: lint-skipped" in (
        world.calls()[1]["prompt"])
    assert "- **How often:** 3 sessions, 2026-06-02; 3 findings read; the user" in out


@pytest.mark.parametrize("item, heading, says, in_table", [
    ({}, "## Already fixed", "fixed in 1.2.0 on 2026-07-01; last seen 2026-06-02", False),
    ({"at": "2026-06-02"}, "## Already fixed", "fixed in 1.2.0 on 2026-06-02", False),
    ({"at": "2026-05-01T00:00:00+00:00"}, "## 1.", "came back after that in 3 sessions", True),
    ({"at": None}, "## 1.", "Already known (shipped): The linter is skipped", True),
    ({"status": "approved"}, "## 1.", "Already known (approved): The linter is skipped", True),
    ({"status": "dropped", "why": "too slow"}, "## Decided against", "dropped: too slow", True),
])
def test_a_known_problem_is_judged_by_its_date(world, index, capsys, item, heading, says, in_table):
    for n in range(3):
        failing(index, f"s{n}")
    index.close()
    world.answers(read(n=3), judged(change("F1", "F2", "F3", "T1", known="K1")))

    out = run(world, capsys, *known(world, **item))

    assert "K1 | " + item.get("status", "shipped") + " | ruff | The linter is skipped" in (
        world.calls()[1]["prompt"])
    section = out.split(heading)[1].split("\n## ")[0]
    assert "Run the linter in a hook" in section and says in section
    assert ("no such table users" in table(world)) is in_table
    assert ("Left out, as already fixed: 1." in table(world)) is not in_table


def test_a_failure_with_one_cause_left_stays_in_the_table(world, index, capsys):
    for n in range(3):
        failing(index, f"s{n}")
    index.close()
    world.answers(read(n=3), judged(change("T1", known="K1"), change("F1", "T1", title="more")))

    out = run(world, capsys, *known(world))
    assert "## 1. more" in out and "## Already fixed" in out
    assert "no such table users" in table(world)


@pytest.mark.parametrize("text", ["", "[1]", '{"items": []}'])
def test_known_problems_that_are_none_stop_the_run_before_it_spends(world, capsys, text):
    path = world.root / "known.json"
    path.write_text(text)
    with pytest.raises(SystemExit, match="known problems in"):
        run(world, capsys, "--known", str(path))
    assert not (world.root / "uv.json").exists()


def test_the_judge_stays_inside_the_limit(world, index, capsys):
    talk(index, "one")
    index.close()
    world.answers(answer(entry([found(2, SAID)]), cost=10))

    assert "no report yet: the judge would pass the limit" in run(world, capsys, rc=1)
    assert len(world.calls()) == 1 and reports(world) == 0


def test_a_limit_that_leaves_nothing_to_read_with_is_refused(world, capsys):
    with pytest.raises(SystemExit) as exc:
        run(world, capsys, "--limit", str(mr.JUDGE_DOLLARS))
    assert exc.value.code == 2 and "--limit must be above" in capsys.readouterr().err


def test_findings_that_do_not_fit_are_the_least_severe_and_are_counted(world, index, capsys,
                                                                       monkeypatch):
    talk(index, "one")
    index.close()
    marks = [("low", False), ("high", False), ("low", True), ("medium", False)]
    world.answers(answer(entry([found(2, SAID, severity=severity, user_acted=acted, note=f"n{i}")
                                for i, (severity, acted) in enumerate(marks)])),
                  judged(change("F1")))
    monkeypatch.setattr(mr, "JUDGE_CHARS", len(mr.question({}, {}, {})) + 230)

    out = run(world, capsys)

    sent = [line for line in world.calls()[1]["prompt"].splitlines() if "lint-skipped: n" in line]
    assert [line[-2:] for line in sent] == ["n2", "n1"]  # what the user had to act on, then high
    assert "- 2 findings did not fit the judge's call, the least severe ones" in out


def test_the_report_says_what_was_not_read(world, index, capsys, monkeypatch):
    monkeypatch.setattr(mn, "CALL_SESSIONS", 1)
    for day in (1, 2, 3):
        talk(index, f"day{day}", ended=f"2026-06-0{day}T00:00:00Z")
    index.close()
    world.answers(answer(entry([found(2, SAID)])), answer(text="prose"), judged(change("F1")))
    monkeypatch.setattr(mn, "affordable", lambda pieces, limit: pieces[:2])

    out = run(world, capsys, rc=1)

    assert "- 1 sessions, " in out and "wait for the next run" in out
    assert "- 1 sessions got no usable answer and stay unread" in out


def test_control_characters_do_not_reach_the_terminal(world, index, capsys):
    talk(index, "one")
    index.close()
    broken = answer(text="API Error: \x1b]0;title\u0007", is_error=True)
    world.answers(broken)
    assert "API Error: ]0;title" in (first := run(world, capsys, rc=1)) and "\x1b" not in first
    world.answers(read(), broken)
    assert "API Error: ]0;title" in (second := run(world, capsys, rc=1)) and "\x1b" not in second
    world.answers(judged(change("F1", title="a\x1b[31mb\u2028c\u0007d")))

    out = run(world, capsys)
    assert "## 1. a[31mb cd" in out and "\x1b" not in out + report(world)
