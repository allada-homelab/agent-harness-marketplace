import sqlite3
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(
    0,
    str(Path(__file__).resolve().parent.parent / "skills/transcript-query"),
)
import query as q  # noqa: E402


@pytest.fixture
def indexed(tmp_path):
    """A cache root holding a minimal index with one long message."""
    conn = sqlite3.connect(tmp_path / "transcripts.db")
    conn.executescript(
        "CREATE TABLE messages (id INTEGER PRIMARY KEY, role TEXT, text TEXT);"
        "INSERT INTO messages (id, role, text) VALUES (1, 'user', '"
        + "x" * 900
        + "');"
        "INSERT INTO messages (id, role, text) VALUES (2, 'assistant', 'short');"
    )
    conn.commit()
    conn.close()
    return tmp_path


def test_resolve_dest_precedence(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_TRANSCRIPT_DIR", str(tmp_path / "env"))
    assert q.resolve_dest(str(tmp_path / "cli")) == tmp_path / "cli"
    assert q.resolve_dest(None) == tmp_path / "env"
    monkeypatch.delenv("AGENT_TRANSCRIPT_DIR")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    assert q.resolve_dest(None) == tmp_path / "cache" / "agent-transcripts"


def test_missing_index_is_a_clear_error(tmp_path):
    with pytest.raises(SystemExit) as e:
        q.connect(tmp_path)
    assert "transcript-ingest" in str(e.value)


def test_connection_is_read_only(indexed):
    conn = q.connect(indexed)
    with pytest.raises(sqlite3.OperationalError):
        conn.execute("DELETE FROM messages")


def test_cells_are_truncated_to_the_width_cap(indexed, capsys):
    q.main(["SELECT text FROM messages WHERE id = 1", "--dest", str(indexed)])
    out = capsys.readouterr().out
    assert "…(+700)" in out  # 900 chars shown at the 200-char default
    assert len(max(out.splitlines(), key=len)) < 300


def test_row_cap_limits_output_and_warns(indexed, capsys):
    q.main(["SELECT id FROM messages", "--dest", str(indexed), "--limit", "1"])
    captured = capsys.readouterr()
    assert len(captured.out.strip().splitlines()) == 2  # header + one row
    assert "more rows" in captured.err


def test_placeholders_are_bound_not_interpolated(indexed, capsys):
    q.main(["SELECT id FROM messages WHERE role = ?", "assistant", "--dest", str(indexed)])
    assert "2" in capsys.readouterr().out


def test_newlines_never_break_the_row_shape(indexed, capsys):
    conn = sqlite3.connect(indexed / "transcripts.db")
    conn.execute("INSERT INTO messages VALUES (3, 'user', 'a\nb')")
    conn.commit()
    conn.close()
    q.main(["SELECT text FROM messages WHERE id = 3", "--dest", str(indexed)])
    out = capsys.readouterr().out
    assert "a\\nb" in out
    assert len(out.strip().splitlines()) == 2


def test_activity_by_month_counts_in_the_users_time_zone(tmp_path, monkeypatch):
    """23:30 on 31 January in New York is 1 February in UTC, which the index holds."""
    recipe = SKILL.read_text().split("Activity by month:", 1)[1].split("```sql\n", 1)[1]
    monkeypatch.setenv("TZ", "America/New_York")
    time.tzset()
    try:
        conn = sqlite3.connect(":memory:")
        conn.execute("CREATE TABLE sessions (started_at TEXT)")
        conn.execute("INSERT INTO sessions VALUES ('2026-02-01T04:30:00.000Z')")
        assert conn.execute(recipe.split("```", 1)[0]).fetchall() == [("2026-01", 1)]
        assert conn.execute("SELECT strftime('%Y-%m-%dT%H:%M:%S', '2026-01-31', 'utc')"
                            ).fetchone() == ("2026-01-31T05:00:00",)
    finally:
        monkeypatch.undo()
        time.tzset()


# ------------------------------------------------- cost recipes in SKILL.md

SKILL = Path(__file__).resolve().parent.parent / "skills/transcript-query/SKILL.md"


def _cost_recipes() -> list[str]:
    """The SQL blocks of the SKILL.md cost section, so the doc stays the only copy."""
    text = SKILL.read_text()
    section = text.split("### Where the tokens go", 1)[1].split("\n## ", 1)[0]
    return [b.split("```", 1)[0] for b in section.split("```sql\n")[1:]]


@pytest.fixture
def costed(tmp_path):
    """A real-schema index: one main session with a compaction, one typed subagent."""
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "skills/transcript-ingest"))
    import transcripts as tr

    conn = tr.open_db(tmp_path)
    conn.execute(
        "INSERT INTO files (id, harness, relpath, size, mtime, parser_version, status, parsed_at)"
        " VALUES (1, 'claude', 'f', 0, 0, 0, 'ok', '')"
    )
    conn.executemany(
        "INSERT INTO sessions (id, harness, native_id, file_id, kind, parent_native_id,"
        " project_key, started_at) VALUES (?, 'claude', ?, 1, ?, ?, 'proj', '2026-01-01')",
        [(1, "main-1", "main", None), (2, "agent-0123456789abcdef0", "subagent", "main-1")],
    )
    compaction = "This session is being continued from a previous conversation. Summary."
    rows = [  # (id, session, ord, role, text, output_tokens)
        (1, 1, 0, "user", "go", None),
        (2, 1, 1, "assistant", "", 10),  # calls Read
        (3, 1, 2, "tool_result", "x" * 4_000_000, None),  # ~1M tokens
        (4, 1, 3, "assistant", "", 10),  # calls Agent
        (5, 1, 4, "tool_result", "agentId: 0123456789abcdef0 (internal ID)", None),
        (6, 1, 5, "assistant", "", 10),
        (7, 1, 6, "system", compaction, None),
        (8, 1, 7, "assistant", "", 10),  # after compaction: must not re-read row 3
        (9, 2, 0, "assistant", "", 1_000_000),
    ]
    conn.executemany(
        "INSERT INTO messages (id, session_id, ord, on_main_path, role, ts, text, output_tokens,"
        " injected, norm_key, harness) VALUES (?, ?, ?, 1, ?, '2026-01-02', ?, ?, 0, '', 'claude')",
        rows,
    )
    conn.executemany(
        "INSERT INTO tool_calls (message_id, call_id, name, arguments, result_message_id,"
        " is_error, harness) VALUES (?, ?, ?, ?, ?, 0, 'claude')",
        [
            (2, "c1", "Read", '{"file_path": "/big.txt"}', 3),
            (4, "c2", "Agent", '{"subagent_type": "Explore"}', 5),
        ],
    )
    conn.execute("UPDATE messages SET model = 'claude-opus-5' WHERE output_tokens IS NOT NULL")
    conn.commit()
    conn.close()
    return tmp_path


def _run(dest, sql, *params):
    conn = q.connect(dest)
    return conn.execute(sql, params).fetchall()


def test_cost_section_has_every_recipe():
    assert len(_cost_recipes()) == 5


def _update(dest, *statements):
    conn = sqlite3.connect(dest / "transcripts.db")
    for statement in statements:
        conn.execute(statement)
    conn.commit()
    conn.close()


def test_session_and_model_recipes_roll_up_subagents(costed):
    top, by_model, *_ = _cost_recipes()
    # subagent 1M output tokens at $25 + 4 main calls of 10 each, all under the main session
    assert _run(costed, top, "2026-01-01") == [
        ("main-1", "proj", "2026-01-01", 25.0, 100.0, None)]
    assert {r[0] for r in _run(costed, by_model, "2026-01-01")} == {"main", "subagent"}


def test_residency_ends_at_compaction(costed):
    residency = _cost_recipes()[2]
    rows = {r[0]: r for r in _run(costed, residency, "2026-01-01")}
    # Read result: 1M tokens × ($10 write + $0.50 × 2 later calls before the compaction)
    assert rows["Read"][3:] == (2, 11.0, 0)


# One row of the price list of 2026-12-25 per expected tuple: input, output, cache hit, 1h write.
@pytest.mark.parametrize("model,prices", [
    ("claude-fable-5-2", (8, 40, 0.20, 16)),
    ("claude-mythos-5-1", (10, 50, 0.25, 20)),
    ("claude-fable-5", (10, 50, 1, 20)),
    ("claude-opus-5-6", (4, 20, 0.20, 8)),
    ("claude-opus-5-6[1m]", (4, 20, 0.20, 8)),
    ("claude-opus-5-20260501", (5, 25, 0.50, 10)),
    ("claude-opus-4-20250514", (15, 75, 1.50, 30)),
    ("us.anthropic.claude-sonnet-5-5-20260701-v1:0", (2, 10, 0.10, 4)),
    ("claude-sonnet-5", (2, 10, 0.20, 4)),
    ("claude-sonnet-4-6", (3, 15, 0.30, 6)),
    ("claude-haiku-4-5-20251001", (1, 5, 0.10, 2)),
])
def test_a_token_costs_what_the_price_list_says(model, prices):
    million = 1_000_000
    assert (q.dollars(model, million, 0, 0, 0), q.dollars(model, 0, million, 0, 0),
            q.dollars(model, 0, 0, million, 0), q.dollars(model, 0, 0, 0, million),
            ) == pytest.approx(prices)


@pytest.mark.parametrize("model", [
    "claude-opus-5-7", "claude-opus-5-6-fast", "claude-opus-50", "claude-3-5-sonnet-20241022",
    "large-default:agent", "", None,
])
def test_a_model_without_a_known_price_has_none(model):
    assert q.dollars(model, 1, 1, 1, 1) is None


def test_a_message_claude_code_wrote_itself_is_free():
    assert q.dollars("<synthetic>", 0, 0, 0, 0) == 0


def test_a_long_prompt_raises_the_price_of_haiku_5_5():
    assert q.dollars("claude-haiku-5-5", 0, 1_000_000, 100_000, 0) == pytest.approx(0.501)
    assert q.dollars("claude-haiku-5-5", 0, 1_000_000, 100_001, 0) == pytest.approx(2.505, abs=1e-6)


def test_every_recipe_prices_a_call_by_its_model(costed):
    """2M cached tokens cost $0.40 on Opus 5.5 and $1 on Opus 5."""
    _update(costed,
            "UPDATE messages SET output_tokens = 0 WHERE output_tokens IS NOT NULL",
            "UPDATE messages SET cache_read_tokens = 2000000 WHERE id IN (2, 9)",
            "UPDATE messages SET model = 'claude-opus-5-5' WHERE id IN (4, 9)")
    top, by_model, residency, _, by_type = _cost_recipes()

    assert _run(costed, top, "2026-01-01")[0][3] == 1.4
    assert ("main", "claude-opus-5", 3, 1.0) in _run(costed, by_model, "2026-01-01")
    assert _run(costed, by_type, "2026-01-01") == [("Explore", "claude-opus-5-5", 1, 0.4, 0.4)]
    # Read result: 1M tokens × ($10 write + a later call at $0.20 + one at $0.50)
    assert {r[0]: r[4] for r in _run(costed, residency, "2026-01-01")}["Read"] == 10.7


def test_every_recipe_shows_a_model_without_a_price_as_unknown(costed):
    _update(costed, "UPDATE messages SET model = 'new-model' WHERE output_tokens IS NOT NULL")
    top, by_model, residency, drill, by_type = _cost_recipes()
    drill = residency[: residency.index("SELECT name")] + drill

    assert _run(costed, top, "2026-01-01")[0][3:] == ("unknown", None, "new-model")
    assert [r[3] for r in _run(costed, by_model, "2026-01-01")] == ["unknown", "unknown"]
    assert [r[4:] for r in _run(costed, residency, "2026-01-01")] == [("unknown", 1)] * 2
    assert _run(costed, drill, "2026-01-01", "Read")[0][3:] == ("unknown", 1)
    assert _run(costed, by_type, "2026-01-01") == [("Explore", "new-model", 1, "unknown", None)]


def test_a_session_names_the_model_its_sum_leaves_out(costed):
    _update(costed, "UPDATE messages SET model = 'new-model' WHERE id = 2")
    top = _cost_recipes()[0]
    assert _run(costed, top, "2026-01-01")[0][3:] == (25.0, 100.0, "new-model")


def _add_priced_session(dest):
    """A second session, all of it priced and dearer than main-1 without its subagent."""
    _update(dest,
            "INSERT INTO sessions (id, harness, native_id, file_id, kind, project_key, started_at)"
            " VALUES (3, 'claude', 'main-2', 1, 'main', 'proj', '2026-01-01')",
            "INSERT INTO messages (session_id, ord, on_main_path, role, ts, text, output_tokens,"
            " model, harness) VALUES (3, 0, 1, 'assistant', '2026-01-02', '', 2000000,"
            " 'claude-opus-5', 'claude')")


def test_a_session_without_a_price_stays_first_beside_a_free_message(costed):
    _add_priced_session(costed)
    _update(costed,
            "UPDATE messages SET model = 'new-model' WHERE model IS NOT NULL AND session_id < 3",
            "UPDATE messages SET model = '<synthetic>', output_tokens = 0 WHERE id = 2")
    rows = _run(costed, _cost_recipes()[0], "2026-01-01")
    assert [(r[0], r[5]) for r in rows] == [("main-1", "new-model"), ("main-2", None)]


def test_a_session_with_a_small_priced_part_stays_first(costed):
    _add_priced_session(costed)
    _update(costed, "UPDATE messages SET model = 'new-model' WHERE id = 9")
    rows = _run(costed, _cost_recipes()[0], "2026-01-01")
    assert [(r[0], r[5]) for r in rows] == [("main-1", "new-model"), ("main-2", None)]


def _mix_the_reads(dest):
    """Read gets a large priced result; Bash gets a small priced one and one without a price."""
    _update(dest,
            "UPDATE messages SET model = 'new-model' WHERE id = 8",
            "INSERT INTO messages (id, session_id, ord, on_main_path, role, text, harness)"
            " VALUES (20, 1, 8, 1, 'tool_result', 'xxxx', 'claude'),"
            "        (21, 1, 4, 1, 'tool_result', 'xxxx', 'claude')",
            "INSERT INTO tool_calls (message_id, call_id, name, arguments, result_message_id,"
            " is_error, harness) VALUES (8, 'c3', 'Bash', '{\"command\": \"b\"}', 20, 0, 'claude'),"
            " (4, 'c4', 'Bash', '{\"command\": \"b\"}', 21, 0, 'claude')")


def test_a_tool_with_a_result_without_a_price_stays_first(costed):
    _mix_the_reads(costed)
    rows = _run(costed, _cost_recipes()[2], "2026-01-01")
    assert (rows[0][0], rows[0][5]) == ("Bash", 1)


def test_a_target_with_a_result_without_a_price_stays_first(costed):
    _mix_the_reads(costed)
    _update(costed, "UPDATE tool_calls SET name = 'Bash'")
    residency, drill = _cost_recipes()[2:4]
    rows = _run(costed, residency[: residency.index("SELECT name")] + drill, "2026-01-01", "Bash")
    assert (rows[0][0], rows[0][4]) == ("b", 1)


def test_residency_takes_the_prompt_size_from_the_last_row_of_the_response(costed):
    """The Read call is on row 2; the usage of its response is on row 10, after it."""
    _update(costed,
            "UPDATE messages SET output_tokens = NULL WHERE id IN (2, 4, 6)",
            "UPDATE messages SET ord = ord + 1 WHERE session_id = 1 AND ord >= 2",
            "INSERT INTO messages (id, session_id, ord, on_main_path, role, text, output_tokens,"
            " cache_read_tokens, model, harness)"
            " VALUES (10, 1, 2, 1, 'assistant', '', 10, 200000, '', 'claude')",
            "UPDATE messages SET model = 'claude-haiku-5-5' WHERE role = 'assistant'")
    rows = {r[0]: r for r in _run(costed, _cost_recipes()[2], "2026-01-01")}
    # 1M tokens written at the long-prompt price ($1); no later call before the compaction
    assert rows["Read"][3:] == (0, 1.0, 0)


def test_residency_leaves_out_a_result_that_a_model_without_a_price_read(costed):
    _update(costed, "UPDATE messages SET model = 'new-model' WHERE id = 6")  # after both results
    residency = _cost_recipes()[2]
    assert [r[4:] for r in _run(costed, residency, "2026-01-01")] == [("unknown", 1)] * 2


def test_residency_counts_only_the_preview_of_a_cut_output(costed):
    """What ingest appends from Claude's saved copy never entered the context."""
    import transcripts as tr

    conn = sqlite3.connect(costed / "transcripts.db")
    preview = "<persisted-output>\nPreview</persisted-output>".ljust(4000)
    conn.execute("UPDATE messages SET text = ? WHERE id = 3",
                 (f"{preview}\n\n<{tr.FULL_OUTPUT}>\n{'x' * 60000}\n</{tr.FULL_OUTPUT}>",))
    conn.commit()
    conn.close()
    residency = _cost_recipes()[2]
    assert {r[0]: r[2] for r in _run(costed, residency, "2026-01-01")}["Read"] == 1000


def test_drill_down_reuses_the_residency_steps(costed):
    _, _, residency, drill, _ = _cost_recipes()
    sql = residency[: residency.index("SELECT name")] + drill
    assert _run(costed, sql, "2026-01-01", "Read") == [("/big.txt", 1, 1_000_000.0, 11.0, 0)]


def test_agent_type_recipe_links_call_to_subagent(costed):
    by_type = _cost_recipes()[4]
    assert _run(costed, by_type, "2026-01-01") == [("Explore", "claude-opus-5", 1, 25.0, 25.0)]
