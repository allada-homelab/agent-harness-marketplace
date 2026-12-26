"""Tests for the transcript-audit tooling added on top of query.py.

Covers the ingest `injected`/annotate pass, and the search.py / excerpt.py / cluster.py
helpers, against a synthetic index built through the real ingest schema so the FTS
index, foreign keys and the `injected` column match production.
"""

import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "skills/transcript-ingest"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "skills/transcript-query"))

import transcripts as ti  # noqa: E402
import search as s  # noqa: E402
import excerpt as ex  # noqa: E402
import cluster as cl  # noqa: E402

STANDING = (
    "Always check for the devcontainer first. If a .devcontainer exists, "
    "work from the devcontainer. Run builds, tests and lint inside it, never on the host, "
    "and say so when the container will not start instead of silently falling back."
)  # longer than INJECTED_USER_MIN_CHARS: annotate never flags a short repeated user reply


def _seed(root: Path) -> None:
    """A dsh index with four sessions; a standing instruction repeats in the first three."""
    conn = ti.open_db(root)
    conn.execute(
        "INSERT INTO files (id, harness, relpath, size, mtime, parser_version, status,"
        " error, parsed_at) VALUES (1, 'dsh', 'raw/dsh/host/sessions/--tmp-proj--/x.jsonl.zstd',"
        " 10, 0, ?, 'ok', NULL, '2026-01-01T00:00:00.000Z')",
        (ti.PARSER_VERSION,),
    )

    def session(sid: int, title: str) -> None:
        conn.execute(
            "INSERT INTO sessions (id, harness, native_id, file_id, cwd, project_key,"
            " kind, parent_native_id, started_at, ended_at, model, title)"
            " VALUES (?, 'dsh', ?, 1, '/tmp', '--tmp-proj--', 'main', NULL,"
            " '2026-01-01T00:00:00.000Z', NULL, NULL, ?)",
            (sid, f"s-{sid}", title),
        )

    def msg(sid: int, ord_: int, role: str, text: str) -> None:
        conn.execute(
            "INSERT INTO messages (session_id, ord, native_id, parent_native_id,"
            " on_main_path, role, ts, text, model, stop_reason, input_tokens,"
            " output_tokens, injected, norm_key, harness)"
            " VALUES (?, ?, NULL, NULL, 1, ?,"
            " '2026-01-01T00:00:00.000Z', ?, NULL, NULL, NULL, NULL, 0, ?, 'dsh')",
            (sid, ord_, role, text, ti._norm_key(text)),
        )

    session(10, "devcontainer up failed")
    session(11, "devcontainer build")
    session(12, "devcontainer config")
    session(13, "recipes work")
    # distinct first user messages (not cross-session duplicates, no 'devcontainer')
    msg(10, 0, "user", "Fix this.")
    msg(11, 0, "user", "Help.")
    msg(12, 0, "user", "Look.")
    msg(13, 0, "user", "Recipe.")
    # the standing instruction repeats across the first three sessions -> injected
    for sid in (10, 11, 12):
        msg(sid, 1, "user", STANDING)
    # Session 10: real devcontainer content (matches the term, not injected)
    msg(10, 2, "user", "How do I run the devcontainer here?")
    msg(10, 3, "tool_result", "Error: devcontainer CLI permission denied on /run/user/1002/docker.sock")
    msg(10, 4, "assistant", "devcontainer up failed with exit code 1")
    # Session 11: one real mention
    msg(11, 2, "user", "devcontainer build failed: Dev container not found")
    # Session 12: one mention, no error
    msg(12, 2, "user", "check the devcontainer.json config")
    # Session 13: no devcontainer at all
    msg(13, 2, "user", "add a recipe to the shopping list")
    conn.commit()
    conn.close()


@pytest.fixture
def index(tmp_path):
    _seed(tmp_path)
    ti.annotate(tmp_path)
    ti.build_fts(tmp_path)
    return tmp_path


def _counts(conn):
    return {
        row[0]: row[1]
        for row in conn.execute("SELECT session_id, count(*) FROM messages GROUP BY 1")
    }


# ---------------------------------------------------------------------- annotate


def test_annotate_flags_cross_session_instruction_but_not_results(index):
    conn = ti.open_db(index)
    injected = {
        row[0]
        for row in conn.execute(
            "SELECT id FROM messages WHERE injected = 1"
        )
    }
    # The three standing-instruction messages are flagged.
    rows = conn.execute(
        "SELECT m.id, m.session_id FROM messages m WHERE m.text = ?", (STANDING,)
    ).fetchall()
    assert len(rows) == 3
    assert all(r[0] in injected for r in rows)
    # The tool_result error in session 10 is NOT flagged (it is an error, not boilerplate).
    err = conn.execute(
        "SELECT id FROM messages WHERE role = 'tool_result'"
    ).fetchone()
    assert err[0] not in injected
    conn.close()


def test_annotate_does_not_flag_excluded_role_with_matching_text(index):
    """A tool_result whose text matches a flagged key must stay searchable."""
    conn = ti.open_db(index)
    sid = conn.execute(
        "SELECT id FROM sessions WHERE native_id = 's-13'"
    ).fetchone()[0]
    conn.execute(
        "INSERT INTO messages (session_id, ord, native_id, parent_native_id,"
        " on_main_path, role, ts, text, model, stop_reason, input_tokens,"
        " output_tokens, injected, norm_key, harness)"
        " VALUES (?, 99, NULL, NULL, 1, 'tool_result',"
        " '2026-01-01T00:00:00.000Z', ?, NULL, NULL, NULL, NULL, 0, ?, 'dsh')",
        (sid, STANDING, ti._norm_key(STANDING)),
    )
    conn.commit()
    conn.close()

    ti.annotate(index)
    conn = ti.open_db(index)
    row = conn.execute(
        "SELECT injected FROM messages WHERE role = 'tool_result' AND text = ?",
        (STANDING,),
    ).fetchone()
    assert row is not None
    assert row[0] == 0
    conn.close()


# ---------------------------------------------------------------------- search


def test_search_excludes_injected(index, capsys):
    s.main(["--term", "devcontainer", "--exclude-injected", "--dest", str(index)])
    out = capsys.readouterr().out
    lines = [l for l in out.splitlines() if l and l[0].isdigit()]
    ids = {int(l.split(" | ")[0]) for l in lines}
    assert ids == {10, 11, 12}  # session 13 has no devcontainer mention
    line = next(l for l in lines if l.startswith("10 |"))
    assert line.split(" | ")[4] == "3"  # hits (col 4): 3 real mentions, standing excluded


def test_search_counts_boilerplate_without_the_flag(index, capsys):
    s.main(["--term", "devcontainer", "--dest", str(index)])
    out = capsys.readouterr().out
    assert out.splitlines()[0].endswith(" | hits")  # `error_hits` only with --errors
    line = next(l for l in out.splitlines() if l.startswith("10 |"))
    assert line.split(" | ")[4] == "4"  # 3 real + the standing instruction


def test_search_ranks_by_error_context(index, capsys):
    s.main(["--term", "devcontainer", "--exclude-injected", "--errors", "--dest", str(index)])
    out = capsys.readouterr().out
    lines = [l for l in out.splitlines() if l and l[0].isdigit()]
    first = lines[0]
    assert first.startswith("10 |")  # session 10 has the most error-context matches
    assert first.split(" | ")[5] == "2"  # error_hits (col 5)


@pytest.mark.parametrize("term,ids", [
    ('"docker sock"', {10}),  # the words next to each other
    ('"sock docker"', set()),  # both words are there, the phrase is not
    ('"sock docker" OR shopping', {13}),
    ("sock docker", {10}),
    ("(shopping OR docker) AND sock", {10}),
    ('(shopping OR "docker sock") AND (add OR nothing)', {13}),
    ("NEAR(docker sock, 1)", {10}),
    ("NEAR(cli sock, 1)", set()),
    ("shopp*", {13}),
    ("devcontainer-js*", {12}),
    ("sock()", {10}),  # not a group: FTS5 would refuse it
    ("(sock", {10}),
])
def test_a_term_is_searched_as_the_fts5_query_it_is(index, tmp_path, capsys, term, ids):
    s.main(["--term", term, "--dest", str(index)])
    found = {int(l.split(" | ")[0]) for l in capsys.readouterr().out.splitlines() if l[0].isdigit()}
    ex.main(["--term", term, "--dest", str(index), "--work", str(tmp_path / "w")])
    manifest = json.loads((tmp_path / "w" / "manifest.json").read_text())
    assert (found, {row["id"] for row in manifest["sessions"]}) == (ids, ids)


def _stale(conn) -> None:
    conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('fts_dirty', '1')")


def _unbuilt(conn) -> None:
    conn.execute("DELETE FROM meta WHERE key = 'fts_max_id'")


def _behind(conn) -> None:
    conn.execute("UPDATE meta SET value = value - 1 WHERE key = 'fts_max_id'")


FTS_READERS = {
    "search": lambda root: s.main(["--term", "devcontainer", "--dest", str(root)]),
    "excerpt": lambda root: ex.main(
        ["--term", "devcontainer", "--dest", str(root), "--work", str(root / "w")]
    ),
}


@pytest.mark.parametrize("reader", FTS_READERS)
@pytest.mark.parametrize("make_stale", [_stale, _unbuilt, _behind])
def test_fts_readers_exit_2_with_the_instruction_on_a_stale_index(
    index, capsys, reader, make_stale
):
    conn = ti.open_db(index)
    make_stale(conn)
    conn.commit()
    conn.close()
    with pytest.raises(SystemExit) as exc:
        FTS_READERS[reader](index)
    assert exc.value.code == 2
    assert re.search(r"full-text index is stale; run: uv run --script \S+/transcripts.py ingest$",
                     capsys.readouterr().err, re.M)


@pytest.mark.parametrize("reader", FTS_READERS)
def test_fts_readers_answer_again_after_transcripts_fts(index, capsys, reader):
    conn = ti.open_db(index)
    _stale(conn)
    conn.commit()
    conn.close()
    assert ti.main(["fts", "--dest", str(index)]) == 0
    assert FTS_READERS[reader](index) == 0


# ---------------------------------------------------------------------- excerpt


def test_excerpt_writes_files_and_manifest(index, tmp_path):
    work = tmp_path / "work"
    ex.main([
        "--term", "devcontainer", "--exclude-injected", "--dest", str(index),
        "--work", str(work), "--run", "run1", "--head", "1", "--tail", "1",
    ])
    assert (work / "manifest.json").exists()
    manifest = __import__("json").loads((work / "manifest.json").read_text())
    assert manifest["session_count"] == 3
    by_id = {s_["id"]: s_ for s_ in manifest["sessions"]}
    # session 10 has 3 matches > head(1)+tail(1) -> truncated; the 1-match sessions are not.
    assert by_id[10]["truncated"] is True and by_id[10]["total_matches"] == 3
    assert by_id[11]["truncated"] is False and by_id[12]["truncated"] is False
    for s_ in manifest["sessions"]:
        assert Path(s_["file"]).exists()
    # A truncated excerpt mentions the omitted count.
    text = (work / "excerpts" / "10.txt").read_text()
    assert "omitted between head and tail" in text
    assert "Always check" not in text  # standing instruction was excluded


def test_excerpt_searches_the_full_text_once_for_all_sessions(index, tmp_path, monkeypatch, capsys):
    ran, connect = [], ex.connect

    def traced(dest):
        conn = connect(dest)
        conn.set_trace_callback(ran.append)
        return conn
    monkeypatch.setattr(ex, "connect", traced)
    ex.main(["--term", "devcontainer", "--dest", str(index), "--work", str(tmp_path / "w")])
    assert "sessions=3 files=3" in capsys.readouterr().out
    assert len([sql for sql in ran if "MATCH" in sql]) == 1


def test_excerpts_go_beside_the_index_they_come_from(index, monkeypatch, tmp_path):
    monkeypatch.setenv("AGENT_TRANSCRIPT_DIR", str(tmp_path / "other" / "cache"))
    ex.main(["--ids", "10", "--dest", str(index), "--run", "r1"])
    assert (index / "work" / "r1" / "excerpts" / "10.txt").exists()
    assert not (tmp_path / "other").exists()


def test_excerpt_opens_with_the_first_request_of_a_compacted_session(index, tmp_path):
    conn = ti.open_db(index)
    conn.execute("UPDATE messages SET on_main_path = 0 WHERE session_id = 10 AND ord < 2")
    conn.commit()
    conn.close()
    ex.main(["--ids", "10", "--dest", str(index), "--work", str(tmp_path / "w")])
    text = (tmp_path / "w" / "excerpts" / "10.txt").read_text()
    assert text.split("## FIRST USER MESSAGE\n", 1)[1].splitlines()[1] == "Fix this."


def test_excerpt_of_a_term_nobody_used_says_so(index, tmp_path, capsys):
    work = tmp_path / "new" / "run"
    assert ex.main(["--term", "zeppelin", "--dest", str(index), "--work", str(work)]) == 0
    assert "sessions=0" in capsys.readouterr().out
    assert (work / "manifest.json").exists()


def test_excerpt_next_reads_a_later_chunk(index, capsys):
    ex.main([
        "--next", "10", "--term", "devcontainer", "--exclude-injected",
        "--offset", "1", "--count", "2", "--dest", str(index),
    ])
    out = capsys.readouterr().out
    assert "permission denied" in out
    assert "exit code 1" in out


def test_excerpt_next_goes_on_from_an_ids_run_without_a_term(index, capsys):
    ex.main(["--next", "10", "--offset", "3", "--count", "1", "--dest", str(index)])
    out = capsys.readouterr().out
    assert "messages 3–4 of 5" in out and "permission denied" in out


# ---------------------------------------------------------------------- cluster


def test_cluster_groups_by_signature(tmp_path, capsys):
    verdicts = (
        "18651|VERDICT=ISSUE|SEVERITY=medium|devcontainer CLI could not reach the docker "
        "daemon, permission denied on the socket\n"
        "18761|VERDICT=ISSUE|SEVERITY=medium|rootless docker socket /run/user/1002/docker.sock "
        "denied for everyone\n"
        "18723|VERDICT=NO_ISSUE|SEVERITY=n/a|just a mention, no error\n"
    )
    path = tmp_path / "verdicts.txt"
    path.write_text(verdicts)
    cl.main(["--input", str(path), "--min", "2"])
    out = capsys.readouterr().out
    assert "rootless docker socket" in out
    assert "18651" in out and "18761" in out
    # session 18723 is unmatched (no known signature)
    assert "unmatched" in out


# ------------------------------------------------ regression: CLI bugs (v0.6.1)


def test_annotate_subcommand_arg_names(tmp_path, capsys):
    """`transcripts.py annotate` must parse --exclude-role (not --exclude_roles)."""
    _seed(tmp_path)
    rc = ti.main(["annotate", "--dest", str(tmp_path), "--exclude-role", "assistant"])
    out = capsys.readouterr().out
    assert "annotate: injected=" in out
    assert "exclude_roles=assistant" in out
    assert isinstance(rc, int)


def test_excerpt_ids_without_term(tmp_path):
    """`excerpt.py --ids` (no --term) excerpts the session's whole conversation."""
    _seed(tmp_path)
    work = tmp_path / "work"
    ex.main(["--ids", "10", "--dest", str(tmp_path), "--work", str(work), "--run", "ids"])
    text = (work / "excerpts" / "10.txt").read_text()
    assert "# session_id=10" in text
    assert "devcontainer up failed" in text  # the assistant message is included

