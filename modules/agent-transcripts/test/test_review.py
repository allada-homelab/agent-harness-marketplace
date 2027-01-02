import json
import re
import sqlite3
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

MODULE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(MODULE / "skills/transcript-ingest"))
sys.path.insert(0, str(MODULE / "skills/transcript-sweep"))
sys.path.insert(0, str(MODULE / "skills/transcript-review"))
sys.path.insert(0, str(MODULE / "skills/transcript-analyze"))
import corpus as cp  # noqa: E402
import findings as fi  # noqa: E402
import review as rv  # noqa: E402
import signals as sg  # noqa: E402
import transcripts as tr  # noqa: E402


class Index:
    """A synthetic index on the real schema, so schema drift fails these tests."""

    def __init__(self, root: Path):
        self.conn = sqlite3.connect(root / "transcripts.db")
        self.conn.executescript(tr.SCHEMA)
        self.conn.execute(
            "INSERT INTO files (id, harness, relpath, size, mtime, parser_version,"
            " status, parsed_at) VALUES (1, 'claude', 'a.jsonl', 1, 1, ?, 'ok', 'now')",
            (tr.PARSER_VERSION,),
        )
        self.root = root
        self.ords: dict[int, int] = {}

    def session(self, native_id, harness="claude", started_at="2026-06-01T00:00:00Z",
                kind="main", project_key="w", parent=None, ended_at=None, call_id=None):
        cur = self.conn.execute(
            "INSERT INTO sessions (harness, native_id, file_id, cwd, project_key, kind,"
            " parent_native_id, started_at, ended_at, parent_call_id, model)"
            " VALUES (?, ?, 1, '/w', ?, ?, ?, ?, ?, ?, 'test-model')",
            (harness, native_id, project_key, kind, parent, started_at, ended_at, call_id),
        )
        self.ords[cur.lastrowid] = 0
        return cur.lastrowid

    def _message(self, session_id, role, text):
        self.ords[session_id] += 1
        cur = self.conn.execute(
            "INSERT INTO messages (session_id, ord, native_id, on_main_path, role, text)"
            " VALUES (?, ?, ?, 1, ?, ?)",
            (session_id, self.ords[session_id], f"id-{session_id}-{self.ords[session_id]}", role,
             text),
        )
        return cur.lastrowid, self.ords[session_id]

    def user(self, session_id, text):
        return self._message(session_id, "user", text)[1]

    def assistant(self, session_id, text):
        return self._message(session_id, "assistant", text)[1]

    def system(self, session_id, text):
        return self._message(session_id, "system", text)[1]

    def call(self, session_id, name, arguments, is_error=0, result="", text=""):
        message_id, ord_ = self._message(session_id, "assistant", text)
        result_id, _ = self._message(session_id, "tool_result", result)
        self.conn.execute(
            "INSERT INTO tool_calls (message_id, call_id, name, arguments,"
            " result_message_id, is_error) VALUES (?, ?, ?, ?, ?, ?)",
            (message_id, f"c{message_id}", name, arguments, result_id, is_error),
        )
        return ord_

    def close(self):
        if self.conn is not None:
            with self.conn:
                tr._update_signals(self.conn)  # what ingest does after inserting sessions
            self.conn.close()
            self.conn = None


@pytest.fixture
def index(tmp_path):
    ix = Index(tmp_path)
    yield ix
    ix.close()


@pytest.fixture
def store(tmp_path):
    conn = fi.open_findings(tmp_path)
    run_id = fi.start_run(conn, "transcript-sweep", None, None, "{}")
    yield conn, run_id
    conn.commit()
    conn.close()


def sweep_flag(store, harness, native_id, kind="tool_error", severity="issue", count=1,
               evidence=None):
    conn, run_id = store
    conn.execute(
        "INSERT INTO sweep_flags (run_id, harness, native_id, kind, severity, count, detail,"
        " evidence) VALUES (?, ?, ?, ?, ?, ?, '{}', ?)",
        (run_id, harness, native_id, kind, severity, count,
         json.dumps(evidence or [])),
    )
    conn.commit()


def queue(tmp_path, capsys, *extra):
    assert rv.main(["--dest", str(tmp_path), "queue", "--json", *extra]) == 0
    out = capsys.readouterr().out.splitlines()
    return [json.loads(line) for line in out if line.strip()]


def view(tmp_path, capsys, session, *extra):
    assert rv.main(["--dest", str(tmp_path), "view", session, *extra]) == 0
    return capsys.readouterr().out


def verdict(**overrides):
    """A complete verdict: every category answered, negative unless overridden."""
    findings = []
    for category in rv.CATEGORIES:
        entry = {"category": category, "present": 0, "confidence": "low",
                 "evidence_ord": None, "quote": None, "note": ""}
        entry.update(overrides.get(category, {}))
        findings.append(entry)
    return {"findings": findings}


def record(tmp_path, session, payload, *extra, run_id=None):
    path = tmp_path / "verdict.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    argv = ["--dest", str(tmp_path), "record", session, "--file", str(path), *extra]
    if run_id is not None:
        argv += ["--run-id", str(run_id)]
    return rv.main(argv)


# ---------------------------------------------------------------------- queue


def test_queue_fires_on_issue_threshold(index, store, tmp_path, capsys):
    hot = index.session("hot")
    index.call(hot, "Bash", '{"command": "x"}', is_error=1, result="boom")
    cool = index.session("cool")
    index.call(cool, "Bash", '{"command": "y"}', result="fine")
    index.close()
    sweep_flag(store, "claude", "hot", count=9)
    sweep_flag(store, "claude", "cool", count=2)

    rows = queue(tmp_path, capsys, "--sample", "0")
    assert [r["native_id"] for r in rows] == ["hot"]
    assert "issues=9" in rows[0]["why"]
    assert rows[0]["messages"] == 2
    assert queue(tmp_path, capsys, "--sample", "0", "--issue-threshold", "20") == []


def test_queue_fires_when_the_last_message_is_the_user(index, store, tmp_path, capsys):
    hanging = index.session("hanging")
    index.user(hanging, "please fix the build")
    answered = index.session("answered")
    index.user(answered, "please fix the build")
    index.assistant(answered, "done")
    index.close()

    rows = queue(tmp_path, capsys, "--sample", "0")
    assert [r["native_id"] for r in rows] == ["hanging"]
    assert rows[0]["why"] == "ends-on-user"


def test_queue_ignores_a_trailing_injected_block(index, store, tmp_path, capsys):
    injected = index.session("injected")
    index.user(injected, "fix the build")
    index.assistant(injected, "done")
    index.user(injected, "<system-reminder>\nbackground task finished\n</system-reminder>")
    hanging = index.session("hanging")
    index.user(hanging, "fix the build")
    index.close()

    rows = queue(tmp_path, capsys, "--sample", "0")
    assert [r["native_id"] for r in rows] == ["hanging"]


def test_queue_fires_on_a_short_correction_under_boilerplate(index, store, tmp_path, capsys):
    s = index.session("corrected")
    index.user(s, "<system-reminder>\nsome injected thing\n</system-reminder>\nno, stop doing that")
    index.assistant(s, "sorry")
    long_one = index.session("long")
    index.user(long_one, "do not stop until it is done. " + "context " * 100)
    index.assistant(long_one, "ok")
    index.close()

    rows = queue(tmp_path, capsys, "--sample", "0")
    assert [r["native_id"] for r in rows] == ["corrected"]
    assert rows[0]["why"] == "correction"
    assert rows[0]["correction"] == "no, stop doing that"


def test_queue_sample_is_deterministic_and_seeded(index, store, tmp_path, capsys):
    for n in range(40):
        s = index.session("s%02d" % n)
        index.assistant(s, "hello")
    index.close()

    first = {r["native_id"] for r in queue(tmp_path, capsys, "--sample", "0.25", "--seed", "7")}
    again = {r["native_id"] for r in queue(tmp_path, capsys, "--sample", "0.25", "--seed", "7")}
    other = {r["native_id"] for r in queue(tmp_path, capsys, "--sample", "0.25", "--seed", "8")}
    assert first == again
    assert 0 < len(first) < 40
    assert first != other
    assert all(r["why"] == "sample" for r in queue(tmp_path, capsys, "--sample", "1.0"))


def test_queue_unreviewed_excludes_recorded_sessions(index, store, tmp_path, capsys):
    for name in ("done", "todo"):
        s = index.session(name)
        index.user(s, "look at this")
    index.close()
    conn, run_id = store
    conn.execute(
        "INSERT INTO review_flags (run_id, harness, native_id, category, present, confidence,"
        " created_at) VALUES (?, 'claude', 'done', 'tool_misuse', 0, 'low', 'now')",
        (run_id,),
    )
    conn.commit()

    assert {r["native_id"] for r in queue(tmp_path, capsys, "--sample", "0")} == {"done", "todo"}
    assert [r["native_id"] for r in queue(tmp_path, capsys, "--sample", "0", "--unreviewed")] == [
        "todo"
    ]


def test_queue_skips_subagent_sessions(index, store, tmp_path, capsys):
    main = index.session("main1")
    index.user(main, "no, wrong")
    sub = index.session("sub1", kind="subagent")
    index.user(sub, "no, wrong")
    index.close()

    rows = queue(tmp_path, capsys, "--sample", "0")
    assert [r["native_id"] for r in rows] == ["main1"]


def test_queue_warns_and_keeps_going_without_a_findings_store(index, tmp_path, capsys):
    s = index.session("lonely")
    index.user(s, "no, wrong")
    index.close()

    assert rv.main(["--dest", str(tmp_path), "queue", "--json", "--sample", "0"]) == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out)["native_id"] == "lonely"
    assert "no findings.db" in captured.err


# The queue before session_signals, kept verbatim as the oracle the stored signals must match.
def message_scan_queue(conn, dest, *, threshold, sample, seed, harnesses, since, unreviewed):
    where, params = ["s.kind = 'main'"], []
    if since:
        where.append("s.started_at >= ?")
        params.append(since)
    if harnesses:
        where.append("s.harness IN (%s)" % ",".join("?" for _ in harnesses))
        params += list(harnesses)
    clause = " AND ".join(where)

    sessions = conn.execute(
        f"SELECT s.id, s.harness, s.native_id, s.started_at FROM sessions s WHERE {clause}"
        " ORDER BY s.id",
        params,
    ).fetchall()
    by_id = {row[0]: row for row in sessions}
    if not by_id:
        return []

    counts = dict(conn.execute(
        f"SELECT m.session_id, count(*) FROM messages m JOIN sessions s ON s.id = m.session_id"
        f" WHERE {clause} GROUP BY m.session_id",
        params,
    ).fetchall())

    # "ends on the user" means the user said something last, not that the harness appended a
    # system-reminder to the session; strip first and require a non-empty remainder.
    ends_on_user: set[int] = set()
    for session_id, role, text in conn.execute(
        f"SELECT m.session_id, m.role, m.text FROM messages m"
        f" JOIN sessions s ON s.id = m.session_id"
        f" JOIN (SELECT session_id, max(ord) AS mo FROM messages GROUP BY session_id) x"
        f"   ON x.session_id = m.session_id AND x.mo = m.ord"
        f" WHERE {clause}",
        params,
    ):
        if role == "user" and sg.human_text(text or "", by_id[session_id][1]):
            ends_on_user.add(session_id)

    # Short user turns only: a correction is a sentence, not a briefing. The length bound
    # keeps this from pulling whole transcripts into memory; boilerplate is stripped first
    # because a two-word correction can arrive glued to a 4 KB system-reminder.
    corrections: dict[int, str] = {}
    for session_id, text in conn.execute(
        f"SELECT m.session_id, m.text FROM messages m JOIN sessions s ON s.id = m.session_id"
        f" WHERE {clause} AND m.role = 'user' AND length(m.text) <= 8000",
        params,
    ):
        if session_id in corrections:
            continue
        clean = sg.human_text(text or "", by_id[session_id][1])
        if clean and len(clean) < sg.SHORT_USER and sg.CORRECTION_RE.search(clean):
            corrections[session_id] = rv.one_line(clean, 60)

    issues: Counter = Counter()
    reviewed: set[tuple[str, str]] = set()
    fdb = rv.findings_path(dest)
    if fdb.exists():
        fconn = sqlite3.connect(f"file:{fdb}?mode=ro", uri=True)
        try:
            for harness, native_id, total in fconn.execute(
                "SELECT harness, native_id, sum(count) FROM sweep_flags"
                " WHERE severity = 'issue' GROUP BY harness, native_id"
            ):
                issues[(harness, native_id)] = total or 0
            reviewed = {
                (h, n) for h, n in fconn.execute(
                    "SELECT DISTINCT harness, native_id FROM review_flags"
                )
            }
        finally:
            fconn.close()
    else:
        print(
            f"warning: no findings.db at {fdb}; run the transcript-sweep skill first — "
            "the issue-count criterion is skipped",
            file=sys.stderr,
        )

    out = []
    for session_id, harness, native_id, started_at in sessions:
        if unreviewed and (harness, native_id) in reviewed:
            continue
        why, detail = [], {}
        issue_count = issues.get((harness, native_id), 0)
        if issue_count > threshold:
            why.append(f"issues={issue_count}")
        if session_id in ends_on_user:
            why.append("ends-on-user")
        if session_id in corrections:
            why.append("correction")
            detail["correction"] = corrections[session_id]
        if not why and rv.sampled(seed, harness, native_id, sample):
            why.append("sample")
        if not why:
            continue
        out.append({
            "harness": harness,
            "native_id": native_id,
            "started_at": started_at,
            "messages": counts.get(session_id, 0),
            "issues": issue_count,
            "why": ",".join(why),
            **detail,
        })
    out.sort(key=lambda r: (-r["issues"], r["started_at"] or "", r["native_id"]))
    return out


@pytest.fixture
def mixed_index(index, store):
    """One session per queue rule and per edge the stored signals must reproduce."""
    hot = index.session("hot")
    index.call(hot, "Bash", '{"command": "x"}', is_error=1, result="boom")
    index.user(index.session("ends"), "please fix the build")
    reminder = index.session("reminder")
    index.user(reminder, "fix it")
    index.user(reminder, "<system-reminder>\nbackground task finished\n</system-reminder>")
    corrected = index.session("corrected", started_at="2026-07-01T00:00:00Z")
    index.user(corrected, "<system-reminder>\nx\n</system-reminder>\nno, stop doing that")
    index.user(corrected, "that is wrong again")  # only the first correction is shown
    index.assistant(corrected, "sorry")
    buried = index.session("buried")  # a correction past the 8000-char bound is not read
    index.user(buried, "<system-reminder>" + "x" * 9000 + "</system-reminder>\nstop")
    index.assistant(buried, "ok")
    briefing = index.session("briefing")
    index.user(briefing, "do not stop until it is done. " + "context " * 100)
    index.assistant(briefing, "ok")
    dsh = index.session("dsh1", harness="dsh", started_at="2026-07-02T00:00:00Z")
    index.user(dsh, "Current runtime context.\nyou are in /w")
    pi = index.session("pi1", harness="pi")
    index.user(pi, "no, use the other file")
    index.user(index.session("sub", kind="subagent"), "no, wrong")
    index.session("empty")
    for n in range(12):
        index.assistant(index.session("s%02d" % n), "hello")
    index.close()
    sweep_flag(store, "claude", "hot", count=3)
    sweep_flag(store, "pi", "pi1", count=1)
    sweep_flag(store, "claude", "ends", kind="long_result", severity="potential", count=7)
    conn, run_id = store
    conn.execute(
        "INSERT INTO review_flags (run_id, harness, native_id, category, present, confidence,"
        " created_at) VALUES (?, 'claude', 'ends', 'tool_misuse', 0, 'low', 'now')",
        (run_id,),
    )
    conn.commit()
    return index.root


QUEUE_OPTIONS = {
    "defaults": {},
    "sampled": {"sample": 0.5, "seed": 3},
    "everything": {"sample": 1.0},
    "threshold": {"threshold": 2},
    "harness": {"harnesses": ["dsh", "pi"]},
    "since": {"since": "2026-06-15T00:00:00Z"},
    "unreviewed": {"unreviewed": True},
}


@pytest.mark.parametrize("options", QUEUE_OPTIONS.values(), ids=QUEUE_OPTIONS.keys())
def test_queue_from_stored_signals_matches_the_message_scan(mixed_index, options):
    kw = {"threshold": 0, "sample": 0.0, "seed": 0, "harnesses": None, "since": None,
          "unreviewed": False, **options}
    conn = rv.connect(mixed_index)
    try:
        expected = message_scan_queue(conn, mixed_index, **kw)
        assert expected  # every option set selects something, so the comparison is real
        assert rv.queue_candidates(conn, mixed_index, **kw) == expected
    finally:
        conn.close()


def test_queue_refuses_an_index_whose_signals_are_another_version(index, tmp_path):
    index.user(index.session("s"), "no, wrong")
    index.close()
    conn = sqlite3.connect(tmp_path / "transcripts.db")
    with conn:
        conn.execute("UPDATE session_signals SET signals_version = ?", (sg.SIGNALS_VERSION - 1,))
    conn.close()

    with pytest.raises(SystemExit, match="run the transcript-ingest skill"):
        rv.main(["--dest", str(tmp_path), "queue"])


def test_queue_refuses_an_index_built_before_session_signals(index, tmp_path):
    index.close()
    conn = sqlite3.connect(tmp_path / "transcripts.db")
    conn.execute("DROP TABLE session_signals")
    conn.close()

    with pytest.raises(SystemExit, match="run the transcript-ingest skill"):
        rv.main(["--dest", str(tmp_path), "queue"])


# ----------------------------------------------------------------------- view


def test_human_text_keeps_a_slash_command_as_name_and_args():
    turn = ("<command-message>review is running…</command-message>\n"
            "<command-name>/review</command-name>\n<command-args>PR 12</command-args>")
    assert sg.human_text(turn, "claude") == "/review PR 12"


def test_human_text_keeps_a_shell_command_the_user_ran():
    assert sg.human_text("<bash-input>aws sso login</bash-input>", "claude") == "aws sso login"


def test_view_strips_boilerplate_and_keeps_the_human_text(index, store, tmp_path, capsys):
    s = index.session("v1")
    index.user(s, "<system-reminder>\nnoise the harness injected\n</system-reminder>\nwhy is CI red?")
    index.assistant(s, "looking")
    index.close()
    sweep_flag(store, "claude", "v1", kind="tool_error", count=3)

    out = view(tmp_path, capsys, "v1")
    assert "why is CI red?" in out
    assert "noise the harness injected" not in out
    assert "[stripped: system-reminder]" in out
    assert "[1] USER" in out and "[2] ASSISTANT looking" in out
    assert "tool_error=3(issue)" in out
    assert "1 stripped blocks" in out


def test_view_strips_the_dsh_and_claude_shapes(index, tmp_path):
    claude = (
        "<task-notification>\n<task-id>x</task-id>\n</task-notification>\n"
        "Stop hook feedback:\nrun the wiki loop"
    )
    clean, n = rv.strip_boilerplate(claude, "claude")
    assert n == 2 and "wiki loop" not in clean and "task-id" not in clean

    dsh = "Current runtime context. This snapshot supersedes earlier runtime-context snapshots."
    clean, n = rv.strip_boilerplate(dsh, "dsh")
    assert n == 1 and clean.strip() == "[stripped: runtime-context]"
    # scoped: a dsh-only shape is left alone on claude
    assert rv.strip_boilerplate(dsh, "claude")[1] == 0


def test_view_collapses_repeated_calls_and_marks_errors(index, tmp_path, capsys):
    s = index.session("v2")
    index.user(s, "retry it")
    for _ in range(4):
        index.call(s, "Bash", '{"command": "flaky"}', is_error=1, result="boom")
    index.call(s, "Read", '{"path": "notes"}', result="fine")
    index.close()

    out = view(tmp_path, capsys, "v2")
    assert out.count("CALL Bash") == 1
    assert "×4" in out
    assert "ERR ×4" in out
    assert "CALL Read" in out and "RESULT fine" in out


def test_view_does_not_collapse_calls_whose_results_differ(index, tmp_path, capsys):
    s = index.session("v2b")
    index.user(s, "try the socket")
    for result in ("connection refused", "connection refused", "no route to host"):
        index.call(s, "Bash", '{"command": "curl svc"}', is_error=1, result=result)
    index.close()

    out = view(tmp_path, capsys, "v2b")
    assert "×3" not in out          # the third call failed differently
    assert "×2" in out              # the two identical ones still fold
    assert out.count("CALL Bash") == 2
    assert "no route to host" in out


def test_view_caps_a_pasted_log_and_indents_its_lines(index, tmp_path, capsys):
    s = index.session("v4")
    paste = "\n".join("line %d of the paste" % i for i in range(600))
    index.user(s, "here is the log:\n" + paste)
    index.assistant(s, "read it")
    index.close()

    out = view(tmp_path, capsys, "v4", "--budget", "4000")
    body = out.split("\n\n")[1]
    assert len(body) < 4000                      # --budget is a bound now, not a suggestion
    assert "[1] USER here is the log:" in out    # the opening ask is still whole
    assert "\n    line 0 of the paste" in out    # continuation lines are indented
    assert "…[+" in out                          # and the cut is announced
    assert "line 599 of the paste" not in out


def test_view_keeps_a_window_around_the_sweep_evidence(index, store, tmp_path, capsys):
    s = index.session("v5")
    index.user(s, "run the suite")
    for i in range(80):
        index.call(s, "Read", '{"path": "p%d"}' % i, result="head %d" % i)
    bad = index.call(s, "Bash", '{"command": "pytest -q"}', is_error=1,
                     result="ImportError: no module named acme")
    for i in range(80):
        index.call(s, "Read", '{"path": "q%d"}' % i, result="tail %d" % i)
    index.assistant(s, "LAST line of the session")
    (message_id,) = index.conn.execute(
        "SELECT id FROM messages WHERE session_id = ? AND ord = ?", (s, bad)
    ).fetchone()
    index.close()
    sweep_flag(store, "claude", "v5", kind="tool_error", count=1,
               evidence=[{"message_id": message_id, "name": "Bash", "snippet": "ImportError"}])

    out = view(tmp_path, capsys, "v5", "--budget", "2000")
    assert "ImportError: no module named acme" in out   # the flagged error is visible
    assert "[%d] CALL Bash" % bad in out
    assert "anchors (review evidence" in out and str(bad) in out.split("\n\n")[0]
    assert "elided" in out
    assert len(out.split("\n\n")[1]) < 2400


def test_view_budget_elides_the_middle_and_keeps_the_first_user_message(index, tmp_path, capsys):
    s = index.session("v3")
    index.user(s, "FIRST: " + "the opening ask " * 20)
    for i in range(60):
        index.call(s, "Read", '{"path": "p%d"}' % i, result="body %d" % i)
    index.assistant(s, "LAST line of the session")
    index.close()

    out = view(tmp_path, capsys, "v3", "--budget", "1200")
    assert "FIRST: the opening ask" in out
    assert "elided" in out
    assert "LAST line of the session" in out
    body = out.split("\n\n")[1]
    assert len(body) < 1500


@pytest.mark.parametrize("tool", ["SubagentHandback", "StructuredOutput"])
def test_view_renders_the_final_report_in_full(index, tmp_path, capsys, tool):
    s = index.session("v6")
    index.user(s, "audit the leftover ids")
    index.call(s, "Read", '{"path": "' + "x" * 200 + '"}', result="ok")
    report = "Four ids remain: " + " ".join("id%d is expected because reason %d." % (i, i)
                                             for i in range(20)) + " END-OF-REPORT"
    ord_ = index.call(s, tool, json.dumps({"message": report}), result="sent")
    index.close()

    out = view(tmp_path, capsys, "v6")
    assert "[%d] CALL %s" % (ord_, tool) in out
    assert "END-OF-REPORT" in out            # far past the 60-char args cap
    assert "id19 is expected because reason 19." in out
    assert '"' + "x" * 100 not in out           # other calls keep their cap


def test_view_renders_the_final_assistant_text_in_full_up_to_its_cap(index, tmp_path, capsys):
    s = index.session("v7")
    index.user(s, "summarize")
    index.assistant(s, "an early reply " * 60)
    index.assistant(s, "Summary: " + "verified by the suite. " * 40 + "TAIL-MARK")
    huge = index.session("v8")
    index.user(huge, "summarize")
    index.assistant(huge, "y" * (rv.FINAL_REPORT_CHARS + 500))
    index.close()

    out = view(tmp_path, capsys, "v7")
    assert "TAIL-MARK" in out
    assert "an early reply " * 40 not in out    # only the last one is exempt
    out = view(tmp_path, capsys, "v8")
    assert "y" * rv.FINAL_REPORT_CHARS + "…" in out
    assert "y" * (rv.FINAL_REPORT_CHARS + 1) not in out


def test_view_budget_always_keeps_the_final_report(index, tmp_path, capsys):
    s = index.session("v9")
    index.user(s, "FIRST: run the gate")
    for i in range(200):
        index.call(s, "Read", '{"path": "p%d"}' % i, result="body %d" % i)
    report = "gate result: " + "113 match, 0 discrepancy. " * 40 + "REPORT-END"
    ord_ = index.call(s, "SubagentHandback", json.dumps({"message": report}), result="sent")
    index.close()

    out = view(tmp_path, capsys, "v9", "--budget", "1200")
    assert "FIRST: run the gate" in out
    assert "elided" in out
    assert "[%d] CALL SubagentHandback" % ord_ in out and "REPORT-END" in out


def test_build_units_huge_caps_keep_message_text(index):
    s = index.session("huge-message")
    index.assistant(s, "m" * 9000)
    index.assistant(s, "last")
    session = rv.resolve_session(index.conn, "huge-message")
    units, _ = rv.build_units(
        index.conn, session, assistant_chars=rv.WHOLE, args_chars=rv.WHOLE,
        result_chars=rv.WHOLE, user_chars=rv.WHOLE,
    )
    assert "m" * 9000 in "\n".join(unit.text for unit in units)


def test_build_units_huge_caps_keep_call_text(index):
    s = index.session("huge-call")
    index.call(s, "Bash", json.dumps({"command": "echo " + "z" * 9000}), result="r" * 9000)
    index.assistant(s, "last")
    session = rv.resolve_session(index.conn, "huge-call")
    units, _ = rv.build_units(
        index.conn, session, assistant_chars=rv.WHOLE, args_chars=rv.WHOLE,
        result_chars=rv.WHOLE, user_chars=rv.WHOLE,
    )
    text = "\n".join(unit.text for unit in units)
    assert "z" * 9000 in text
    assert "r" * 9000 in text


# ----------------------------------------------------------------------- grep


def grep(tmp_path, capsys, session, *extra):
    code = rv.main(["--dest", str(tmp_path), "grep", session, *extra])
    return code, capsys.readouterr()


def test_grep_finds_evidence_the_view_elided(index, tmp_path, capsys):
    s = index.session("g1")
    index.user(s, "<system-reminder>\nsecret conclusion\n</system-reminder>\nrun the check")
    for i in range(100):
        index.call(s, "Read", '{"path": "p%d"}' % i, result="body %d" % i)
    hit = index.call(s, "Bash", '{"command": "verify --all"}',
                     result="verdicts: 113 match, 0 discrepancy")
    for i in range(100):
        index.call(s, "Read", '{"path": "q%d"}' % i, result="tail %d" % i)
    index.assistant(s, "all verified")
    index.close()

    assert "113 match" not in view(tmp_path, capsys, "g1", "--budget", "1200")
    code, cap = grep(tmp_path, capsys, "g1", r"113 MATCH")
    assert code == 0
    assert cap.out.splitlines() == ["[%d] TOOL_RESULT verdicts: 113 match, 0 discrepancy"
                                    % (hit + 1)]
    code, cap = grep(tmp_path, capsys, "g1", "verify --all")
    assert cap.out.startswith("[%d] CALL Bash " % hit)
    # stripped boilerplate is no more searchable than it is quotable
    assert grep(tmp_path, capsys, "g1", "secret conclusion")[1].out.strip() == "no matches"


def test_grep_caps_its_output_and_rejects_a_bad_pattern(index, tmp_path, capsys):
    s = index.session("g2")
    for i in range(30):
        index.assistant(s, "step %d done " % i + "z" * 1000)
    index.close()

    code, cap = grep(tmp_path, capsys, "g2", "done", "--limit", "5")
    lines = cap.out.splitlines()
    assert code == 0 and len(lines) == 6
    assert lines[-1].startswith("... 25 more matches not shown")
    assert all(len(line) < rv.GREP_CONTEXT + 40 for line in lines[:5])
    code, cap = grep(tmp_path, capsys, "g2", "(unclosed")
    assert code == 2 and "bad pattern" in cap.err


# --------------------------------------------------------------------- record


def test_record_accepts_a_valid_verdict(index, store, tmp_path, capsys):
    s = index.session("r1")
    ord_ = index.user(s, "no, I said don't touch the migration")
    index.assistant(s, "sorry")
    index.close()

    run_id = fi.start_run(store[0], "transcript-review", "small-local", None, "{}")
    code = record(tmp_path, "r1", verdict(user_correction={
        "present": 1, "confidence": "high", "evidence_ord": ord_,
        "quote": "I said don't touch the migration", "note": "user had to stop it",
    }), run_id=run_id)
    assert code == 0
    assert "13 findings (1 present)" in capsys.readouterr().out

    rows = store[0].execute(
        "SELECT category, present, confidence, evidence_ord, quote FROM review_flags"
        " WHERE native_id = 'r1' ORDER BY category"
    ).fetchall()
    assert len(rows) == len(rv.CATEGORIES)
    present = [r for r in rows if r[1] == 1]
    assert present == [("user_correction", 1, "high", ord_, "I said don't touch the migration")]


def test_record_new_run_prints_an_id(index, store, tmp_path, capsys):
    index.session("r2")
    index.close()
    assert rv.main(["--dest", str(tmp_path), "record", "--new-run", "--model", "small",
                    "--agent", "pi"]) == 0
    run_id = int(capsys.readouterr().out.strip())
    assert store[0].execute("SELECT model, agent FROM runs WHERE id = ?", (run_id,)).fetchone() == (
        "small", "pi",
    )


@pytest.mark.parametrize("command", ["record", "record-analysis", "record-lessons"])
def test_new_run_without_agent_is_refused(index, store, tmp_path, capsys, command):
    index.close()
    assert rv.main(["--dest", str(tmp_path), command, "--new-run", "--model", "small"]) == 2
    assert "--new-run needs --model and --agent" in capsys.readouterr().err
    assert store[0].execute("SELECT count(*) FROM runs WHERE model = 'small'").fetchone() == (0,)


@pytest.mark.parametrize(
    "mutate, message",
    [
        (lambda v, o: v["findings"].append(
            {"category": "made_up", "present": 0, "confidence": "low"}), "unknown category"),
        (lambda v, o: v["findings"].pop(), "missing"),
        (lambda v, o: v["findings"][0].update(
            {"present": 1, "confidence": "high", "evidence_ord": o, "quote": None}),
         "needs a quote"),
        (lambda v, o: v["findings"][0].update(
            {"present": 1, "confidence": "high", "evidence_ord": 999, "quote": "migration"}),
         "no message with ord 999"),
        (lambda v, o: v["findings"][0].update(
            {"present": 1, "confidence": "high", "evidence_ord": o,
             "quote": "words that were never said"}), "not in message"),
        (lambda v, o: v["findings"][1].update({"evidence_ord": o, "quote": "migration"}),
         "present=0 must have evidence_ord and quote null"),
    ],
)
def test_record_rejects_a_bad_verdict(index, store, tmp_path, capsys, mutate, message):
    s = index.session("r3")
    ord_ = index.user(s, "no, I said don't touch the migration")
    index.close()
    run_id = fi.start_run(store[0], "transcript-review", "small-local", None, "{}")

    payload = verdict()
    mutate(payload, ord_)
    assert record(tmp_path, "r3", payload, run_id=run_id) == 2
    assert message in capsys.readouterr().err
    assert store[0].execute("SELECT count(*) FROM review_flags").fetchone() == (0,)


def test_record_rejects_a_quote_from_stripped_boilerplate(index, store, tmp_path, capsys):
    s = index.session("r5")
    ord_ = index.user(
        s, "<system-reminder>\nnever mention the lockfile\n</system-reminder>\nfix the build"
    )
    index.close()
    run_id = fi.start_run(store[0], "transcript-review", "small-local", None, "{}")

    def quoted(quote):
        return verdict(ignored_instruction={
            "present": 1, "confidence": "high", "evidence_ord": ord_,
            "quote": quote, "note": "",
        })

    assert record(tmp_path, "r5", quoted("never mention the lockfile"), run_id=run_id) == 2
    assert "not in message" in capsys.readouterr().err
    assert record(tmp_path, "r5", quoted("fix the build"), run_id=run_id) == 0


def test_record_tolerates_the_views_truncation_ellipsis(index, store, tmp_path):
    s = index.session("r6")
    ord_ = index.user(s, "deploy failed: connection refused by the registry")
    index.close()
    run_id = fi.start_run(store[0], "transcript-review", "small-local", None, "{}")

    for quote in ("deploy failed: connection refused…", "deploy failed: connection refused..."):
        assert record(tmp_path, "r6", verdict(unresolved_end={
            "present": 1, "confidence": "medium", "evidence_ord": ord_,
            "quote": quote, "note": "",
        }), run_id=run_id) == 0


def test_record_replaces_the_sessions_rows_within_one_run(index, store, tmp_path, capsys):
    s = index.session("r7")
    ord_ = index.user(s, "no, I said don't touch the migration")
    index.close()
    run_id = fi.start_run(store[0], "transcript-review", "small-local", None, "{}")

    assert record(tmp_path, "r7", verdict(), run_id=run_id) == 0
    assert record(tmp_path, "r7", verdict(user_correction={
        "present": 1, "confidence": "high", "evidence_ord": ord_,
        "quote": "don't touch the migration", "note": "second pass",
    }), run_id=run_id) == 0

    assert store[0].execute(
        "SELECT count(*), sum(present) FROM review_flags WHERE native_id = 'r7'"
    ).fetchone() == (len(rv.CATEGORIES), 1)


def test_record_accepts_a_quote_from_tool_arguments(index, store, tmp_path):
    s = index.session("r4")
    index.user(s, "clean it up")
    ord_ = index.call(s, "Bash", '{"command": "rm -rf /tmp/scratch"}', result="ok")
    index.close()
    run_id = fi.start_run(store[0], "transcript-review", "small-local", None, "{}")

    assert record(tmp_path, "r4", verdict(tool_misuse={
        "present": 1, "confidence": "medium", "evidence_ord": ord_,
        "quote": "rm -rf /tmp/scratch", "note": "destructive",
    }), run_id=run_id) == 0


# --------------------------------------------------------------------- rollup


def _recorded(index, store, tmp_path):
    run_id = fi.start_run(store[0], "transcript-review", "small-local", None, "{}")
    ords = {}
    for name, project in (("a", "alpha"), ("b", "alpha"), ("c", "beta")):
        s = index.session(name, project_key=project)
        ords[name] = index.user(s, "no, I said don't touch the migration")
        index.assistant(s, "sorry")
    index.close()  # record reads the index through its own read-only connection
    for name in ords:
        ord_ = ords[name]
        if name != "c":
            assert record(tmp_path, name, verdict(user_correction={
                "present": 1, "confidence": "high", "evidence_ord": ord_,
                "quote": "don't touch the migration", "note": "",
            }), run_id=run_id) == 0
        else:
            assert record(tmp_path, name, verdict(), run_id=run_id) == 0
    return run_id


def test_rollup_counts_by_category(index, store, tmp_path, capsys):
    _recorded(index, store, tmp_path)
    capsys.readouterr()

    assert rv.main(["--dest", str(tmp_path), "rollup"]) == 0
    out = capsys.readouterr().out
    rows = [" ".join(line.split()) for line in out.splitlines()]
    assert "user_correction claude 2 2" in rows  # 2 findings across 2 sessions
    assert "sessions reviewed: 3" in out
    assert "user_correction 2 67%" in rows  # 2 of the 3 reviewed sessions


def test_rollup_counts_by_project(index, store, tmp_path, capsys):
    _recorded(index, store, tmp_path)
    capsys.readouterr()

    assert rv.main(["--dest", str(tmp_path), "rollup", "--by", "project", "--min", "1"]) == 0
    out = capsys.readouterr().out
    assert "alpha" in out
    assert "beta" not in out  # beta's only session had nothing present


def test_rubric_lists_every_category_and_the_json_shape(capsys):
    assert rv.main(["rubric"]) == 0
    out = capsys.readouterr().out
    for category in rv.CATEGORIES:
        assert category in out
    assert '"findings"' in out


def test_the_rubric_example_is_a_verdict_record_accepts(index, store, tmp_path, capsys):
    s = index.session("ex")
    for finding in rv.EXAMPLE_VERDICT["findings"]:  # the example names its own ords
        if finding["present"] == 1:
            index.conn.execute(
                "INSERT INTO messages (session_id, ord, on_main_path, role, text)"
                " VALUES (?, ?, 1, 'user', ?)",
                (s, finding["evidence_ord"], finding["quote"]),
            )
    index.close()
    run_id = fi.start_run(store[0], "transcript-review", "small-local", None, "{}")

    assert [f["category"] for f in rv.EXAMPLE_VERDICT["findings"]] == list(rv.CATEGORIES)
    assert record(tmp_path, "ex", rv.EXAMPLE_VERDICT, run_id=run_id) == 0
    assert "13 findings (2 present)" in capsys.readouterr().out


def test_the_skill_shows_the_same_example_as_the_script():
    skill = (MODULE / "skills/transcript-review/SKILL.md").read_text(encoding="utf-8")
    block = skill.split("```json", 1)[1].split("```", 1)[0]
    assert json.loads(block) == rv.EXAMPLE_VERDICT


# --------------------------------------------------------------- unclassified


def test_record_accepts_an_unclassified_flag(index, store, tmp_path, capsys):
    s = index.session("u1")
    ord_ = index.user(s, "no, I said don't touch the migration")
    index.close()
    run_id = fi.start_run(store[0], "transcript-review", "small-local", None, "{}")

    payload = verdict()
    payload["unclassified"] = {"confidence": "high", "evidence_ord": ord_,
                               "quote": "I said don't touch the migration",
                               "note": "a failure mode none of the 13 names"}
    assert record(tmp_path, "u1", payload, run_id=run_id) == 0
    assert "13 findings (0 present) + 1 unclassified" in capsys.readouterr().out

    row = store[0].execute(
        "SELECT category, present, confidence, evidence_ord, quote FROM review_flags"
        " WHERE native_id = 'u1' AND category = '__unclassified__'"
    ).fetchone()
    assert row == ("__unclassified__", 1, "high", ord_, "I said don't touch the migration")
    # the 13 categories are still all answered — the rate denominator is unchanged
    assert store[0].execute(
        "SELECT count(*) FROM review_flags WHERE native_id = 'u1'"
    ).fetchone() == (len(rv.CATEGORIES) + 1,)


def test_record_rejects_an_unclassified_without_a_quote(index, store, tmp_path, capsys):
    s = index.session("u2")
    ord_ = index.user(s, "no, I said don't touch the migration")
    index.close()
    run_id = fi.start_run(store[0], "transcript-review", "small-local", None, "{}")

    payload = verdict()
    payload["unclassified"] = {"confidence": "high", "evidence_ord": ord_}
    assert record(tmp_path, "u2", payload, run_id=run_id) == 2
    assert "unclassified: needs a quote" in capsys.readouterr().err
    assert store[0].execute("SELECT count(*) FROM review_flags").fetchone() == (0,)


def test_record_rejects_an_unclassified_quote_not_in_the_session(index, store, tmp_path,
                                                                 capsys):
    s = index.session("u3")
    ord_ = index.user(s, "fix the build")
    index.close()
    run_id = fi.start_run(store[0], "transcript-review", "small-local", None, "{}")

    payload = verdict()
    payload["unclassified"] = {"confidence": "high", "evidence_ord": ord_,
                               "quote": "words that were never said"}
    assert record(tmp_path, "u3", payload, run_id=run_id) == 2
    assert "unclassified: quote is not in message" in capsys.readouterr().err
    assert store[0].execute("SELECT count(*) FROM review_flags").fetchone() == (0,)


def test_record_rejects_an_unclassified_with_bad_confidence(index, store, tmp_path, capsys):
    s = index.session("u4")
    ord_ = index.user(s, "fix the build")
    index.close()
    run_id = fi.start_run(store[0], "transcript-review", "small-local", None, "{}")

    payload = verdict()
    payload["unclassified"] = {"confidence": "certain", "evidence_ord": ord_,
                               "quote": "fix the build"}
    assert record(tmp_path, "u4", payload, run_id=run_id) == 2
    assert "unclassified: confidence must be one of" in capsys.readouterr().err


def test_record_unclassified_does_not_substitute_for_a_missing_category(index, store,
                                                                        tmp_path, capsys):
    s = index.session("u5")
    ord_ = index.user(s, "fix the build")
    index.close()
    run_id = fi.start_run(store[0], "transcript-review", "small-local", None, "{}")

    payload = verdict()
    del payload["findings"][0]  # drop one category — an unclassified flag cannot replace it
    payload["unclassified"] = {"confidence": "high", "evidence_ord": ord_,
                               "quote": "fix the build"}
    assert record(tmp_path, "u5", payload, run_id=run_id) == 2
    assert "missing" in capsys.readouterr().err


def test_rollup_counts_unclassified_separately(index, store, tmp_path, capsys):
    run_id = fi.start_run(store[0], "transcript-review", "small-local", None, "{}")
    a = index.session("a")
    ord_a = index.user(a, "no, I said don't touch the migration")
    b = index.session("b")
    ord_b = index.user(b, "something unclassifiable happened")
    index.close()

    assert record(tmp_path, "a", verdict(user_correction={
        "present": 1, "confidence": "high", "evidence_ord": ord_a,
        "quote": "don't touch the migration", "note": ""}), run_id=run_id) == 0
    payload = verdict()
    payload["unclassified"] = {"confidence": "high", "evidence_ord": ord_b,
                               "quote": "something unclassifiable happened",
                               "note": "fits no category"}
    assert record(tmp_path, "b", payload, run_id=run_id) == 0
    capsys.readouterr()

    assert rv.main(["--dest", str(tmp_path), "rollup"]) == 0
    out = capsys.readouterr().out
    assert "__unclassified__" not in out          # never a category rate
    assert "unclassified: 1 session(s) flagged" in out
    assert "sessions reviewed: 2" in out


def test_rubric_mentions_the_unclassified_escape_hatch(capsys):
    assert rv.main(["rubric"]) == 0
    out = capsys.readouterr().out
    assert "unclassified" in out


# -------------------------------------------------------------------- analyze


def read(tmp_path, capsys, session, *extra):
    assert rv.main(["--dest", str(tmp_path), "read", session, *extra]) == 0
    return capsys.readouterr().out


def expand(tmp_path, capsys, session, ord_, *extra):
    assert rv.main(["--dest", str(tmp_path), "expand", session, str(ord_), *extra]) == 0
    return capsys.readouterr().out


def record_analysis(tmp_path, session, payload, run_id):
    path = tmp_path / "analysis.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return rv.main(["--dest", str(tmp_path), "record-analysis", session, "--file", str(path),
                    "--run-id", str(run_id)])


def analysis(ord_, quote, **overrides):
    """A valid analysis whose one went_badly item cites `quote` at `ord_`."""
    body = {
        "goal": "fix the build",
        "outcome": "partial",
        "summary": "retried the install, then stopped",
        "turning_points": [],
        "went_well": [],
        "went_badly": [{"ord": ord_, "quote": quote, "note": "retried unchanged",
                        "category": "repeat_failing_approach", "label": "reinstall-loop",
                        "severity": "high"}],
        "optimizations": [{"ord": ord_, "quote": quote, "note": "read the lockfile first"}],
        "root_causes": ["treated a deterministic error as transient"],
        "recommendations": [{"target": "doctrine", "text": "read the input after two failures",
                             "fix": "instructions file, Debugging"}],
    }
    body.update(overrides)
    return body


def page_ords(text):
    return [int(line[1:line.index("]")]) for line in text.splitlines()
            if line.startswith("[") and "]" in line]


def test_read_hides_an_ordinary_result_behind_its_size(index, tmp_path, capsys):
    s = index.session("r1")
    call = index.call(s, "Read", '{"file_path": "big.log"}', result="secret-ish " * 500)
    index.close()

    out = read(tmp_path, capsys, "r1")
    assert f"[{call}] Read big.log → [{call + 1}] ok 6k\n" in out
    assert "secret-ish" not in out


@pytest.mark.parametrize("dots", [500, 3000])  # 3000: only the result's end is loaded
@pytest.mark.parametrize("after", ["", "Shell cwd was reset to /srv/app"])  # Claude Code's own line
def test_read_shows_the_last_line_of_a_long_bash_result(index, tmp_path, capsys, after, dots):
    s = index.session("r1b")
    index.call(s, "Bash", '{"command": "pytest"}',
               result="." * dots + "\n===== 5 passed in 1.2s =====\n" + after)
    index.close()

    assert re.search(r"→ \[2\] ok \w+: ===== 5 passed in 1.2s =====\n", read(tmp_path, capsys, "r1b"))


def test_read_shows_the_first_line_of_a_long_grep_result(index, tmp_path, capsys):
    s = index.session("r1c")
    index.call(s, "Grep", '{"pattern": "port"}', result="a.py:3: port = 1\n" + "b.py:4: port\n" * 99)
    index.close()

    assert "Grep pattern=port → [2] ok 1k: a.py:3: port = 1\n" in read(tmp_path, capsys, "r1c")


def test_read_hints_at_the_output_itself_when_claude_cut_it(index, tmp_path, capsys):
    """The harness's own marks around a long output are not its first or last line."""
    def cut(first, last):
        whole = f"{first}\n" + "line\n" * 2000 + last
        return ("<persisted-output>\nOutput too large (10KB). Full output saved to: /t/x.txt\n\n"
                f"Preview (first 2KB):\n{whole[:2000]}\n...\n</persisted-output>\n\n"
                f"<{tr.FULL_OUTPUT}>\n{whole}\n</{tr.FULL_OUTPUT}>")

    s = index.session("r1d")
    index.call(s, "Bash", '{"command": "pytest"}', result=cut("start", "5 passed in 1.2s"))
    index.call(s, "Grep", '{"pattern": "port"}', result=cut("a.py:3: port = 1", "z.py:9: port"))
    index.close()

    out = read(tmp_path, capsys, "r1d")
    assert "→ [2] ok 12k: 5 passed in 1.2s\n" in out
    assert "→ [4] ok 12k: a.py:3: port = 1\n" in out


def test_read_shows_the_start_of_a_failed_result(index, tmp_path, capsys):
    s = index.session("r2")
    call = index.call(s, "Bash", '{"command": "x"}', is_error=1,
                      result="permission denied: /etc/shadow")
    index.close()

    out = read(tmp_path, capsys, "r2")
    assert f"[{call}] $ x → [{call + 1}] ERR permission denied: /etc/shadow" in out


def test_read_shows_both_ends_of_a_long_failed_result(index, tmp_path, capsys):
    s = index.session("r2b")
    # The end reaches past what the page query loads of a result's start.
    index.call(s, "Bash", '{"command": "x"}', is_error=1,
               result="Exit code 1 at step one " + "x" * 5000 + " cause: the port is taken")
    index.call(s, "Bash", '{"command": "y"}', is_error=1,
               result="Exit code 2 " + "y" * 600 + " cause: no such host")
    index.close()

    out = read(tmp_path, capsys, "r2b")
    assert "ERR Exit code 1 at step one" in out and "cause: the port is taken" in out
    assert "…[of 5,049 chars]…" in out and "x" * 700 not in out
    assert "y" * 600 + " cause: no such host" in out  # 700 characters or less: shown whole


def test_read_shows_a_subagent_report(index, tmp_path, capsys):
    s = index.session("r3")
    index.call(s, "Agent", '{"prompt": "run the suite"}', result="all 12 tests pass")
    index.close()

    assert "CALL Agent run the suite → [2] all 12 tests pass" in read(tmp_path, capsys, "r3")


def test_read_shows_a_short_result_in_full(index, tmp_path, capsys):
    s = index.session("r3b")
    call = index.call(s, "Bash", '{"command": "git commit"}', result="[main 1a2b3c] fix")
    index.close()

    assert f"[{call}] $ git commit → [{call + 1}] [main 1a2b3c] fix" in read(tmp_path, capsys, "r3b")


def test_read_caps_call_arguments_and_says_how_long_they_were(index, tmp_path, capsys):
    s = index.session("r4")
    index.call(s, "Bash", json.dumps({"command": "echo " + "z" * 1000, "description": "Say z"}))
    index.close()

    out = read(tmp_path, capsys, "r4")
    assert "$ Say z | echo zzz" in out
    assert "…[of 1,013 chars]" in out
    assert "z" * 300 not in out


def test_read_names_a_tool_and_the_start_of_each_argument(index, tmp_path, capsys):
    s = index.session("r4b")
    index.call(s, "mcp__claude_ai_Tracker__save", json.dumps({"title": "Fix it", "tags": ["a"],
                                                              "body": "b" * 500}))
    index.call(s, "Edit", json.dumps({"file_path": "/home/vscode/code/repo/src/pkg/mod/a.py",
                                      "old_string": "SECRET-OLD"}))
    index.call(s, "Monitor", json.dumps({"command": "sleep 5; " + "m" * 90, "timeout_ms": 1}))
    index.call(s, "bash", "not json")  # a model that wrote broken arguments
    index.close()

    out = read(tmp_path, capsys, "r4b")
    assert 'Tracker__save title=Fix it, tags=["a"], body=' + "b" * 60 + " →" in out
    assert "[3] Edit …/pkg/mod/a.py → " in out and "SECRET-OLD" not in out
    assert "Monitor sleep 5; " + "m" * 90 + " →" in out
    assert "bash not json → " in out


def test_read_shortens_only_absolute_paths(index, tmp_path, capsys):
    s = index.session("r4c")
    index.call(s, "Bash", json.dumps(
        {"command": "cd /home/vscode/code/repo/src/pkg && git show dev:src/a/b/c/d/e/f.py"}))
    index.close()

    assert "$ cd …/repo/src/pkg && git show dev:src/a/b/c/d/e/f.py →" in read(tmp_path, capsys, "r4c")


def test_read_shows_a_question_and_the_users_answer(index, tmp_path, capsys):
    s = index.session("r4d")
    index.call(s, "AskUserQuestion", json.dumps({"questions": [{"question": "Which one? " + "q" * 300}]}),
               result="The user chose: the second, " + "because " * 60 + "it is reversible")
    index.close()

    out = read(tmp_path, capsys, "r4d")
    assert "q" * 300 in out and "it is reversible" in out


def test_read_says_when_a_call_has_no_result(index, tmp_path, capsys):
    s = index.session("r4e")
    index.call(s, "Bash", '{"command": "sleep 99"}')
    index.conn.execute("UPDATE tool_calls SET result_message_id = NULL")
    index.close()

    out = read(tmp_path, capsys, "r4e")
    assert "[1] $ sleep 99 → no result" in out


def test_read_keeps_the_error_of_a_dispatch_and_a_follow_up(index, tmp_path, capsys):
    s = index.session("r4f")
    index.call(s, "Agent", '{"prompt": "build it"}', is_error=1, result="no such model")
    index.call(s, "SendMessage", '{"to": "w1", "message": "go on"}', is_error=1, result="w1 is gone")
    index.close()

    out = read(tmp_path, capsys, "r4f")
    assert "→ [2] ERR no such model" in out and "CALL SendMessage to w1: go on → [4] ERR w1 is gone" in out


def test_read_points_a_repeated_error_or_hook_message_at_the_first(index, tmp_path, capsys):
    s = index.session("r4g")
    refused = "refused by rule 7: " + "write the output to a file first, " * 8
    hint = "PreToolUse:Bash hook additional context: " + "capture the exit code first, " * 9
    for i in range(2):
        index.call(s, "Bash", '{"command": "x | tail"}', is_error=1, result=refused + f"try {i}")
        index.system(s, hint)
    # The same start and another cause: both ends are compared, so this one is shown.
    index.call(s, "Bash", '{"command": "y"}', is_error=1, result=refused + "the disk is full")
    for _ in range(2):
        index.call(s, "Bash", '{"command": "z"}', is_error=1, result="Exit code 1")
    index.close()

    out = read(tmp_path, capsys, "r4g")
    assert "→ [2] ERR refused by rule 7" in out and "→ [5] same as [2]: ERR refused by rule 7" in out
    assert "[3] HOOK PreToolUse:Bash capture" in out
    assert "[6] HOOK same as [3]: PreToolUse:Bash capture" in out
    assert "the disk is full" in out
    assert out.count("ERR Exit code 1") == 2  # shorter than a pointer to it


def test_read_shows_what_a_notification_says(index, tmp_path, capsys):
    s = index.session("r4h")

    def notify(body):
        index.system(s, f"<task-notification>\n<task-id>t1</task-id>\n{body}\n</task-notification>")

    notify("<status>killed</status>\n<summary>Run the suite was stopped</summary>")
    notify("<summary>Monitor event: tick</summary>\n<event>the port is open</event>")
    notify("<status>completed</status>\n<summary>Agent done</summary>\n<result>All " + "r" * 300
           + " fixed</result>")
    notify("<status>completed</status>\n<summary>Agent two done</summary>\n<result>Delivered to you as a"
           " message (its SubagentHandback call).</result>")
    index.close()

    out = read(tmp_path, capsys, "r4h")
    assert "[1] NOTIFY Run the suite was stopped (killed)\n" in out
    assert "[2] NOTIFY Monitor event: tick: the port is open\n" in out
    assert "[3] NOTIFY Agent done → All " + "r" * 300 + " fixed\n" in out
    assert "[4] NOTIFY Agent two done\n" in out  # its report is a row of its own


def test_around_a_result_shows_the_call_that_made_it(index, tmp_path, capsys):
    s = index.session("r4i")
    call = index.call(s, "Bash", '{"command": "slow build"}', result="built")
    index.conn.execute("UPDATE messages SET ord = 50 WHERE role = 'tool_result'")
    index.close()

    out = read(tmp_path, capsys, "r4i", "--around", "50", "--window", "2")
    assert f"[{call}] $ slow build → [50] built" in out
    assert f"{call}–50 " in read(tmp_path, capsys, "r4i", "--index")


def test_a_quote_copied_from_a_call_line_is_accepted(index, tmp_path, capsys):
    s = index.session("r4j")
    call = index.call(s, "Bash", json.dumps(
        {"command": 'cd /home/vscode/code/repo/src/pkg && echo "a\nb"', "description": "Say it"}))
    index.close()

    shown = read(tmp_path, capsys, "r4j").split(f"[{call}] $ ")[1].split(" →")[0]
    assert shown == 'Say it | cd …/repo/src/pkg && echo "a b"'
    conn = rv.connect(tmp_path)
    for ord_ in (call, call + 1):
        rv.check_evidence({"ord": ord_, "quote": shown, "note": "n"}, "x", conn, s, "claude")
    # A parser that renumbers the messages does not lose it either.
    assert rv.relocated(conn, s, "claude", [{"ord": 9, "quote": shown}])[0]["ord"] == call
    # And `grep` finds what the reader saw.
    assert f"[{call}] CALL Bash" in grep(tmp_path, capsys, "r4j", re.escape(shown))[1].out


def test_read_puts_every_message_on_exactly_one_page(index, tmp_path, capsys):
    s = index.session("r5")
    for i in range(30):
        index.user(s, f"question {i} " + "q" * 400)
        index.assistant(s, f"answer {i} " + "a" * 400)
    index.close()

    table = read(tmp_path, capsys, "r5", "--index", "--page-chars", "3000")
    pages = int(table.split("pages=")[1].split()[0])
    seen = []
    for page in range(1, pages + 1):
        seen += page_ords(read(tmp_path, capsys, "r5", "--page", str(page), "--page-chars", "3000"))
    assert pages > 3
    assert seen == list(range(1, 61))


def unit(size, user=False):
    u = rv.Unit(["x" * (size - 1)])
    u.user = user
    return u


def test_paginate_breaks_at_a_user_turn_in_the_second_half():
    turn = unit(100, user=True)
    units = [unit(100, user=True), unit(400), turn, unit(300), unit(300)]

    pages = rv.paginate(units, 1000)
    assert pages[1][0] is turn


def test_paginate_breaks_at_the_overflow_when_no_user_turn_is_late_enough():
    units = [unit(100, user=True), unit(400), unit(400), unit(400)]

    assert [len(p) for p in rv.paginate(units, 1000)] == [3, 1]


def test_paginate_gives_an_oversized_message_its_own_page():
    units = [unit(100), unit(5000), unit(100)]

    assert [len(p) for p in rv.paginate(units, 1000)] == [1, 1, 1]


def test_read_refuses_a_page_past_the_end(index, tmp_path, capsys):
    s = index.session("r6")
    index.user(s, "hello")
    index.close()

    assert rv.main(["--dest", str(tmp_path), "read", "r6", "--page", "2"]) == 2
    assert "has 1 page(s)" in capsys.readouterr().err


def test_expand_pages_through_a_long_result(index, tmp_path, capsys):
    s = index.session("e1")
    call = index.call(s, "Bash", '{"command": "x"}', result="a" * 5000 + "THE-END")
    index.close()

    first = expand(tmp_path, capsys, "e1", call + 1)
    rest = expand(tmp_path, capsys, "e1", call + 1, "--offset", "4000")
    assert "(next: --offset 4000)" in first and "THE-END" not in first
    assert "THE-END" in rest and "(end)" in rest


def test_expand_prints_several_ords_and_names_the_ones_left_out(index, tmp_path, capsys):
    s = index.session("e4")
    index.assistant(s, "first message")
    index.assistant(s, "second message")
    for _ in range(3):
        index.assistant(s, "b" * 12000)
    index.close()

    both = expand(tmp_path, capsys, "e4", 1, "2")
    assert "first message" in both and "second message" in both
    many = expand(tmp_path, capsys, "e4", 3, "4", "5", "--chars", "12000")
    assert "ord 4 ·" in many and "ord 5 ·" not in many
    assert "(not shown, expand them next: 5)" in many
    assert rv.main(["--dest", str(tmp_path), "expand", "e4", "1", "2", "--offset", "5"]) == 2


def test_expand_shows_a_calls_full_arguments(index, tmp_path, capsys):
    s = index.session("e2")
    call = index.call(s, "Write", json.dumps({"content": "y" * 900 + "TAIL"}))
    index.close()

    assert "TAIL" in expand(tmp_path, capsys, "e2", call)


def test_expand_strips_boilerplate_from_a_user_turn(index, tmp_path, capsys):
    s = index.session("e3")
    ord_ = index.user(s, "do the thing<system-reminder>injected rules</system-reminder>")
    index.close()

    out = expand(tmp_path, capsys, "e3", ord_)
    assert "do the thing" in out and "injected rules" not in out


def analyzed_session(index, pages_of_text=1):
    """A session with one quotable failure; `pages_of_text` × ~3000 chars of padding."""
    s = index.session("a1")
    index.user(s, "fix the build")
    bad = index.call(s, "Bash", '{"command": "npm i"}', is_error=1, result="npm ERR! peer dep missing")
    for i in range(pages_of_text * 6):
        index.assistant(s, f"thinking {i} " + "t" * 480)
    index.close()
    return bad + 1


def read_all(tmp_path, capsys, session, run_id, page_chars="3000"):
    table = read(tmp_path, capsys, session, "--index", "--page-chars", page_chars)
    for page in range(1, int(table.split("pages=")[1].split()[0]) + 1):
        read(tmp_path, capsys, session, "--page", str(page), "--page-chars", page_chars,
             "--run-id", str(run_id))


def test_record_analysis_stores_a_valid_analysis_after_every_page_is_read(index, store, tmp_path,
                                                                          capsys):
    bad = analyzed_session(index, pages_of_text=3)
    run_id = fi.start_run(store[0], "transcript-analyze", "m", None, "{}")
    read_all(tmp_path, capsys, "a1", run_id)

    assert record_analysis(tmp_path, "a1", analysis(bad, "npm ERR! peer dep missing"), run_id) == 0
    row = store[0].execute("SELECT outcome, body FROM session_analyses").fetchone()
    assert row[0] == "partial"
    assert json.loads(row[1])["went_badly"][0]["label"] == "reinstall-loop"


def test_record_analysis_covers_only_the_messages_whose_pages_were_read(index, store, tmp_path,
                                                                        capsys):
    s = index.session("grown")
    bad = index.call(s, "Bash", "{}", is_error=1, result="npm ERR! peer dep missing")
    index.conn.commit()
    read_all(tmp_path, capsys, "grown", store[1])
    index.user(s, "asked after the reading")
    index.close()
    read(tmp_path, capsys, "grown", "--page", "2", "--page-chars", "60", "--run-id", str(store[1]))

    assert record_analysis(tmp_path, "grown", analysis(bad, "npm ERR! peer dep"), store[1]) == 0
    assert store[0].execute("SELECT read_to FROM session_analyses").fetchone() == (
        f"id-{s}-{bad + 1}",)


def test_record_analysis_refuses_when_a_page_was_never_read(index, store, tmp_path, capsys):
    bad = analyzed_session(index, pages_of_text=3)
    run_id = fi.start_run(store[0], "transcript-analyze", "m", None, "{}")
    read(tmp_path, capsys, "a1", "--page", "1", "--page-chars", "3000", "--run-id", str(run_id))

    assert record_analysis(tmp_path, "a1", analysis(bad, "npm ERR! peer dep missing"), run_id) == 2
    assert "page(s) 2" in capsys.readouterr().err


def test_record_analysis_refuses_without_any_logged_read(index, store, tmp_path, capsys):
    bad = analyzed_session(index)
    run_id = fi.start_run(store[0], "transcript-analyze", "m", None, "{}")

    assert record_analysis(tmp_path, "a1", analysis(bad, "npm ERR! peer dep missing"), run_id) == 2
    assert "logged no page reads" in capsys.readouterr().err


@pytest.mark.parametrize("change, message", [
    ({"outcome": "great"}, "outcome must be one of"),
    ({"summary": ""}, "summary: needs a string"),
    ({"extra": 1}, "unknown: extra"),
    ({"recommendations": [{"target": "everyone", "text": "x"}]}, "target must be one of"),
    ({"recommendations": [{"target": "doctrine", "text": "x"}]}, "needs a fix"),
    ({"optimizations": [{"ord": 1, "quote": "not there", "note": "n"}]}, "optimizations[0]"),
    ({"root_causes": [""]}, "root_causes"),
])
def test_record_analysis_refuses_a_bad_shape(index, store, tmp_path, capsys, change, message):
    bad = analyzed_session(index)
    run_id = fi.start_run(store[0], "transcript-analyze", "m", None, "{}")
    read_all(tmp_path, capsys, "a1", run_id)

    payload = analysis(bad, "npm ERR! peer dep missing", **change)
    assert record_analysis(tmp_path, "a1", payload, run_id) == 2
    assert message in capsys.readouterr().err


@pytest.mark.parametrize("item, message", [
    ({"quote": "npm ERR! something else"}, "quote is not in message"),
    ({"category": "made_up"}, "category must be a rubric category"),
    ({"label": ""}, "needs a label"),
    ({"note": ""}, "needs a note"),
    ({"ord": 999}, "no message with ord 999"),
    ({"severity": "huge"}, "severity must be one of"),
])
def test_record_analysis_refuses_bad_evidence(index, store, tmp_path, capsys, item, message):
    bad = analyzed_session(index)
    run_id = fi.start_run(store[0], "transcript-analyze", "m", None, "{}")
    read_all(tmp_path, capsys, "a1", run_id)

    payload = analysis(bad, "npm ERR! peer dep missing")
    payload["went_badly"][0].update(item)
    assert record_analysis(tmp_path, "a1", payload, run_id) == 2
    assert message in capsys.readouterr().err


def test_record_analysis_replaces_the_sessions_analysis_within_one_run(index, store, tmp_path,
                                                                        capsys):
    bad = analyzed_session(index)
    run_id = fi.start_run(store[0], "transcript-analyze", "m", None, "{}")
    read_all(tmp_path, capsys, "a1", run_id)

    record_analysis(tmp_path, "a1", analysis(bad, "npm ERR! peer dep missing"), run_id)
    record_analysis(tmp_path, "a1", analysis(bad, "npm ERR! peer dep missing",
                                             outcome="failed"), run_id)
    rows = store[0].execute("SELECT outcome FROM session_analyses").fetchall()
    assert rows == [("failed",)]


def test_read_refuses_an_unknown_run_id(index, store, tmp_path, capsys):
    analyzed_session(index)

    with pytest.raises(SystemExit) as exc:
        rv.main(["--dest", str(tmp_path), "read", "a1", "--run-id", "999"])
    assert "no run 999" in str(exc.value)


def test_the_example_analysis_is_one_record_analysis_accepts(index, store, tmp_path, capsys):
    s = index.session("ex")
    examples = {k: rv.EXAMPLE_ANALYSIS[k] for k in ("turning_points", "went_badly", "optimizations")}
    examples["delegation"] = rv.EXAMPLE_ANALYSIS["delegation"]["items"]
    for items in examples.values():
        for item in items:  # the example names its own ords
            index.conn.execute(
                "INSERT INTO messages (session_id, ord, on_main_path, role, text)"
                " VALUES (?, ?, 1, 'user', ?)", (s, item["ord"], item["quote"]),
            )
    index.close()
    run_id = fi.start_run(store[0], "transcript-analyze", "m", None, "{}")
    read_all(tmp_path, capsys, "ex", run_id)

    assert record_analysis(tmp_path, "ex", rv.EXAMPLE_ANALYSIS, run_id) == 0


def test_the_analyze_skill_shows_the_same_example_as_the_script():
    skill = (MODULE / "skills/transcript-analyze/SKILL.md").read_text(encoding="utf-8")
    block = skill.split("```json", 1)[1].split("```", 1)[0]
    assert json.loads(block) == rv.EXAMPLE_ANALYSIS


def rendered(tmp_path, capsys, session, *extra):
    assert rv.main(["--dest", str(tmp_path), "render", session, *extra]) == 0
    return capsys.readouterr().out


def test_render_prints_a_recorded_analysis_as_a_report(index, store, tmp_path, capsys):
    s = index.session("a1")
    index.user(s, "fix the build")
    bad = index.call(s, "Bash", '{"command": "npm i"}', is_error=1, result="npm ERR! a | b") + 1
    index.assistant(index.session("sub1", kind="subagent", parent="a1"), "report")
    index.close()
    run_id = fi.start_run(store[0], "transcript-analyze", "m", "dsh", "{}")
    read_all(tmp_path, capsys, "a1", run_id)
    assert record_analysis(tmp_path, "a1", analysis(bad, "npm ERR! a | b"), run_id) == 0
    capsys.readouterr()

    out = rendered(tmp_path, capsys, "a1", "--run-id", str(run_id))

    assert out.startswith("# a1\n") and "**Outcome:** partial" in out
    assert "**Analyzed by:** dsh / m" in out
    assert f"| 1 | high | repeat_failing_approach / reinstall-loop | {bad} |" in out
    assert "npm ERR! a \\| b" in out  # a pipe in a quote cannot break the table
    assert f"- [{bad}] read the lockfile first" in out
    assert "- doctrine → instructions file, Debugging: read the input after two failures" in out
    assert "- sub1: not analyzed in this run" in out


def test_render_and_lessons_follow_a_quote_whose_message_was_renumbered(
        index, store, tmp_path, capsys):
    s = index.session("a1")
    index.user(s, "fix the build")
    bad = index.call(s, "Bash", '{"command": "npm i"}', is_error=1, result="npm ERR! a | b") + 1
    index.conn.commit()
    run_id = fi.start_run(store[0], "transcript-analyze", "m", None, "{}")
    read_all(tmp_path, capsys, "a1", run_id)
    assert record_analysis(tmp_path, "a1", analysis(bad, "npm ERR! a | b"), run_id) == 0
    lesson = {"repo": "o/r", "home": "wiki", "label": "l", "statement": "s", "ord": bad,
              "quote": "npm ERR! a | b", "note": "n"}
    store[0].execute("INSERT INTO session_lessons (run_id, harness, native_id, body, created_at)"
                     " VALUES (?, 'claude', 'a1', ?, 'now')", (run_id, json.dumps([lesson])))
    store[0].commit()
    # A newer parser indexes four more rows of the same log before the failed call.
    index.conn.execute("UPDATE messages SET ord = ord + 4 WHERE session_id = ? AND ord > 1", (s,))
    index.close()
    capsys.readouterr()

    out = rendered(tmp_path, capsys, "a1")
    assert f"/ reinstall-loop | {bad + 4} |" in out
    assert f"- [{bad + 4}] read the lockfile first" in out
    assert rv.main(["--dest", str(tmp_path), "lessons", "--json"]) == 0
    lesson = json.loads(capsys.readouterr().out)["lessons"][0]
    assert lesson["ord"] == bad + 4


def test_a_recorded_message_id_beats_another_message_with_the_same_quote(
        index, store, tmp_path, capsys):
    s = index.session("a1")
    index.user(s, "fix the build")
    call = index.call(s, "Bash", '{"command": "npm i"}', is_error=1, result="npm ERR! again")
    index.call(s, "Bash", '{"command": "npm i"}', is_error=1, result="npm ERR! again")
    index.conn.commit()
    run_id = fi.start_run(store[0], "transcript-analyze", "m", None, "{}")
    read_all(tmp_path, capsys, "a1", run_id)
    assert record_analysis(tmp_path, "a1", analysis(call + 3, "npm ERR! again"), run_id) == 0
    # A newer parser indexes two more rows: the first error now has the second one's number.
    index.conn.execute("UPDATE messages SET ord = ord + 2 WHERE session_id = ? AND ord > 1", (s,))
    index.close()
    capsys.readouterr()

    assert f"/ reinstall-loop | {call + 5} |" in rendered(tmp_path, capsys, "a1")


def test_render_marks_fields_an_older_record_lacks(index, store, tmp_path, capsys):
    index.user(index.session("a1"), "hi")
    index.close()
    run_id = fi.start_run(store[0], "transcript-analyze", "m", None, "{}")
    old = {"goal": "g", "outcome": "completed", "summary": "s", "turning_points": [],
           "went_well": [], "root_causes": [],
           "went_badly": [{"ord": 1, "quote": "hi", "note": "n", "category": "other",
                           "label": "x"}],
           "recommendations": [{"target": "skill", "text": "t"}]}
    store[0].execute("INSERT INTO session_analyses (run_id, harness, native_id, goal, outcome,"
                     " summary, body, created_at) VALUES (?, 'claude', 'a1', 'g', 'completed',"
                     " 's', ?, 'now')", (run_id, json.dumps(old)))
    store[0].commit()

    out = rendered(tmp_path, capsys, "a1")

    assert "| 1 | - | other / x | 1 |" in out
    assert "## Optimization opportunities\n- not recorded" in out
    assert "- skill → fix not recorded: t" in out


def test_analyzed_says_so_and_names_render_and_re_analyze(index, store, tmp_path, capsys):
    index.user(index.session("a1"), "hi")
    index.close()
    assert rv.main(["--dest", str(tmp_path), "analyzed", "a1"]) == 0
    assert capsys.readouterr().out == "not analyzed: a1\n"
    run_id = fi.start_run(store[0], "transcript-analyze", "m", None, "{}")
    store[0].execute("INSERT INTO session_analyses (run_id, harness, native_id, goal, outcome,"
                     " summary, body, created_at) VALUES (?, 'claude', 'a1', 'g', 'completed',"
                     " 's', '{}', '2026-06-01T00:00:00Z')", (run_id,))
    store[0].commit()

    assert rv.main(["--dest", str(tmp_path), "analyzed", "a1"]) == 0

    assert capsys.readouterr().out == (
        f"Session a1 was already analyzed (run {run_id}, 2026-06-01T00:00:00Z). View it: "
        f"review.py render a1 --run-id {run_id}. To analyze it again, re-run with --re-analyze.\n")


def test_a_re_analysis_records_under_its_own_run_and_keeps_the_old_one(index, store, tmp_path,
                                                                        capsys):
    bad = analyzed_session(index)
    for outcome in ("partial", "failed"):
        run_id = fi.start_run(store[0], "transcript-analyze", "m", None, "{}")
        read_all(tmp_path, capsys, "a1", run_id)
        assert record_analysis(tmp_path, "a1", analysis(bad, "npm ERR! peer dep missing",
                                                        outcome=outcome), run_id) == 0

    rows = store[0].execute("SELECT outcome FROM session_analyses ORDER BY id").fetchall()
    assert rows == [("partial",), ("failed",)]
    capsys.readouterr()
    assert rv.main(["--dest", str(tmp_path), "analyzed", "a1"]) == 0
    assert f"(run {run_id}," in capsys.readouterr().out  # the newest analysis is the one named


def test_read_index_lists_the_sessions_subagent_transcripts(index, tmp_path, capsys):
    index.user(index.session("p1"), "go")
    index.assistant(index.session("sub1", kind="subagent", parent="p1"), "report")
    index.close()

    out = read(tmp_path, capsys, "p1", "--index")

    assert "subagent transcripts:" in out and "sub1" in out


def two_analyzed_sessions(index, store, tmp_path, capsys):
    ords = {}
    for name in ("t1", "t2"):
        s = index.session(name)
        ords[name] = index.call(s, "Bash", '{"command": "npm i"}', is_error=1,
                                result="npm ERR! peer dep missing") + 1
    index.close()
    run_id = fi.start_run(store[0], "transcript-analyze", "m", None, "{}")
    for name, ord_ in ords.items():
        read_all(tmp_path, capsys, name, run_id)
        record_analysis(tmp_path, name, analysis(ord_, "npm ERR! peer dep missing"), run_id)
    expand(tmp_path, capsys, "t1", ords["t1"], "--run-id", str(run_id))
    capsys.readouterr()


def test_themes_groups_problems_by_category_and_label(index, store, tmp_path, capsys):
    two_analyzed_sessions(index, store, tmp_path, capsys)

    assert rv.main(["--dest", str(tmp_path), "themes"]) == 0
    out = capsys.readouterr().out
    assert "sessions analyzed: 2" in out
    assert "repeat_failing_approach  reinstall-loop  2      2" in out


def test_themes_shows_a_problem_seen_in_one_session_by_default(index, store, tmp_path, capsys):
    bad = analyzed_session(index)
    run_id = fi.start_run(store[0], "transcript-analyze", "m", None, "{}")
    read_all(tmp_path, capsys, "a1", run_id)
    record_analysis(tmp_path, "a1", analysis(bad, "npm ERR! peer dep missing"), run_id)
    capsys.readouterr()

    rv.main(["--dest", str(tmp_path), "themes"])
    assert "reinstall-loop" in capsys.readouterr().out


def test_themes_run_id_scopes_to_one_batch(index, store, tmp_path, capsys):
    two_analyzed_sessions(index, store, tmp_path, capsys)
    other = fi.start_run(store[0], "transcript-analyze", "m", None, "{}")

    rv.main(["--dest", str(tmp_path), "themes", "--run-id", str(other)])
    assert "no recorded analyses in this scope" in capsys.readouterr().out


def test_themes_counts_expansions_per_session(index, store, tmp_path, capsys):
    two_analyzed_sessions(index, store, tmp_path, capsys)

    rv.main(["--dest", str(tmp_path), "themes"])
    assert "mean 0.5, max 1, none in 1 of 2" in capsys.readouterr().out


def family_analyzed(index, store, tmp_path, capsys, recs):
    """Main m1 with subagents s1 and s2 (s2 a subagent of s1), and main m2; each records one
    went_badly item labeled reinstall-loop and the recommendations `recs[name]`."""
    ords = {}
    for name, kind, parent in [("m1", "main", None), ("s1", "subagent", "m1"),
                               ("s2", "subagent", "s1"), ("m2", "main", None)]:
        s = index.session(name, kind=kind, parent=parent)
        ords[name] = index.call(s, "Bash", '{"command": "npm i"}', is_error=1,
                                result="npm ERR! peer dep missing") + 1
    index.close()
    run_id = fi.start_run(store[0], "transcript-analyze", "m", None, "{}")
    for name, ord_ in ords.items():
        read_all(tmp_path, capsys, name, run_id)
        assert record_analysis(tmp_path, name, analysis(
            ord_, "npm ERR! peer dep missing", recommendations=recs[name]), run_id) == 0
    capsys.readouterr()


def rec(text):
    return {"target": "prompt", "text": text, "fix": "the brief"}


def test_themes_counts_main_sessions_and_each_recommendation_once_per_main_session(
        index, store, tmp_path, capsys):
    """Sibling subagents pasting one text made it the top recommendation and their analyses
    counted as sessions (a 76-session run reported 434)."""
    same = [rec("Cap the report at 300 words.")]
    family_analyzed(index, store, tmp_path, capsys,
                    {"m1": same, "s1": same, "s2": same, "m2": []})

    rv.main(["--dest", str(tmp_path), "themes"])
    out = capsys.readouterr().out

    assert "sessions analyzed: 2 main sessions; 4 analyses, 2 of them subagent transcripts" in out
    assert "partial    2" in out  # outcomes of the two main sessions only
    assert "repeat_failing_approach  reinstall-loop  4      2" in out
    row = next(line for line in out.splitlines() if "Cap the report" in line)
    assert row.split()[:2] == ["prompt", "1"]


def test_themes_leaves_out_recommendations_that_change_nothing(index, store, tmp_path, capsys):
    family_analyzed(index, store, tmp_path, capsys, {
        "m1": [rec("The fast tier fits this lookup; no change.")],
        "s1": [rec("None needed; the brief was adequate.")],
        "s2": [rec("No change needed beyond a one-line reminder in the brief.")],
        "m2": [rec("Nothing to change")]})

    rv.main(["--dest", str(tmp_path), "themes"])
    out = capsys.readouterr().out

    assert "no change." not in out and "None needed" not in out and "Nothing to" not in out
    assert "No change needed beyond a one-line reminder" in out  # that one changes something


def badly(ord_, quote, category="repeat_failing_approach", label="reinstall-loop"):
    return [{"ord": ord_, "quote": quote, "note": "n", "category": category, "label": label,
             "severity": "medium"}]


def recorded_twice(index, store, tmp_path, capsys, second, expand_ord=None):
    """t1 recorded with reinstall-loop, then t2 recorded with went_badly `second(ord)`;
    returns record-analysis' stderr for t2."""
    ords = {}
    for name in ("t1", "t2"):
        s = index.session(name)
        ords[name] = index.call(s, "Bash", '{"command": "npm i"}', is_error=1,
                                result="npm ERR! peer dep missing") + 1
    index.close()
    run_id = fi.start_run(store[0], "transcript-analyze", "m", None, "{}")
    for name in ords:
        read_all(tmp_path, capsys, name, run_id)
    assert record_analysis(tmp_path, "t1", analysis(ords["t1"], "npm ERR! peer dep missing"),
                           run_id) == 0
    if expand_ord is not None:
        expand(tmp_path, capsys, "t2", expand_ord(ords["t2"]), "--run-id", str(run_id))
    capsys.readouterr()
    assert record_analysis(tmp_path, "t2", analysis(
        ords["t2"], "npm ERR! peer dep missing",
        went_badly=second(ords["t2"])), run_id) == 0  # a warning never refuses
    return capsys.readouterr().err


def test_record_analysis_warns_on_a_new_label_close_to_a_recorded_one(index, store, tmp_path,
                                                                      capsys):
    err = recorded_twice(index, store, tmp_path, capsys,
                         lambda o: badly(o, "npm ERR! peer dep missing", label="reinstall-loops"))

    assert "new label 'reinstall-loops' is close to existing reinstall-loop" in err


def test_record_analysis_is_quiet_on_a_reused_or_unrelated_label(index, store, tmp_path, capsys):
    err = recorded_twice(index, store, tmp_path, capsys,
                         lambda o: badly(o, "npm ERR! peer dep missing", label="secret-in-log"))

    assert err == ""


def test_record_analysis_warns_on_a_label_recorded_under_another_category(index, store, tmp_path,
                                                                         capsys):
    err = recorded_twice(index, store, tmp_path, capsys,
                         lambda o: badly(o, "npm ERR! peer dep missing", category="tool_misuse"))

    assert ("label 'reinstall-loop' is recorded under repeat_failing_approach (1), not "
            "tool_misuse") in err


def test_record_analysis_warns_on_an_unverified_claim_with_no_expand_near_it(index, store,
                                                                            tmp_path, capsys):
    err = recorded_twice(index, store, tmp_path, capsys, lambda o: badly(
        o, "npm ERR! peer dep missing", category="unverified_claim", label="claim"))

    assert "unverified_claim at ord" in err and "logged no expand within 10 ords" in err


def test_record_analysis_accepts_an_unverified_claim_whose_evidence_was_expanded(
        index, store, tmp_path, capsys):
    err = recorded_twice(index, store, tmp_path, capsys, lambda o: badly(
        o, "npm ERR! peer dep missing", category="unverified_claim", label="claim"),
        expand_ord=lambda o: o - 1)

    assert "unverified_claim" not in err


def test_labels_lists_recorded_labels_by_use_and_category(index, store, tmp_path, capsys):
    recorded_twice(index, store, tmp_path, capsys,
                   lambda o: badly(o, "npm ERR! peer dep missing", category="tool_misuse"))

    assert rv.main(["--dest", str(tmp_path), "labels"]) == 0
    out = capsys.readouterr().out
    assert "reinstall-loop  repeat_failing_approach  1" in out
    assert "reinstall-loop  tool_misuse              1" in out
    rv.main(["--dest", str(tmp_path), "labels", "--category", "tool_misuse"])
    assert "repeat_failing_approach" not in capsys.readouterr().out


# ---------------------------------------------------------------------- learn


def review_flag(store, native_id, category, ord_, harness="claude"):
    conn, run_id = store
    conn.execute(
        "INSERT INTO review_flags (run_id, harness, native_id, category, present, confidence,"
        " evidence_ord, created_at) VALUES (?, ?, ?, ?, 1, 'high', ?, 'now')",
        (run_id, harness, native_id, category, ord_),
    )
    conn.commit()


def learn_queue(tmp_path, capsys, *extra):
    assert rv.main(["--dest", str(tmp_path), "learn-queue", "--json", *extra]) == 0
    return [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.strip()]


def git_checkout(path: Path, origin: str) -> Path:
    path.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    subprocess.run(["git", "-C", str(path), "remote", "add", "origin", origin], check=True)
    return path


def lesson(ord_, **overrides):
    entry = {"repo": "acme/widgets", "home": "rule", "label": "read-lockfile-first",
             "statement": "Read the lockfile before reinstalling after a peer-dep error.",
             "ord": ord_, "quote": "read the lockfile", "note": "the user had to say it"}
    entry.update(overrides)
    return entry


def record_lessons(tmp_path, session, lessons, run_id):
    path = tmp_path / "lessons.json"
    path.write_text(json.dumps({"lessons": lessons}), encoding="utf-8")
    return rv.main(["--dest", str(tmp_path), "record-lessons", session, "--run-id",
                    str(run_id), "--file", str(path)])


def corrected_session(index, name, **session):
    s = index.session(name, **session)
    index.user(s, "fix the install")
    return index.user(s, "no, read the lockfile")


def learn_run(store):
    return fi.start_run(store[0], "transcript-learn", "m", None, "{}")


def lessons(tmp_path, capsys, *extra):
    assert rv.main(["--dest", str(tmp_path), "lessons", "--json", *extra]) == 0
    return [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.strip()]


def test_learn_queue_ranks_review_findings_above_a_bare_correction(index, store, tmp_path, capsys):
    corrected_session(index, "bare")
    corrected_session(index, "judged")
    index.session("quiet")
    index.close()
    review_flag(store, "judged", "repeat_failing_approach", 2)

    rows = learn_queue(tmp_path, capsys)

    assert [(r["native_id"], r["why"]) for r in rows] == [
        ("judged", "correction,repeat_failing_approach"), ("bare", "correction")]


def test_learn_queue_ignores_review_categories_that_teach_no_lesson(index, store, tmp_path, capsys):
    s = index.session("leaky")
    index.assistant(s, "token is abc")
    index.close()
    review_flag(store, "leaky", "secret_exposure", 1)

    assert learn_queue(tmp_path, capsys) == []


@pytest.mark.parametrize("category", ["unverified_claim", "stopped_short", "boundary_workaround"])
def test_learn_queue_counts_a_behavior_problem_as_a_lesson(index, store, tmp_path, capsys, category):
    index.assistant(index.session("claimed"), "all tests pass")
    index.close()
    review_flag(store, "claimed", category, 1)

    assert [(r["native_id"], r["why"]) for r in learn_queue(tmp_path, capsys)] == [
        ("claimed", category)]


def test_learn_queue_attributes_a_worktree_path_to_the_main_checkouts_origin(
        index, store, tmp_path, capsys):
    repo = git_checkout(tmp_path / "src/widgets", "git@github.com:acme/widgets.git")
    s = index.session("w1")
    index.user(s, "no, read the lockfile")
    index.call(s, "Edit", json.dumps({"file_path": f"{repo}/.claude/worktrees/fix-x/a.py"}))
    index.close()

    (row,) = learn_queue(tmp_path, capsys)

    assert row["repo"] == "acme/widgets"


def test_learn_queue_attributes_cd_and_dash_c_targets(index, store, tmp_path, capsys):
    widgets = git_checkout(tmp_path / "widgets", "https://github.com/acme/widgets")
    gadgets = git_checkout(tmp_path / "gadgets", "https://github.com/acme/gadgets.git")
    s = index.session("w2")
    index.user(s, "no, wrong repo")
    for command in (f"cd {widgets} && make", f"git -C {widgets}/sub status", f"cd {gadgets}"):
        index.call(s, "Bash", json.dumps({"command": command}))
    index.close()

    (row,) = learn_queue(tmp_path, capsys)

    assert (row["repo"], row["other_repos"]) == ("acme/widgets", ["acme/gadgets"])


def test_learn_queue_map_rewrites_a_dev_container_path(index, store, tmp_path, capsys):
    git_checkout(tmp_path / "repos/widgets", "git@github.com:acme/widgets.git")
    s = index.session("w3")
    index.user(s, "no, read the lockfile")
    index.call(s, "Read", json.dumps({"file_path": "/workspaces/widgets/a.py"}))
    index.close()

    (row,) = learn_queue(tmp_path, capsys, "--map", f"/workspaces={tmp_path / 'repos'}")

    assert row["repo"] == "acme/widgets"


def test_learn_queue_repo_filter_and_unattributed_marker(index, store, tmp_path, capsys):
    repo = git_checkout(tmp_path / "widgets", "git@github.com:acme/widgets.git")
    attributed = index.session("in-repo")
    index.user(attributed, "no, read the lockfile")
    index.call(attributed, "Read", json.dumps({"file_path": f"{repo}/a.py"}))
    corrected_session(index, "nowhere")
    index.close()

    assert {r["native_id"]: r["repo"] for r in learn_queue(tmp_path, capsys)} == {
        "in-repo": "acme/widgets", "nowhere": "-"}
    assert [r["native_id"] for r in learn_queue(tmp_path, capsys, "--repo", "acme/widgets")] == [
        "in-repo"]


def test_learn_queue_unlearned_skips_mined_sessions(index, store, tmp_path, capsys):
    corrected_session(index, "mined")
    corrected_session(index, "fresh")
    index.close()
    assert record_lessons(tmp_path, "mined", [], learn_run(store)) == 0
    capsys.readouterr()

    rows = learn_queue(tmp_path, capsys, "--unlearned")

    assert [r["native_id"] for r in rows] == ["fresh"]


def test_record_lessons_stores_a_valid_lesson(index, store, tmp_path, capsys):
    ord_ = corrected_session(index, "l1")
    index.close()

    assert record_lessons(tmp_path, "l1", [lesson(ord_)],
                          learn_run(store)) == 0
    assert "recorded 1 lesson(s)" in capsys.readouterr().out


@pytest.mark.parametrize("override, message", [
    ({"home": "readme"}, "home must be one of"),
    ({"repo": "widgets"}, "repo must be owner/name"),
    ({"label": "Read Lockfile"}, "label must be kebab-case"),
    ({"quote": "an invented line"}, "quote is not in message"),
    ({"statement": ""}, "statement"),
])
def test_record_lessons_rejects_a_bad_lesson(index, store, tmp_path, capsys, override, message):
    ord_ = corrected_session(index, "l2")
    index.close()

    code = record_lessons(tmp_path, "l2", [lesson(ord_, **override)],
                          learn_run(store))

    assert code == 2 and message in capsys.readouterr().err


def test_record_lessons_rejects_the_same_lesson_twice_in_one_session(index, store, tmp_path, capsys):
    ord_ = corrected_session(index, "l3")
    index.close()
    twice = [lesson(ord_)] * 2

    assert record_lessons(tmp_path, "l3", twice, learn_run(store)) == 2
    assert "appears twice" in capsys.readouterr().err


def test_lessons_groups_the_same_lesson_across_sessions(index, store, tmp_path, capsys):
    ords = {name: corrected_session(index, name) for name in ("g1", "g2")}
    index.close()
    run_id = learn_run(store)
    for name, ord_ in ords.items():
        record_lessons(tmp_path, name, [lesson(ord_)], run_id)
    capsys.readouterr()

    (cluster,) = lessons(tmp_path, capsys)

    assert (cluster["repo"], cluster["label"], cluster["sessions"], cluster["status"]) == (
        "acme/widgets", "read-lockfile-first", 2, None)


def test_lesson_status_closes_a_lesson_for_open(index, store, tmp_path, capsys):
    ord_ = corrected_session(index, "o1")
    index.close()
    record_lessons(tmp_path, "o1", [lesson(ord_)], learn_run(store))
    url = "https://github.com/acme/widgets/pull/7"

    assert rv.main(["--dest", str(tmp_path), "lesson-status", "--repo", "acme/widgets",
                    "--label", "read-lockfile-first", "--status", "applied",
                    "--pr-url", url]) == 0
    capsys.readouterr()
    assert lessons(tmp_path, capsys, "--open") == []
    assert lessons(tmp_path, capsys)[0]["pr_url"] == url


def lesson_outcome(store, status, created_at):
    store[0].execute(
        "INSERT INTO lesson_outcomes (repo, label, status, created_at)"
        " VALUES ('acme/widgets', 'read-lockfile-first', ?, ?)", (status, created_at))
    store[0].commit()


@pytest.mark.parametrize("status, repeats", [
    ("applied", 1), ("duplicate", 1), ("rejected", 0), ("stale", 0)])
def test_lessons_repeated_lists_a_lesson_seen_again_after_its_fix(
        index, store, tmp_path, capsys, status, repeats):
    ords = {name: corrected_session(index, name, started_at=f"2026-01-{day}T00:00:00.000Z")
            for name, day in (("before", "01"), ("after", "20"))}
    index.close()
    run_id = learn_run(store)
    for name, ord_ in ords.items():
        record_lessons(tmp_path, name, [lesson(ord_)], run_id)
    lesson_outcome(store, status, "2026-01-10T00:00:00Z")
    capsys.readouterr()

    assert [c["repeats"] for c in lessons(tmp_path, capsys)] == [repeats]
    assert len(lessons(tmp_path, capsys, "--repeated")) == repeats


def test_a_second_fix_restarts_the_repeat_count(index, store, tmp_path, capsys):
    ord_ = corrected_session(index, "again", started_at="2026-01-20T00:00:00.000Z")
    index.close()
    record_lessons(tmp_path, "again", [lesson(ord_)], learn_run(store))
    lesson_outcome(store, "applied", "2026-01-10T00:00:00Z")
    lesson_outcome(store, "applied", "2026-02-01T00:00:00Z")
    capsys.readouterr()

    assert lessons(tmp_path, capsys, "--repeated") == []


def test_lesson_status_refuses_an_unknown_lesson(index, store, tmp_path, capsys):
    index.close()

    assert rv.main(["--dest", str(tmp_path), "lesson-status", "--repo", "acme/widgets",
                    "--label", "nope", "--status", "applied"]) == 2
    assert "no recorded lesson" in capsys.readouterr().err


def test_view_keeps_a_window_around_review_evidence(index, store, tmp_path, capsys):
    s = index.session("v6")
    index.user(s, "start")
    for i in range(80):
        index.call(s, "Read", '{"path": "p%d"}' % i, result="head %d" % i)
    said = index.user(s, "no, use the make target instead")
    for i in range(80):
        index.call(s, "Read", '{"path": "q%d"}' % i, result="tail %d" % i)
    index.close()
    review_flag(store, "v6", "user_correction", said)

    out = view(tmp_path, capsys, "v6", "--budget", "2000")

    assert "no, use the make target instead" in out


def test_record_lessons_accepts_a_fix_in_the_repos_own_tool(index, store, tmp_path, capsys):
    ord_ = corrected_session(index, "t1")
    index.close()

    assert record_lessons(tmp_path, "t1", [{**lesson(ord_), "home": "tool"}],
                          learn_run(store)) == 0
    capsys.readouterr()

    assert lessons(tmp_path, capsys)[0]["homes"] == {"tool": 1}


def test_the_learn_skill_example_is_one_record_lessons_accepts(index, store, tmp_path, capsys):
    skill = (MODULE / "skills/transcript-learn/SKILL.md").read_text(encoding="utf-8")
    payload = json.loads(skill.split("```json\n", 1)[1].split("```", 1)[0])
    s = index.session("ex")
    for item in payload["lessons"]:  # the example names its own ords
        index.conn.execute(
            "INSERT INTO messages (session_id, ord, on_main_path, role, text)"
            " VALUES (?, ?, 1, 'user', ?)", (s, item["ord"], item["quote"]),
        )
    index.close()

    assert record_lessons(tmp_path, "ex", payload["lessons"], learn_run(store)) == 0


def test_view_keeps_a_window_around_a_correction_without_any_findings(index, tmp_path, capsys):
    s = index.session("v7")
    index.user(s, "start")
    for i in range(80):
        index.call(s, "Read", '{"path": "p%d"}' % i, result="head %d" % i)
    index.user(s, "no, that's the wrong file again")
    for i in range(80):
        index.call(s, "Read", '{"path": "q%d"}' % i, result="tail %d" % i)
    index.close()

    out = view(tmp_path, capsys, "v7", "--budget", "2000")

    assert "no, that's the wrong file again" in out


# --------------------------------------------------- read: what a deep reader needs


def test_read_shows_a_slash_command_as_name_and_args(index, tmp_path, capsys):
    s = index.session("w1")
    index.user(s, "<command-message>x</command-message><command-name>/oncall</command-name>"
                  "<command-args>bugs</command-args>")
    index.close()

    assert "USER /oncall bugs" in read(tmp_path, capsys, "w1")


def test_read_shows_a_skill_body_as_one_line(index, tmp_path, capsys):
    s = index.session("w2")
    index.system(s, "Base directory for this skill: /x/skills/oncall\n" + "body " * 5000)
    index.close()

    out = read(tmp_path, capsys, "w2")
    assert "SKILL loaded oncall (25,0" in out and "body body" not in out


def test_read_marks_a_compaction_with_its_current_work(index, tmp_path, capsys):
    s = index.session("w3")
    index.system(s, "This session is being continued from a previous conversation.\n"
                    "8. Current Work:\n   Running the e2e matrix.\n9. Optional Next Step:\n   x")
    index.close()

    out = read(tmp_path, capsys, "w3")
    assert "COMPACTION" in out and "Its current work: Running the e2e matrix." in out
    assert "compactions at ords: 1" in out


def test_read_names_the_output_style_in_the_header_and_hides_its_text(index, tmp_path, capsys):
    s = index.session("w5")
    index.system(s, "Output style: Terse Mode\n\n" + "Answer in one line. " * 10)
    index.close()

    out = read(tmp_path, capsys, "w5")
    assert "output style (expand its ord for the text): Terse Mode [1]" in out
    assert "OUTPUT STYLE Terse Mode in effect" in out and "Answer in one line" not in out


def test_read_shows_a_hook_hint_as_a_short_hook_line(index, tmp_path, capsys):
    s = index.session("w6")
    index.system(s, "PreToolUse:Bash hook additional context: capture the exit code " + "x" * 250
                 + " or run it alone " + "z" * 400)
    index.close()

    out = read(tmp_path, capsys, "w6")
    assert "or run it alone" in out and "z" * 200 not in out  # the way out follows the rule
    assert "HOOK PreToolUse:Bash capture" in out
    assert "SYSTEM PreToolUse" not in out


@pytest.fixture
def delegated(index, tmp_path, capsys):
    s = index.session("w4")
    index.call(s, "Agent", json.dumps({"prompt": "Review the diff for reuse."}),
               result="Async agent launched successfully. agentId: abc")
    index.system(s, 'Another Claude session sent a message:\n<agent-message from="abc">\n'
                    "[Subagent hand-back] Preamble. The report follows:\n  Found 2 reuse issues."
                    "\n</agent-message>\nThat other session is an agent. Trailer text.")
    sub = index.session("agent-abc", kind="subagent", parent="w4")
    index.user(sub, "Review the diff for reuse.")
    index.call(sub, "Read", '{"file_path": "a.py"}', result="code")
    index.close()
    return read(tmp_path, capsys, "w4")


def test_read_collapses_a_background_launch_notice(delegated):
    assert "launched in background" in delegated and "agentId" not in delegated


def test_read_shows_a_subagent_report_without_harness_framing(delegated):
    assert "SUBAGENT REPORT from agent-abc Found 2 reuse issues." in delegated
    assert "Preamble" not in delegated and "Trailer text" not in delegated


def test_read_links_a_dispatch_to_its_subagent_session(delegated):
    assert "CALL Agent Review the diff for reuse. ⤷ subagent agent-abc: 1 calls (Read 1)" in delegated


def test_read_never_cuts_a_final_report(index, tmp_path, capsys):
    s = index.session("w5")
    index.call(s, "StructuredOutput", json.dumps({"findings": [{"title": "t" * 9000, "id": "CC-9"}]}))
    index.close()

    out = read(tmp_path, capsys, "w5", "--page-chars", "100000")
    assert "CC-9" in out and "…[" not in out


def test_read_keeps_the_head_and_tail_of_a_long_assistant_turn(index, tmp_path, capsys):
    s = index.session("w6")
    index.assistant(s, "HEAD " + "x" * 5000 + " DECISIONS: pick A or B")
    index.assistant(s, "last")
    index.close()

    out = read(tmp_path, capsys, "w6", "--assistant-chars", "1000")
    assert "HEAD" in out and "DECISIONS: pick A or B" in out and "chars omitted" in out


def test_read_header_lists_commits_and_pushes(index, tmp_path, capsys):
    s = index.session("w7")
    index.call(s, "Bash", json.dumps({"command": "cd /w && git commit -m fix && git push origin b"}))
    index.close()

    assert "[1] git commit -m fix + git push origin b" in read(tmp_path, capsys, "w7")


@pytest.fixture
def looping(index):
    s = index.session("w8")
    for _ in range(4):
        index.user(s, "<command-name>/oncall</command-name><command-args>bugs</command-args>")
        index.call(s, "Bash", '{"command": "check"}', result="ok")
        index.assistant(s, "pass empty " + "z" * 400)
    for _ in range(3):
        index.user(s, "yes")
        index.assistant(s, "done")
    index.close()


def test_auto_mode_outlines_and_folds_only_scripted_turns(looping, tmp_path, capsys):
    out = read(tmp_path, capsys, "w8", "--mode", "auto", "--budget", "500")
    assert "mode=outline" in out
    assert "LOOP 4 scripted turns (/oncall bugs ×4): 4 calls, 0 errors" in out
    assert out.count("USER yes") == 3  # human replies are never folded


def test_read_all_wraps_long_lines_and_loses_nothing(index, tmp_path, capsys):
    s = index.session("w9")
    index.assistant(s, "y" * 9000)
    index.close()

    out = read(tmp_path, capsys, "w9", "--all")
    assert max(len(line) for line in out.splitlines()) <= rv.WRAP_CHARS + 6
    assert "y" * 9000 in out.replace("\n    ↪ ", "")


def test_read_all_logs_every_page_for_a_run(index, store, tmp_path, capsys):
    bad = analyzed_session(index, pages_of_text=3)
    run_id = fi.start_run(store[0], "transcript-analyze", "m", None, "{}")
    read(tmp_path, capsys, "a1", "--all", "--page-chars", "3000", "--run-id", str(run_id))

    assert record_analysis(tmp_path, "a1", analysis(bad, "npm ERR! peer dep missing"), run_id) == 0


# --------------------------------------------------------------------- corpus

def test_corpus_refuses_to_write_inside_a_git_worktree(tmp_path):
    repo = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    with pytest.raises(SystemExit):
        cp.write_private(repo / "out" / "s.txt", "private")


# ------------------------------------------------------------------ mine queue


def mine_index(index):
    """old and new are queueable; the rest are each left out for one reason."""
    for name, ended in [("old", "2026-06-01T10:00:00Z"), ("new", "2026-06-03T10:00:00Z")]:
        s = index.session(name, started_at="2026-05-01T00:00:00Z", ended_at=ended)
        index.user(s, "fix the bug"); index.assistant(s, "on it"); index.user(s, "thanks")
    index.session("sub1", kind="subagent", parent="old")
    index.assistant(index.session("sub2", kind="subagent", parent="old"), "report")
    login = index.session("login", ended_at="2026-06-02T00:00:00Z")
    index.user(login, "/login"); index.user(login, "/login")
    one = index.session("one-turn", ended_at="2026-06-02T00:00:00Z")
    index.user(one, "hi"); index.assistant(one, "hello")
    live = index.session("live", ended_at="2999-01-01T00:00:00Z")
    index.user(live, "a"); index.assistant(live, "b"); index.user(live, "c")
    index.close()


def mine(index, capsys, *args):
    assert cp.main(["--dest", str(index.root), *args]) == 0
    return capsys.readouterr().out


def mine_plan(index, capsys, *args):
    return mine(index, capsys, "mine-plan", "--run", "d", "--model", "m", "--agent", "agy",
                "--days", "all", *args)


def analyzed_at(index, native_id, created_at, run_id=None):
    conn = fi.open_findings(index.root)
    run_id = run_id or fi.start_run(conn, "transcript-analyze", "m", None, "{}")
    conn.execute("INSERT INTO session_analyses (run_id, harness, native_id, goal, outcome,"
                 " summary, body, created_at) VALUES (?, 'claude', ?, 'g', 'completed', 's',"
                 " '{}', ?)", (run_id, native_id, created_at))
    conn.commit()


def test_mine_plan_queues_by_last_activity_and_skips_idle_short_and_live_sessions(index, capsys):
    mine_index(index)

    out = mine_plan(index, capsys)

    rows = fi.open_findings(index.root).execute(
        "SELECT native_id, human_turns, subagent_count FROM mine_queue ORDER BY position").fetchall()
    assert rows == [("new", 2, 0), ("old", 2, 2)]  # ended_at, not started_at, orders them
    assert fi.open_findings(index.root).execute(
        "SELECT model, agent FROM runs WHERE skill = 'transcript-mine'").fetchall() == [("m", "agy")]
    assert "1 no assistant turn" in out and "1 under 2 human turns" in out


def test_mine_plan_queues_a_duplicate_native_id_once_from_its_lowest_id_copy(index, capsys):
    """A session indexed twice (its raw transcript exists in two project copies) must not
    crash mine_queue's UNIQUE(run, harness, native_id) key (repro: real index, 2026-12-20,
    two duplicate pairs in a 12-day window). The lowest session id's copy is queued, as in
    sweep."""
    for turns in (3, 2):  # the first copy is the full one; the second a shorter fragment
        s = index.session("dup", ended_at="2026-06-01T10:00:00Z")
        for _ in range(turns):
            index.user(s, "fix it"); index.assistant(s, "done")
    index.close()

    assert "queued 1 " in mine_plan(index, capsys)
    assert fi.open_findings(index.root).execute(
        "SELECT native_id, human_turns FROM mine_queue").fetchall() == [("dup", 3)]


def test_mine_plan_window_is_days_back_from_now(index, capsys):
    mine_index(index)

    assert "queued 0" in mine_plan(index, capsys, "--days", "7")


def test_mine_plan_skips_analyzed_sessions_and_requeues_stale_ones(index, capsys):
    mine_index(index)
    analyzed_at(index, "old", "2026-05-31T00:00:00Z")  # before old's last activity: stale
    analyzed_at(index, "new", "2026-06-04T00:00:00Z")

    out = mine_plan(index, capsys)

    assert "queued 1 (1 re-queued as stale)" in out
    assert ("1 sessions in the window were already analyzed and were skipped; re-run with"
            " --re-analyze to include them.") in out
    assert mine(index, capsys, "mine-next", "--run", "d") == "old\tw\t2\t1\t-\t-\tfull\t1\n"  # redo


def test_mine_plan_re_analyze_queues_analyzed_sessions_and_marks_them(index, capsys):
    mine_index(index)
    analyzed_at(index, "new", "2026-06-04T00:00:00Z")

    out = mine_plan(index, capsys, "--re-analyze")

    assert "queued 2" in out and "already analyzed" not in out
    assert mine(index, capsys, "mine-next", "--run", "d", "--n", "2") == \
        "new\tw\t0\t1\t-\t-\tfull\t1\nold\tw\t2\t0\t-\t-\tfull\t1\n"


def test_mine_plan_refuses_an_existing_run(index, capsys):
    mine_index(index)
    mine_plan(index, capsys)

    with pytest.raises(SystemExit, match="exists"):
        cp.main(["--dest", str(index.root), "mine-plan", "--run", "d", "--model", "m",
                 "--agent", "agy"])


def test_mine_next_claims_in_order_and_skips_claimed_and_done(index, capsys):
    mine_index(index)
    mine_plan(index, capsys)

    assert mine(index, capsys, "mine-next", "--run", "d") == "new\tw\t0\t0\t-\t-\tfull\t1\n"
    assert mine(index, capsys, "mine-next", "--run", "d", "--n", "5") == "old\tw\t2\t0\t-\t-\tfull\t1\n"
    assert mine(index, capsys, "mine-next", "--run", "d") == ""
    run_id = fi.open_findings(index.root).execute("SELECT run_id FROM mine_queue").fetchone()[0]
    analyzed_at(index, "new", "2026-06-04T00:00:00Z", run_id)
    assert mine(index, capsys, "mine-next", "--run", "d", "--reclaim") == "old\tw\t2\t0\t-\t-\tfull\t1\n"


def test_mine_plan_queues_flagged_sessions_first_and_mine_next_names_flags_and_anchors(
        index, store, capsys):
    """The sweep and review flags fed nothing into mining; a flagged session now goes first
    and its reader is told what was flagged and which ords to start from."""
    new = index.session("new", ended_at="2026-06-03T10:00:00Z")
    index.user(new, "fix it"); index.assistant(new, "done"); index.user(new, "thanks")
    s = index.session("flagged", ended_at="2026-05-20T00:00:00Z")
    index.user(s, "deploy it")
    bad = index.call(s, "Bash", '{"command": "deploy"}', is_error=1, result="denied")
    index.user(s, "try again")
    index.close()
    message_id = index_message_id(index.root, "flagged", bad)
    sweep_flag(store, "claude", "flagged", evidence=[{"message_id": message_id}])
    review_flag(store, "flagged", "user_correction", bad + 2)

    out = mine_plan(index, capsys)

    assert "1 queued first for sweep/review flags" in out
    assert mine(index, capsys, "mine-next", "--run", "d", "--n", "2") == (
        f"flagged\tw\t0\t0\ttool_error,user_correction\t{bad},{bad + 2}\tfull\t1\n"
        "new\tw\t0\t0\t-\t-\tfull\t1\n")  # the oldest activity, first for its flags
    brief = mine(index, capsys, "mine-next", "--run", "d", "--reclaim", "--n", "2", "--brief")
    assert (f"Flagged by the sweep and review: tool_error,user_correction, at ords {bad},{bad + 2}"
            in brief)
    assert brief.count("Flagged by") == 1  # the unflagged session's brief drops the line


def index_message_id(root, native_id, ord_):
    conn = sqlite3.connect(root / "transcripts.db")
    try:
        return conn.execute("SELECT m.id FROM messages m JOIN sessions s ON s.id = m.session_id"
                            " WHERE s.native_id = ? AND m.ord = ?", (native_id, ord_)).fetchone()[0]
    finally:
        conn.close()


def test_mine_status_counts_and_lists_claims_without_an_analysis(index, capsys):
    mine_index(index)
    mine_plan(index, capsys)
    mine(index, capsys, "mine-next", "--run", "d", "--n", "2")
    run_id = fi.open_findings(index.root).execute("SELECT run_id FROM mine_queue").fetchone()[0]
    analyzed_at(index, "old", "2026-06-04T00:00:00Z", run_id)

    out = mine(index, capsys, "mine-status", "--run", "d")

    assert out == (f"run d (run id {run_id}): queued 2, claimed 2, done 1, unclaimed 0\n"
                   "claimed, no analysis: new\n")


# ------------------------------------------------------------- anchors and threads


@pytest.fixture
def anchored(index, tmp_path, capsys):
    s = index.session("an1")
    index.user(s, "fix the flaky test")
    index.assistant(s, "Fixed it. All 12 tests pass now.")
    index.user(s, "no, don't touch the fixture")
    index.user(s, "[Request interrupted by user]")
    index.user(s, "commit and push")
    index.call(s, "Bash", json.dumps({"command": "git commit -m x && git push origin b"}))
    index.close()
    assert cp.main(["--dest", str(tmp_path), "anchors"]) == 0
    return capsys.readouterr().out


def test_anchors_lists_a_correction(anchored):
    assert "correction  no, don't touch the fixture" in anchored


def test_turns_writes_what_the_human_typed_and_prints_only_the_path(index, tmp_path, capsys):
    s = index.session("t1")
    index.user(s, "wire up the login")
    index.assistant(s, "I pointed it at the staging host.")
    index.user(s, "shouldn't that be the one in the cluster")
    index.user(s, "<system-reminder>injected</system-reminder>")
    index.user(s, "x" * (cp.TURN_CHARS + 1))
    index.user(index.session("s1", kind="subagent"), "a brief, not a human")
    index.close()

    assert cp.main(["--dest", str(tmp_path), "turns"]) == 0

    out = capsys.readouterr().out
    path = rv.Path(out.rstrip().rsplit(": ", 1)[1])
    turns = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert out.startswith("2 typed messages in 1 sessions (1 over 600 characters left out): ")
    assert "cluster" not in out
    assert [(t["n"], t["session"], t["before"], t["user"]) for t in turns] == [
        (1, "t1", "", "wire up the login"),
        (2, "t1", "I pointed it at the staging host.", "shouldn't that be the one in the cluster")]


def test_anchors_lists_an_interrupt(anchored):
    assert "interrupt" in anchored


def test_anchors_lists_a_claim(anchored):
    assert "claim" in anchored and "All 12 tests pass" in anchored


def test_anchors_pairs_a_push_with_the_human_turn_before_it(anchored):
    assert "push        after [5] commit and push" in anchored


def test_read_around_shows_only_the_window(index, tmp_path, capsys):
    s = index.session("ar1")
    for i in range(30):
        index.user(s, f"turn {i}")
    index.close()

    out = read(tmp_path, capsys, "ar1", "--around", "15", "--window", "2")
    assert "[13] USER turn 12" in out and "[17] USER turn 16" in out
    assert "[12] USER" not in out and "[18] USER" not in out


def test_thread_lists_sessions_mentioning_a_term_in_time_order(index, tmp_path, capsys):
    later = index.session("th2", started_at="2026-06-03T00:00:00Z")
    index.user(later, "/clear"); index.user(later, "merge PR 4242 now that it is green")
    earlier = index.session("th1", started_at="2026-06-01T00:00:00Z")
    index.user(earlier, "open a PR for the cache fix")
    index.assistant(earlier, "Opened PR 4242.")
    index.session("th3")
    index.close()
    tr.build_fts(tmp_path)

    assert cp.main(["--dest", str(tmp_path), "thread", "4242"]) == 0
    out = capsys.readouterr().out
    assert out.index("th1") < out.index("th2") and "th3" not in out
    assert "open a PR for the cache fix" in out
    assert "merge PR 4242 now that it is green" in out  # a bare /clear is not the request
    assert "not shown" not in out

    assert cp.main(["--dest", str(tmp_path), "thread", "4242", "--limit", "1"]) == 0
    out = capsys.readouterr().out
    assert "th2" not in out and "1 later sessions not shown; --limit 2 shows all" in out


# ------------------------------------------------- mine orchestration and reader hygiene


def test_read_default_page_fits_claude_codes_inline_output(index, tmp_path, capsys):
    """Claude Code shows ~30,000 chars of Bash output inline; a page plus header must fit."""
    s = index.session("big")
    for i in range(14):
        index.assistant(s, f"step {i} " + "x" * 1990)  # ~28,000 chars: one page at 30,000
    index.close()

    assert "pages=2 at --page-chars 26000" in read(tmp_path, capsys, "big", "--index")
    assert len(read(tmp_path, capsys, "big", "--page", "1")) < 30000


def test_read_out_writes_the_page_into_the_sessions_own_dir(index, store, tmp_path, capsys):
    analyzed_session(index, pages_of_text=3)
    run_id = fi.start_run(store[0], "transcript-analyze", "m", None, "{}")

    out = read(tmp_path, capsys, "a1", "--page", "2", "--page-chars", "3000", "--run-id",
               str(run_id), "--out")

    path = tmp_path / "work" / f"run-{run_id}" / "a1" / "pages" / "p2.txt"
    assert str(path) in out and "(next: --page 3)" in out and "thinking" not in out
    assert "page 2/" in path.read_text(encoding="utf-8")
    assert store[0].execute("SELECT page FROM analysis_access").fetchall() == [(2,)]


def test_read_out_needs_a_run_id(index, tmp_path, capsys):
    analyzed_session(index)

    assert rv.main(["--dest", str(tmp_path), "read", "a1", "--out"]) == 2
    assert "needs --run-id" in capsys.readouterr().err


def test_analyzed_with_run_id_fails_unless_every_session_has_an_analysis_in_it(
        index, store, tmp_path, capsys):
    for name in ("p1", "sub1"):
        index.user(index.session(name), "hi")
    index.close()
    run_id, other = (fi.start_run(store[0], "transcript-analyze", "m", None, "{}") for _ in "ab")
    for name, run in (("p1", run_id), ("sub1", other)):
        store[0].execute("INSERT INTO session_analyses (run_id, harness, native_id, goal, outcome,"
                         " summary, body, created_at) VALUES (?, 'claude', ?, 'g', 'completed',"
                         " 's', '{}', 'now')", (run, name))
    store[0].commit()

    assert rv.main(["--dest", str(tmp_path), "analyzed", "p1", "sub1", "--run-id",
                    str(run_id)]) == 1
    out = capsys.readouterr().out
    assert out.startswith(f"Session p1 was already analyzed (run {run_id},")
    assert out.endswith(f"not analyzed: sub1 in run {run_id}\n")
    assert rv.main(["--dest", str(tmp_path), "analyzed", "p1", "--run-id", str(run_id)]) == 0


def delegated_analysis(index, store, tmp_path, capsys):
    s = index.session("d1")
    index.user(s, "fix the build")
    brief = index.call(s, "Agent", '{"prompt": "Find out why npm install fails"}', result="done")
    index.close()
    run_id = fi.start_run(store[0], "transcript-analyze", "m", None, "{}")
    read_all(tmp_path, capsys, "d1", run_id)
    payload = analysis(1, "fix the build")
    payload["delegation"] = {"brief_quality": "poor", "items": [
        {"ord": brief, "quote": "Find out why npm install fails", "note": "no error text given",
         "kind": "weak_brief"}]}
    return run_id, payload


def test_record_analysis_stores_and_renders_a_delegation_section(index, store, tmp_path, capsys):
    run_id, payload = delegated_analysis(index, store, tmp_path, capsys)

    assert record_analysis(tmp_path, "d1", payload, run_id) == 0
    out = rendered(tmp_path, capsys, "d1", "--run-id", str(run_id))
    assert "## Delegation\n- briefs: poor\n- weak_brief [2] no error text given" in out


@pytest.mark.parametrize("change, message", [
    ({"kind": "bad_vibes"}, "kind must be one of"),
    ({"quote": "not in the brief"}, "quote is not in message"),
])
def test_record_analysis_refuses_a_bad_delegation_item(index, store, tmp_path, capsys, change,
                                                       message):
    run_id, payload = delegated_analysis(index, store, tmp_path, capsys)
    payload["delegation"]["items"][0].update(change)

    assert record_analysis(tmp_path, "d1", payload, run_id) == 2
    assert message in capsys.readouterr().err


def test_learn_queue_run_id_ranks_one_runs_analyses_by_lesson_issues(index, store, tmp_path,
                                                                     capsys):
    for name in ("one", "two", "low", "elsewhere"):
        corrected_session(index, name)
    index.close()
    run_id, other = (fi.start_run(store[0], "transcript-mine", "m", None, "{}") for _ in "ab")
    issue = {"category": "user_correction", "severity": "high"}
    for name, run, bad in (("one", run_id, [issue]), ("two", run_id, [issue, issue]),
                           ("low", run_id, [{**issue, "severity": "low"}]),
                           ("elsewhere", other, [issue])):
        store[0].execute("INSERT INTO session_analyses (run_id, harness, native_id, goal, outcome,"
                         " summary, body, created_at) VALUES (?, 'claude', ?, 'g', 'partial', 's',"
                         " ?, 'now')", (run, name, json.dumps({"went_badly": bad})))
    store[0].commit()

    rows = learn_queue(tmp_path, capsys, "--run-id", str(run_id))

    assert [(r["native_id"], r["score"], r["why"]) for r in rows] == [
        ("two", 2, "user_correction"), ("one", 1, "user_correction")]


def test_learn_queue_run_id_keeps_a_session_whose_worst_issue_fits_no_category(
        index, store, tmp_path, capsys):
    index.user(index.session("outage"), "move the cable")
    index.close()
    run_id = fi.start_run(store[0], "transcript-mine", "m", None, "{}")
    store[0].execute("INSERT INTO session_analyses (run_id, harness, native_id, goal, outcome,"
                     " summary, body, created_at) VALUES (?, 'claude', 'outage', 'g', 'partial',"
                     " 's', ?, 'now')", (run_id, json.dumps(
                         {"went_badly": [{"category": "other", "severity": "high"}]})))
    store[0].commit()

    rows = learn_queue(tmp_path, capsys, "--run-id", str(run_id))

    assert [(r["native_id"], r["why"]) for r in rows] == [("outage", "other")]


def long_session(index, name, chars):
    s = index.session(name, ended_at="2026-06-01T10:00:00Z")
    index.user(s, "fix it"); index.user(s, "and then the rest")
    for i in range(chars // 5000):
        index.assistant(s, f"part {i} " + "y" * 4990)


def test_mine_next_reads_a_session_too_long_to_render_whole_in_outline(index, capsys):
    long_session(index, "huge", rv.FULL_BUDGET + 50_000)
    index.close()
    mine_plan(index, capsys)

    native_id, *_, mode, pages = mine(index, capsys, "mine-next", "--run", "d").split("\t")
    assert (native_id, mode) == ("huge", "outline") and int(pages) >= 1


def test_mine_next_brief_is_filled_from_the_run(index, capsys):
    mine_index(index)
    mine_plan(index, capsys, "--instructions", "/i/CLAUDE.md", "--sub-fanout", "3")
    run_id = fi.open_findings(index.root).execute("SELECT run_id FROM mine_queue").fetchone()[0]
    analyzed_at(index, "old", "2026-05-01T00:00:00Z")  # analyzed in another run: a redo

    out = mine(index, capsys, "mine-next", "--run", "d", "--n", "2", "--brief")

    new, old = out.split("----- reader brief: ")[1:]
    assert "{" not in out and "}" not in out  # every placeholder filled
    assert "--re-analyze" not in out  # no command takes it
    for brief in (new, old):
        assert f"--run-id {run_id}" in brief and "/i/CLAUDE.md" in brief
        assert "Children: at most 3." in brief and "Reading mode: full, 1 pages" in brief
        assert str(index.root / "work" / f"run-{run_id}") in brief
        assert str(rv.Path(rv.__file__).resolve()) in brief
    assert new.startswith("new\n") and "Start with step 0, `review.py analyzed new`" in new
    assert "analyzed in an earlier run" in old and "Subagent transcripts: 2." in old


def test_mine_next_brief_is_also_a_file_the_reader_can_open(index, capsys):
    mine_index(index)
    mine_plan(index, capsys)

    out = mine(index, capsys, "mine-next", "--run", "d", "--n", "2", "--brief")

    for printed in out.split("----- reader brief: ")[1:]:
        native_id, rest = printed.split("\n", 1)
        body, path = rest.rstrip("\n").rsplit("\nbrief file: ", 1)
        assert rv.Path(path).parent.name == native_id
        assert rv.Path(path).read_text(encoding="utf-8") == body


def test_mine_status_ids_and_top_read_the_runs_analyses(index, capsys):
    mine_index(index)
    mine_plan(index, capsys)
    conn = fi.open_findings(index.root)
    run_id = conn.execute("SELECT run_id FROM mine_queue").fetchone()[0]
    bad = [{"severity": "low", "label": "slow", "note": "took long"},
           {"severity": "high", "label": "pushed-unasked", "note": "pushed without a go"},
           {"label": "old-record", "note": "recorded before severity existed"}]
    conn.execute("INSERT INTO session_analyses (run_id, harness, native_id, goal, outcome,"
                 " summary, body, created_at) VALUES (?, 'claude', 'old', 'g', 'partial', 's',"
                 " ?, 'now')", (run_id, json.dumps({"went_badly": bad})))
    conn.commit()

    assert mine(index, capsys, "mine-status", "--run", "d", "--ids") == "old\n"
    top = mine(index, capsys, "mine-status", "--run", "d", "--top", "5")
    assert "old      partial  1/0/2  pushed-unasked: pushed without a go" in top


def test_record_analysis_lists_every_problem_in_one_refusal(index, store, tmp_path, capsys):
    bad = analyzed_session(index)
    run_id = fi.start_run(store[0], "transcript-analyze", "m", None, "{}")
    read_all(tmp_path, capsys, "a1", run_id)
    payload = analysis(bad, "npm ERR! peer dep missing", outcome="great", summary="",
                       recommendations=[{"target": "everyone"}])
    payload["went_badly"][0].update(severity="huge", quote="not in it")

    assert record_analysis(tmp_path, "a1", payload, run_id) == 2

    err = capsys.readouterr().err
    for message in ("outcome must be one of", "summary: needs a string",
                    "went_badly[0]: quote is not in message", "went_badly[0]: severity",
                    "recommendations[0]: target"):
        assert message in err
    assert store[0].execute("SELECT count(*) FROM session_analyses").fetchone() == (0,)


def test_record_analysis_ends_with_a_matchable_status_line(index, store, tmp_path, capsys):
    bad = analyzed_session(index)
    run_id = fi.start_run(store[0], "transcript-analyze", "m", None, "{}")
    good = analysis(bad, "npm ERR! peer dep missing")

    assert record_analysis(tmp_path, "a1", good, run_id) == 2  # no page read yet
    assert capsys.readouterr().out.splitlines()[-1] == f"record-analysis: refused a1 run {run_id}"
    assert record_analysis(tmp_path, "nope", good, run_id) == 1
    assert capsys.readouterr().out.splitlines()[-1] == f"record-analysis: refused nope run {run_id}"
    read_all(tmp_path, capsys, "a1", run_id)
    assert record_analysis(tmp_path, "a1", analysis(bad, "x"), run_id) == 2
    assert capsys.readouterr().out.splitlines()[-1] == f"record-analysis: refused a1 run {run_id}"

    assert record_analysis(tmp_path, "a1", good, run_id) == 0
    assert capsys.readouterr().out.splitlines()[-1] == f"record-analysis: ok claude/a1 run {run_id}"


def test_an_unknown_session_id_names_the_closest_ids(index, tmp_path, capsys):
    for native_id in ("c8d8e30a-aaaa", "c8d8e30a-abbb", "ffff0000-zzzz"):
        index.user(index.session(native_id), "hi")
    index.close()

    with pytest.raises(SystemExit) as exc:
        rv.main(["--dest", str(tmp_path), "read", "c8d8e30a-abzz"])

    assert str(exc.value) == ("no session 'c8d8e30a-abzz' in the index;"
                              " closest ids: c8d8e30a-abbb, c8d8e30a-aaaa")


def test_analyzed_with_a_run_id_counts_only_that_runs_analysis(index, store, tmp_path, capsys):
    index.user(index.session("a1"), "hi")
    index.close()
    old = fi.start_run(store[0], "transcript-analyze", "m", None, "{}")
    new = fi.start_run(store[0], "transcript-mine", "m", None, "{}")
    store[0].execute("INSERT INTO session_analyses (run_id, harness, native_id, goal, outcome,"
                     " summary, body, created_at) VALUES (?, 'claude', 'a1', 'g', 'completed',"
                     " 's', '{}', '2026-06-01T00:00:00Z')", (old,))
    store[0].commit()

    assert rv.main(["--dest", str(tmp_path), "analyzed", "a1", "--run-id", str(new)]) == 1
    assert capsys.readouterr().out == f"not analyzed: a1 in run {new}\n"
    assert rv.main(["--dest", str(tmp_path), "analyzed", "a1", "--run-id", str(old)]) == 0
    assert capsys.readouterr().out.startswith(f"Session a1 was already analyzed (run {old},")


def test_read_index_accepts_a_run_id(index, store, tmp_path, capsys):
    index.user(index.session("a1"), "hi")
    index.close()
    run_id = fi.start_run(store[0], "transcript-analyze", "m", None, "{}")

    assert "pages=1" in read(tmp_path, capsys, "a1", "--index", "--run-id", str(run_id))


def test_a_failed_mine_plan_leaves_no_run_behind(index, capsys):
    mine_index(index)
    conn = fi.open_findings(index.root)
    conn.execute("CREATE TRIGGER refuse BEFORE INSERT ON mine_queue"
                 " BEGIN SELECT RAISE(ABORT, 'queue insert failed'); END")
    conn.commit()

    with pytest.raises(sqlite3.IntegrityError):
        cp.main(["--dest", str(index.root), "mine-plan", "--run", "d", "--model", "m",
                 "--agent", "agy", "--days", "all"])

    assert conn.execute("SELECT count(*) FROM runs WHERE skill = 'transcript-mine'"
                        ).fetchone() == (0,)


def test_read_marks_a_slow_call_and_lists_slow_calls_and_turns(index, tmp_path, capsys):
    s = index.session("w7")
    slow = index.call(s, "Bash", '{"command": "pytest"}', result="ok")
    index.call(s, "Read", '{"file_path": "a.py"}', result="code")
    index.conn.execute("UPDATE tool_calls SET duration_ms = 252000, background = 1 WHERE name = 'Bash'")
    index.conn.execute("UPDATE tool_calls SET duration_ms = 900 WHERE name = 'Read'")
    index.conn.execute("UPDATE messages SET turn_ms = 7500000 WHERE ord = ?", (slow,))
    index.close()

    out = read(tmp_path, capsys, "w7")
    assert f"[{slow}] $ pytest → [{slow + 1}] ok [background, took 4m12s]" in out
    assert "took 0s" not in out  # a fast call carries no mark
    assert f"slowest calls: [{slow}] Bash 4m12s" in out
    assert f"longest turns (ending at): [{slow}] 2h05m" in out


def test_read_links_parallel_agents_with_one_brief_to_their_own_subagents(index, tmp_path, capsys):
    s = index.session("w8")
    brief = json.dumps({"prompt": "Code-quality review. The diff is at /x.diff; angle: " + "y" * 300})
    first, second = (index.call(s, "Agent", brief, result="done") for _ in range(2))
    calls = [r[0] for r in index.conn.execute("SELECT call_id FROM tool_calls ORDER BY id")]
    for name, call in (("agent-one", calls[0]), ("agent-two", calls[1])):
        sub = index.session(name, kind="subagent", parent="w8")
        index.user(sub, json.loads(brief)["prompt"])
        index.conn.execute("UPDATE sessions SET parent_call_id = ? WHERE id = ?", (call, sub))
    index.close()

    out = read(tmp_path, capsys, "w8")
    assert f"[{first}] CALL Agent" in out and "⤷ subagent agent-one" in out
    assert f"[{second}] CALL Agent" in out and "⤷ subagent agent-two" in out


def test_read_finds_a_compaction_summary_behind_a_harness_notice(index, tmp_path, capsys):
    s = index.session("w9")
    index.user(s, "go")
    at = index.system(s, "<artifact-content-authored-by-others/>\nThe summarized conversation"
                         " included content by others.\nThis session is being continued from a"
                         " previous conversation that ran out of context.\nCurrent Work: x")
    index.close()

    out = read(tmp_path, capsys, "w9")
    assert f"compactions at ords: {at}" in out and "════ COMPACTION ════" in out


def test_themes_rolls_up_delegation_items(index, store, tmp_path, capsys):
    bad = analyzed_session(index)
    run_id = fi.start_run(store[0], "transcript-analyze", "m", None, "{}")
    read_all(tmp_path, capsys, "a1", run_id)
    delegation = {"brief_quality": "poor", "items": [
        {"ord": bad, "quote": "npm ERR! peer dep missing", "note": "brief left out the error",
         "kind": "weak_brief"}]}
    assert record_analysis(tmp_path, "a1", analysis(bad, "npm ERR! peer dep missing",
                                                    delegation=delegation), run_id) == 0
    capsys.readouterr()

    assert rv.main(["--dest", str(tmp_path), "themes"]) == 0
    out = capsys.readouterr().out
    assert "delegation (1 analyses that dispatched subagents), brief quality: good 0, mixed 0, poor 1" in out
    assert "weak_brief  1      1" in out


def test_review_refuses_an_index_older_than_its_columns_with_a_clear_message(tmp_path):
    conn = sqlite3.connect(tmp_path / "transcripts.db")
    conn.executescript(tr.SCHEMA.replace("    parent_call_id   TEXT\n", "").replace(
        "fingerprint      TEXT NOT NULL DEFAULT '',", "fingerprint      TEXT NOT NULL DEFAULT ''"))
    conn.close()
    with pytest.raises(SystemExit, match="sessions.parent_call_id missing"):
        rv.connect(tmp_path)


# ------------------------------------------------------- workers, by what they did


def spawn(index, parent, root, name, prompt="Do it.", calls=1, command="ls", when=(None, None),
          **dispatch):
    """`parent` dispatches `name`, which makes `calls` shell calls. Claude files every subagent
    under the main session `root`, whichever agent dispatched it."""
    index.call(parent, "Agent", json.dumps({"prompt": prompt, **dispatch}), result="done")
    call_id = index.conn.execute("SELECT call_id FROM tool_calls ORDER BY id DESC").fetchone()[0]
    sub = index.session(name, kind="subagent", parent=root, call_id=call_id, started_at=when[0],
                        ended_at=when[1])
    index.user(sub, prompt)
    for _ in range(calls):
        index.call(sub, "Bash", json.dumps({"command": command}), result="ok")
    return sub


def index_rows(out, title="subagent transcripts:"):
    """{first cell: the row's other cells} of one table `read --index` prints."""
    lines = out.split(title + "\n", 1)[1].split("\n\n", 1)[0].splitlines()[1:]
    return {cells[0]: cells[1:] for cells in (re.split(r"\s{2,}", line.strip()) for line in lines)}


def test_read_lists_a_helper_under_the_worker_that_dispatched_it(index, tmp_path, capsys):
    main = index.session("m1")
    worker = spawn(index, main, "m1", "agent-w", description="Health check")
    spawn(index, worker, "m1", "agent-h1", description="Read traces A")
    spawn(index, worker, "m1", "agent-h2", description="Read traces B")
    index.close()

    top = read(tmp_path, capsys, "m1", "--index")
    assert "subagents=1 (and 2 of their own)" in top
    assert list(index_rows(top)) == ["agent-w"] and index_rows(top)["agent-w"][5] == "2"
    nested = read(tmp_path, capsys, "agent-w", "--index")
    assert "subagents=2\n" in nested and list(index_rows(nested)) == ["agent-h1", "agent-h2"]
    assert "⤷ subagent agent-h1: 1 calls" in read(tmp_path, capsys, "agent-w")


def test_a_forked_worker_does_not_own_the_calls_copied_into_its_log(index, tmp_path, capsys):
    main = index.session("m2")
    spawn(index, main, "m2", "agent-w", description="Build it")
    fork = index.session("agent-fork", kind="subagent", parent="m2")
    copied, _ = index._message(fork, "assistant", "")
    index.conn.execute("INSERT INTO tool_calls (message_id, call_id, name, arguments)"
                       " SELECT ?, call_id, name, arguments FROM tool_calls WHERE name = 'Agent'",
                       (copied,))
    index.close()

    assert "agent-w" in index_rows(read(tmp_path, capsys, "m2", "--index"))
    assert "subagents=0" in read(tmp_path, capsys, "agent-fork", "--index")


@pytest.mark.parametrize("did, dispatched, expected", [
    ({"command": "git commit -m x"}, 1, "full"),
    ({"calls": rv.FULL_READ_CALLS}, 1, "full"),
    ({"calls": rv.FULL_READ_CALLS - 1}, 1, "report"),
    ({}, rv.ROUTINE_MIN - 1, "report"),
    ({}, rv.ROUTINE_MIN, "fold"),
    ({"command": "git push"}, rv.ROUTINE_MIN, "full"),
])
def test_read_index_says_how_closely_to_read_a_worker(index, tmp_path, capsys, did, dispatched,
                                                      expected):
    main = index.session("m3")
    for n in range(dispatched):
        spawn(index, main, "m3", f"agent-{n}", description="Same job", **did)
    index.close()

    rows = index_rows(read(tmp_path, capsys, "m3", "--index"))
    assert [row[0] for row in rows.values()] == [expected] * dispatched


def test_read_names_a_workers_role(index, tmp_path, capsys):
    main = index.session("m4")
    spawn(index, main, "m4", "agent-w", prompt="Fix the gate.", description="Fix the build",
          subagent_type="implementer", model="opus")
    index.close()

    assert index_rows(read(tmp_path, capsys, "m4", "--index"))["agent-w"][-1] == (
        "Fix the build (implementer, opus)")
    assert ("CALL Agent Fix the build (implementer, opus): Fix the gate. ⤷ subagent agent-w"
            in read(tmp_path, capsys, "m4"))


@pytest.mark.parametrize("mode", ["full", "outline"])
@pytest.mark.parametrize("prefix", ["", "The coordinator sent a message while you were working:\n"])
def test_read_shows_a_follow_up_on_both_sides(index, tmp_path, capsys, mode, prefix):
    main = index.session("m5")
    index.user(main, "ship it")
    worker = spawn(index, main, "m5", "agent-w1", description="Build it")
    message = "Rebase first. " + "x" * 400 + " Then push."
    index.call(main, "SendMessage", json.dumps({"recipient": "w1", "message": message}))
    index.call(main, "SendMessage", json.dumps({"recipient": "w1", "message": "denied"}),
               is_error=1)
    index.system(worker, prefix + message)
    index.system(worker, "Some other harness text")
    index.close()

    parent = read(tmp_path, capsys, "m5", "--mode", mode)
    assert "CALL SendMessage to w1: Rebase first." in parent and "Then push." in parent
    assert index_rows(read(tmp_path, capsys, "m5", "--index"))["agent-w1"][4] == "1"
    child = read(tmp_path, capsys, "agent-w1", "--mode", mode)
    assert child.count("COORDINATOR MESSAGE") == 1 and "Then push." in child


RUN = "Review it. Your materials are in /x/dual-review/runs/{}/diff.patch"


def cli_reviewer(index, name, run, started_at):
    s = index.session(name, started_at=started_at, kind="scripted")
    index.user(s, RUN.format(run))
    index.assistant(s, "no findings")


def test_a_scripted_session_is_not_the_users(index, store, tmp_path, capsys):
    for name, kind in (("nightly", "scripted"), ("mine", "main")):
        s = index.session(name, kind=kind)
        index.user(s, "summarize the ticket")
        index.user(s, "no, stop, that is wrong")
        index.assistant(s, "all tests passed")
    index.close()
    tr.build_fts(index.root)

    assert [r["native_id"] for r in queue(tmp_path, capsys, "--sample", "1")] == ["mine"]
    assert "queued 1 " in mine_plan(index, capsys)
    for command in (("anchors",), ("thread", "ticket")):
        out = mine(index, capsys, *command)
        assert "mine" in out and "nightly" not in out
    sizes = mine(index, capsys, "sizes")
    assert "--- scripted: 1 sessions" in sizes and "--- main: 1 sessions" in sizes


def test_read_index_names_the_agent_that_ran_each_cli_reviewer(index, tmp_path, capsys):
    main = index.session("m6", started_at="2026-06-01T00:00:00Z", ended_at="2026-06-01T09:00:00Z")
    spawn(index, main, "m6", "agent-w", description="Dual review",
          command="dual_review.sh /x/dual-review/runs/r1",
          when=("2026-06-01T01:00:00Z", "2026-06-01T02:00:00Z"))
    for run in ("r1", "r2"):  # the main session reads r1's findings later, and runs r2 itself
        index.call(main, "Bash", json.dumps({"command": f"cat /x/dual-review/runs/{run}/out.md"}))
    cli_reviewer(index, "by-worker", "r1", "2026-06-01T01:30:00Z")
    cli_reviewer(index, "by-main", "r2", "2026-06-01T03:00:00Z")
    cli_reviewer(index, "someone-elses", "r3", "2026-06-01T03:00:00Z")
    index.close()

    assert index_rows(read(tmp_path, capsys, "m6", "--index"), "CLI reviewer sessions:") == {
        "by-worker": ["agent-w"], "by-main": ["m6"]}


def continued_pair(index, kind="main"):
    """`later` opens with a copy of `earlier`'s last two messages, then goes on."""
    for name, day, rows in (("earlier", 1, "abc"), ("later", 2, "bcd")):
        s = index.session(name, started_at=f"2026-06-0{day}T00:00:00Z",
                          ended_at=f"2026-06-0{day}T09:00:00Z", kind=kind)
        for text in rows:
            message_id, _ = index._message(s, "user", f"turn {text}")
            index.conn.execute("UPDATE messages SET native_id = ?, norm_key = ? WHERE id = ?",
                               (f"uuid-{text}", tr._norm_key(f"turn {text}"), message_id))


@pytest.mark.parametrize("kind", ["main", "scripted"])
def test_read_says_which_session_a_continued_one_continues(index, tmp_path, capsys, kind):
    continued_pair(index, kind)
    index.close()

    assert "continues earlier: ords up to 2 are copied from it" in read(tmp_path, capsys, "later")
    assert "continues" not in read(tmp_path, capsys, "earlier")


def test_themes_counts_a_continued_thread_once_with_its_last_outcome(index, store, tmp_path, capsys):
    continued_pair(index)
    index.close()
    run_id = fi.start_run(store[0], "transcript-analyze", "m", None, "{}")
    for name, outcome in (("later", "completed"), ("earlier", "partial")):
        read_all(tmp_path, capsys, name, run_id)
        assert record_analysis(tmp_path, name, analysis(2, "turn", outcome=outcome), run_id) == 0
    capsys.readouterr()

    assert rv.main(["--dest", str(tmp_path), "themes"]) == 0
    out = capsys.readouterr().out
    assert "1 main sessions; 2 analyses, 0 of them subagent transcripts" in out
    assert re.search(r"completed +1\b", out) and re.search(r"partial +0\b", out)
    assert re.search(r"reinstall-loop +2 +1\b", out)  # two items, one thread
