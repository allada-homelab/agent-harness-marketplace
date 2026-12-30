import json
import os
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
import zstandard

sys.path.insert(
    0,
    str(Path(__file__).resolve().parent.parent / "skills/transcript-ingest"),
)
import transcripts as tr

FIXTURES = Path(__file__).resolve().parent / "fixtures"


# ------------------------------------------------------------- dsh fixture


def _frame(records) -> bytes:
    """One independent zstd frame holding these JSONL rows, as dsh writes batches."""
    body = "".join(json.dumps(r) + "\n" for r in records).encode()
    return zstandard.ZstdCompressor().compress(body)


DSH_HEADER = {
    "type": "session",
    "version": 0,
    "id": "session-0000",
    "cwd": "/tmp/proj",
    "createdAt": 1700000000000,
    "parentSession": None,
    "origin": None,
    "delegationDepth": 0,
}

DSH_BODY = [
    {
        "type": "user/message",
        "seq": 1,
        "time": 1700000001000,
        "data": {
            "id": "u1",
            "role": "user",
            "content": [{"type": "text", "text": "count the widgets"}],
        },
    },
    {"type": "assistant/chunk", "seq": 2, "data": {"delta": "listing"}},
    {"type": "text-chunks", "seq": 3, "data": {"delta": " the widgets"}},
    {
        "type": "assistant/message",
        "seq": 4,
        "time": 1700000003000,
        "data": {
            "turn": 1,
            "step": 1,
            "usage": {"inputTokens": 1, "outputTokens": 2},
            "message": {
                "id": "a1",
                "role": "assistant",
                "content": [
                    {"type": "text", "text": "listing the widgets"},
                    {
                        "type": "toolCall",
                        "id": "c1",
                        "name": "bash",
                        "arguments": {"command": "ls"},
                    },
                ],
                "source": {
                    "model": "model-epsilon",
                    "provider": "provider-x",
                    "replayState": {"response": {"stopReason": "toolCall"}},
                },
            },
        },
    },
    {
        "type": "tool/call",
        "seq": 5,
        "data": {
            "turn": 1,
            "step": 1,
            "callId": "c1",
            "name": "bash",
            "arguments": {"command": "ls"},
        },
    },
    {
        "type": "tool/result",
        "seq": 6,
        "time": 1700000005000,
        "data": {
            "turn": 1,
            "step": 1,
            "message": {
                "id": "r1",
                "role": "toolResult",
                "content": [
                    {
                        "type": "toolResult",
                        "toolCallId": "c1",
                        "isError": False,
                        "content": [{"type": "text", "text": "widget-one"}],
                    }
                ],
            },
        },
    },
    {"type": "session/title", "data": {"title": "Widget count"}},
]

DSH_TAIL = [
    {
        "type": "user/message",
        "seq": 7,
        "time": 1700000007000,
        "data": {
            "id": "u2",
            "role": "user",
            "content": [{"type": "text", "text": "lost to truncation"}],
        },
    }
]

DSH_SUBAGENT = [
    {
        "type": "user/message",
        "seq": 1,
        "time": 1700000010000,
        "data": {
            "id": "su1",
            "role": "user",
            "content": [{"type": "text", "text": "inspect the widget shelf"}],
        },
    },
    {
        "type": "assistant/message",
        "seq": 2,
        "time": 1700000011000,
        "data": {
            "turn": 1,
            "step": 1,
            "usage": {"inputTokens": 3, "outputTokens": 4},
            "message": {
                "id": "sa1",
                "role": "assistant",
                "content": [{"type": "text", "text": "the shelf holds one widget"}],
                "source": {
                    "model": "model-epsilon",
                    "provider": "provider-x",
                    "replayState": {"response": {"stopReason": "endTurn"}},
                },
            },
        },
    },
]


def _dsh_bytes(truncated: bool = False) -> bytes:
    data = _frame([DSH_HEADER]) + _frame(DSH_BODY[:4]) + _frame(DSH_BODY[4:])
    if truncated:
        tail = _frame(DSH_TAIL)
        data += tail[: len(tail) // 2]  # a half-written final frame
    return data


def build_cache(tmp_path, truncated: bool = False) -> Path:
    """A cache root holding every fixture in the exported raw/ layout."""
    root = tmp_path / "cache"
    shutil.copytree(FIXTURES / "claude", root / "raw" / "claude" / "host")
    shutil.copytree(FIXTURES / "pi", root / "raw" / "pi" / "host")
    sessions = root / "raw" / "dsh" / "host" / "sessions" / "--tmp-proj--"
    (sessions / "session-0000").mkdir(parents=True)
    (sessions / "session-0000" / "session.jsonl.zstd").write_bytes(
        _dsh_bytes(truncated)
    )
    (sessions / "0001").mkdir()
    (sessions / "0001" / "session.jsonl.zstd").write_bytes(
        _frame(
            [
                {
                    **DSH_HEADER,
                    "id": "session-0001",
                    "parentSession": "session-0000",
                    "origin": "subagent",
                    "delegationDepth": 1,
                }
            ]
        )
        + _frame(DSH_SUBAGENT)
    )
    return root


@pytest.fixture
def cache(tmp_path):
    return build_cache(tmp_path)


def _rows(conn, sql, *params):
    return conn.execute(sql, params).fetchall()


def _ingested(root, rebuild=False):
    errors = tr.ingest(root, rebuild).errors
    return errors, tr.open_db(root)


# ---------------------------------------------------------------- discovery


def test_iter_raw_files_finds_every_harness(cache):
    found = tr.iter_raw_files(cache)
    assert [(f.harness, f.relpath) for f in found] == [
        ("claude", "raw/claude/host/projects/-tmp-proj/s1.jsonl"),
        ("claude", "raw/claude/host/projects/-tmp-proj/s1/subagents/agent-a.jsonl"),
        ("dsh", "raw/dsh/host/sessions/--tmp-proj--/0001/session.jsonl.zstd"),
        ("dsh", "raw/dsh/host/sessions/--tmp-proj--/session-0000/session.jsonl.zstd"),
        ("pi", "raw/pi/host/default/2026-01-01T00-00-00-000Z_0000-uuid.jsonl"),
        ("pi", "raw/pi/host/default/v1.jsonl"),
    ]


def test_iter_raw_files_finds_dsh_v3_sessions_and_ingest_parses_them(tmp_path):
    """dsh renamed its session logs to session.v3.jsonl.zstd; both names must be found."""
    cache = build_cache(tmp_path)
    v3 = cache / "raw/dsh/host/sessions/--tmp-proj--/session-v3/session.v3.jsonl.zstd"
    v3.parent.mkdir()
    v3.write_bytes(
        _frame([{**DSH_HEADER, "id": "session-v3", "version": 3}])
        + _frame(DSH_BODY[:4])
    )
    dsh_names = [Path(f.relpath).name for f in tr.iter_raw_files(cache) if f.harness == "dsh"]
    assert "session.v3.jsonl.zstd" in dsh_names
    assert "session.jsonl.zstd" in dsh_names

    assert tr.ingest(cache, rebuild=False).errors == 1  # only the pi v1 fixture errors
    conn = tr.open_db(cache)
    assert (
        conn.execute(
            "SELECT count(*) FROM sessions WHERE harness = 'dsh' AND native_id = 'session-v3'"
        ).fetchone()[0]
        == 1
    )
    conn.close()


def _legacy_and_v3_pair(cache) -> tuple[Path, Path]:
    """One dsh session dir holding both names: dsh's v3 upgrade rewrites the whole
    history into session.v3.jsonl.zstd and leaves the legacy file beside it."""
    d = cache / "raw/dsh/host/sessions/--tmp-proj--/session-both"
    d.mkdir()
    header = {**DSH_HEADER, "id": "session-both"}
    legacy = d / "session.jsonl.zstd"
    legacy.write_bytes(_frame([header]) + _frame(DSH_BODY[:4]))
    v3 = d / "session.v3.jsonl.zstd"
    # the v3 copy is a superset: same history plus the later turns
    v3.write_bytes(_frame([{**header, "version": 3}]) + _frame(DSH_BODY))
    return legacy, v3


def test_iter_raw_files_prefers_v3_over_a_legacy_sibling(tmp_path):
    cache = build_cache(tmp_path)
    legacy, v3 = _legacy_and_v3_pair(cache)
    found = [cache / f.relpath for f in tr.iter_raw_files(cache) if f.harness == "dsh"]
    assert v3 in found
    assert legacy not in found

    tr.ingest(cache, rebuild=False)
    conn = tr.open_db(cache)
    assert _rows(
        conn,
        "SELECT f.relpath FROM sessions s JOIN files f ON f.id = s.file_id"
        " WHERE s.native_id = 'session-both'",
    ) == [(v3.relative_to(cache).as_posix(),)]
    conn.close()


def test_a_legacy_session_already_indexed_is_dropped_once_v3_appears(tmp_path, capsys):
    """An index built before the v3 file existed holds the legacy copy; the next
    incremental ingest must replace it, not keep both (their content differs, so
    the content-match dedupe would not catch it)."""
    cache = build_cache(tmp_path)
    legacy, v3 = _legacy_and_v3_pair(cache)
    v3_bytes = v3.read_bytes()
    v3.unlink()
    tr.ingest(cache, rebuild=False)  # indexes the legacy file
    v3.write_bytes(v3_bytes)
    capsys.readouterr()

    tr.ingest(cache, rebuild=False)
    assert "removed=1" in capsys.readouterr().out
    conn = tr.open_db(cache)
    assert _rows(
        conn,
        "SELECT f.relpath FROM sessions s JOIN files f ON f.id = s.file_id"
        " WHERE s.native_id = 'session-both'",
    ) == [(v3.relative_to(cache).as_posix(),)]
    assert _rows(
        conn, "SELECT count(*) FROM files WHERE relpath = ?",
        legacy.relative_to(cache).as_posix(),
    ) == [(0,)]
    conn.close()


def _add_v4(legacy_or_v3: Path) -> Path:
    """A session.v4.jsonl.zstd beside the given log: the same history plus a turn."""
    v4 = legacy_or_v3.with_name("session.v4.jsonl.zstd")
    header = {**DSH_HEADER, "id": legacy_or_v3.parent.name, "version": 4}
    v4.write_bytes(_frame([header]) + _frame(DSH_BODY) + _frame(DSH_TAIL))
    return v4


def _indexed_relpaths(cache, native_id: str) -> list[tuple[str]]:
    conn = tr.open_db(cache)
    rows = _rows(
        conn,
        "SELECT f.relpath FROM sessions s JOIN files f ON f.id = s.file_id"
        " WHERE s.native_id = ?",
        native_id,
    )
    conn.close()
    return rows


def test_only_v4_is_indexed_when_v3_sits_beside_it(tmp_path):
    cache = build_cache(tmp_path)
    legacy, v3 = _legacy_and_v3_pair(cache)
    legacy.unlink()
    v4 = _add_v4(v3)
    tr.ingest(cache, rebuild=False)
    assert _indexed_relpaths(cache, "session-both") == [(v4.relative_to(cache).as_posix(),)]


def test_only_v4_is_indexed_when_legacy_v3_and_v4_all_exist(tmp_path):
    cache = build_cache(tmp_path)
    _, v3 = _legacy_and_v3_pair(cache)
    v4 = _add_v4(v3)
    tr.ingest(cache, rebuild=False)
    assert _indexed_relpaths(cache, "session-both") == [(v4.relative_to(cache).as_posix(),)]


def test_an_index_holding_v3_and_v4_rows_drops_v3_on_the_next_incremental_run(
    tmp_path, capsys, monkeypatch
):
    """An index written by the previous version holds both logs of a session."""
    cache = build_cache(tmp_path)
    legacy, v3 = _legacy_and_v3_pair(cache)
    legacy.unlink()
    v4 = _add_v4(v3)
    real_iter = tr.iter_raw_files
    monkeypatch.setattr(
        tr, "iter_raw_files", lambda root: [*real_iter(root), tr.RawFile("dsh", v3.relative_to(cache).as_posix(), v3.stat().st_size, int(v3.stat().st_mtime))]
    )
    tr.ingest(cache, rebuild=False)
    monkeypatch.setattr(tr, "iter_raw_files", real_iter)
    capsys.readouterr()

    tr.ingest(cache, rebuild=False)
    assert "removed=1" in capsys.readouterr().out
    assert _indexed_relpaths(cache, "session-both") == [(v4.relative_to(cache).as_posix(),)]


def test_an_unknown_dsh_log_name_fails_the_run(cache):
    unknown = cache / "raw/dsh/host/sessions/--tmp-proj--/session-0000/session.foo.jsonl.zstd"
    unknown.write_bytes(_frame([DSH_HEADER]))
    with pytest.raises(ValueError, match="session.foo.jsonl.zstd"):
        tr.main(["ingest", "--dest", str(cache)])


def test_ingest_populates_norm_key_and_harness(cache):
    tr.ingest(cache, rebuild=False)
    conn = tr.open_db(cache)
    assert conn.execute(
        "SELECT count(*) FROM messages WHERE norm_key = '' OR harness = ''"
    ).fetchone()[0] == 0
    assert conn.execute(
        "SELECT count(*) FROM messages WHERE harness = 'dsh'"
    ).fetchone()[0] > 0
    assert conn.execute(
        "SELECT count(*) FROM tool_calls WHERE harness = 'dsh'"
    ).fetchone()[0] > 0
    # norm_key is a fixed-size digest, not the (possibly huge) normalized text
    keys = [
        r[0]
        for r in conn.execute(
            "SELECT DISTINCT norm_key FROM messages WHERE norm_key != ''"
        )
    ]
    assert keys
    assert all(re.fullmatch("t?[0-9a-f]{16}", k) for k in keys)
    # a tool result's key sorts behind every other, so that `annotate` need not read it
    assert conn.execute(
        "SELECT count(*) FROM messages WHERE norm_key != '' AND (role = 'tool_result') != (norm_key >= 't')"
    ).fetchone()[0] == 0
    conn.close()


def test_to_iso_formats_epoch_millis():
    assert tr.to_iso(1700000001000) == "2023-11-14T22:13:21.000Z"


# ------------------------------------------------------------------- claude


def test_claude_session_and_messages(cache):
    _, conn = _ingested(cache)
    (main,) = _rows(
        conn,
        "SELECT native_id, cwd, project_key, kind, parent_native_id, started_at,"
        " ended_at, model, title FROM sessions WHERE harness='claude' AND kind='main'",
    )
    assert main == (
        "s1",
        "/tmp/proj",
        "-tmp-proj",
        "main",
        None,
        "2026-01-01T00:00:01.000Z",
        "2026-01-01T00:00:07.000Z",
        "model-beta",
        "Widget count",
    )
    assert _rows(
        conn,
        "SELECT native_id, kind, parent_native_id FROM sessions"
        " WHERE harness='claude' AND kind='subagent'",
    ) == [("agent-a", "subagent", "s1")]

    msgs = _rows(
        conn,
        "SELECT m.native_id, m.role, m.text, m.model, m.stop_reason, m.input_tokens,"
        " m.output_tokens FROM messages m JOIN sessions s ON s.id = m.session_id"
        " WHERE s.native_id = 's1' ORDER BY m.ord",
    )
    assert [(r[0], r[1]) for r in msgs] == [
        ("u1", "user"),
        ("a1", "assistant"),
        ("r1", "tool_result"),  # a user record carrying a tool_result block
        ("a2", "assistant"),
        ("a3", "assistant"),
        ("u2", "user"),
    ]
    assert msgs[0][2] == "count the widgets"  # a plain string is one text block
    assert msgs[1][2] == "listing the widgets"  # tool_use input is not text
    assert msgs[1][3:] == ("model-alpha", "tool_use", 1, 2)


def test_claude_branch_marks_main_path(cache):
    _, conn = _ingested(cache)
    assert dict(
        _rows(
            conn,
            "SELECT m.native_id, m.on_main_path FROM messages m"
            " JOIN sessions s ON s.id = m.session_id WHERE s.native_id = 's1'",
        )
    ) == {"u1": 1, "a1": 1, "r1": 1, "a2": 0, "a3": 1, "u2": 1}


def test_claude_tool_call_links_its_result(cache):
    _, conn = _ingested(cache)
    (row,) = _rows(
        conn,
        "SELECT t.call_id, t.name, t.arguments, t.is_error, r.native_id"
        " FROM tool_calls t JOIN messages m ON m.id = t.message_id"
        " JOIN messages r ON r.id = t.result_message_id"
        " JOIN sessions s ON s.id = m.session_id WHERE s.harness = 'claude'",
    )
    assert row == ("tu1", "Bash", '{"command": "ls"}', 0, "r1")


# ----------------------------------------------------------------------- pi


def test_pi_session_and_messages(cache):
    _, conn = _ingested(cache)
    (sess,) = _rows(
        conn,
        "SELECT native_id, cwd, project_key, kind, started_at, ended_at, model, title"
        " FROM sessions WHERE harness = 'pi'",
    )
    assert sess == (
        "0000-uuid",
        "/tmp/proj",
        "-tmp-proj",
        "main",
        "2026-01-01T00:00:01.000Z",
        "2026-01-01T00:00:05.000Z",
        "model-delta",
        "Widget count",
    )
    msgs = _rows(
        conn,
        "SELECT m.native_id, m.role, m.text, m.model, m.stop_reason, m.input_tokens,"
        " m.output_tokens FROM messages m JOIN sessions s ON s.id = m.session_id"
        " WHERE s.harness = 'pi' ORDER BY m.ord",
    )
    assert [(r[0], r[1]) for r in msgs] == [
        ("aaaa1111", "user"),
        ("bbbb2222", "assistant"),
        ("cccc3333", "tool_result"),
        ("dddd4444", "assistant"),
        ("eeee5555", "assistant"),
    ]
    # model_change supplies the model for the assistant message that lacks one
    assert msgs[1][3:] == ("model-gamma", "toolCall", 1, 2)
    assert msgs[2][2] == "widget-one"
    assert msgs[3][3] == "model-delta"


def test_pi_fork_marks_main_path(cache):
    _, conn = _ingested(cache)
    assert dict(
        _rows(
            conn,
            "SELECT m.native_id, m.on_main_path FROM messages m"
            " JOIN sessions s ON s.id = m.session_id WHERE s.harness = 'pi'",
        )
    ) == {
        "aaaa1111": 1,
        "bbbb2222": 1,
        "cccc3333": 1,
        "dddd4444": 0,
        "eeee5555": 1,
    }


def test_pi_tool_call_links_its_result(cache):
    _, conn = _ingested(cache)
    (row,) = _rows(
        conn,
        "SELECT t.call_id, t.name, t.arguments, t.is_error, r.native_id"
        " FROM tool_calls t JOIN messages m ON m.id = t.message_id"
        " JOIN messages r ON r.id = t.result_message_id"
        " JOIN sessions s ON s.id = m.session_id WHERE s.harness = 'pi'",
    )
    assert row == ("tc1", "bash", '{"command": "ls"}', 0, "cccc3333")


def test_pi_v1_header_is_recorded_as_an_error(cache):
    errors, conn = _ingested(cache)
    assert errors == 1
    (row,) = _rows(
        conn, "SELECT relpath, status, error FROM files WHERE status = 'error'"
    )
    assert row[0].endswith("v1.jsonl")
    assert "v1 is unsupported" in row[2]


# ---------------------------------------------------------------------- dsh


def test_dsh_session_and_messages(cache):
    _, conn = _ingested(cache)
    (main,) = _rows(
        conn,
        "SELECT native_id, cwd, project_key, kind, parent_native_id, started_at,"
        " ended_at, model, title FROM sessions WHERE harness='dsh' AND kind='main'",
    )
    assert main == (
        "session-0000",
        "/tmp/proj",
        "--tmp-proj--",
        "main",
        None,
        "2023-11-14T22:13:21.000Z",
        "2023-11-14T22:13:25.000Z",
        "model-epsilon",
        "Widget count",
    )
    assert _rows(
        conn,
        "SELECT native_id, kind, parent_native_id FROM sessions"
        " WHERE harness='dsh' AND kind='subagent'",
    ) == [("session-0001", "subagent", "session-0000")]

    msgs = _rows(
        conn,
        "SELECT m.native_id, m.role, m.text, m.on_main_path, m.model, m.stop_reason,"
        " m.input_tokens, m.output_tokens FROM messages m"
        " JOIN sessions s ON s.id = m.session_id"
        " WHERE s.native_id = 'session-0000' ORDER BY m.ord",
    )
    # every chunk row is dropped: only the three real messages survive
    assert [(r[0], r[1], r[3]) for r in msgs] == [
        ("u1", "user", 1),
        ("a1", "assistant", 1),
        ("r1", "tool_result", 1),
    ]
    assert msgs[1][2] == "listing the widgets"
    assert msgs[1][4:] == ("model-epsilon", "toolCall", 1, 2)
    assert msgs[2][2] == "widget-one"


def test_dsh_tool_call_is_not_duplicated_by_the_call_row(cache):
    _, conn = _ingested(cache)
    rows = _rows(
        conn,
        "SELECT t.call_id, t.name, t.arguments, t.is_error, m.native_id, r.native_id"
        " FROM tool_calls t JOIN messages m ON m.id = t.message_id"
        " JOIN messages r ON r.id = t.result_message_id"
        " JOIN sessions s ON s.id = m.session_id WHERE s.harness = 'dsh'",
    )
    assert rows == [("c1", "bash", '{"command": "ls"}', 0, "a1", "r1")]


def test_dsh_truncated_tail_keeps_the_complete_prefix(tmp_path):
    root = build_cache(tmp_path, truncated=True)
    path = root / "raw/dsh/host/sessions/--tmp-proj--/session-0000/session.jsonl.zstd"
    lines = list(tr.decode_zstd_lines(path))
    assert len(lines) == len(DSH_BODY) + 1  # header + every complete body row
    assert all("lost to truncation" not in line for line in lines)

    errors, conn = _ingested(root)
    assert errors == 1  # only the pi v1 file
    assert _rows(
        conn,
        "SELECT count(*) FROM messages m JOIN sessions s ON s.id = m.session_id"
        " WHERE s.native_id = 'session-0000'",
    ) == [(3,)]


# The shape dsh actually writes: `tool-result` content items, the call id on the
# item and on message.source, and tool/call arguments as a JSON *string*.
DSH_NATIVE_TOOLS = [
    {
        "type": "user/message",
        "seq": 1,
        "time": 1700000001000,
        "data": {
            "id": "nu1",
            "role": "user",
            "content": [{"type": "text", "text": "count the widgets"}],
        },
    },
    {
        "type": "assistant/message",
        "seq": 2,
        "time": 1700000002000,
        "data": {
            "turn": 1,
            "step": 1,
            "message": {
                "id": "na1",
                "role": "assistant",
                "content": [{"type": "text", "text": "listing the widgets"}],
                "source": {"model": "model-epsilon", "provider": "provider-x"},
            },
        },
    },
    {
        "type": "tool/call",
        "seq": 3,
        "time": 1700000003000,
        "data": {
            "turn": 1,
            "step": 1,
            "callId": "call-ok",
            "name": "run_code",
            "arguments": '{"command": "ls"}',
        },
    },
    {
        "type": "tool/result",
        "seq": 4,
        "time": 1700000004000,
        "data": {
            "turn": 1,
            "step": 1,
            "message": {
                "id": "res-ok",
                "role": "toolResult",
                "source": {"kind": "tool", "callId": "call-ok"},
                "content": [
                    {
                        "type": "tool-result",
                        "toolCallId": "call-ok",
                        "isError": False,
                        "content": [{"type": "text", "text": "widget-one"}],
                    }
                ],
            },
        },
    },
    {
        "type": "tool/call",
        "seq": 5,
        "time": 1700000005000,
        "data": {
            "turn": 1,
            "step": 2,
            "callId": "call-bad",
            "name": "run_code",
            "arguments": "not json at all",
        },
    },
    {
        "type": "tool/result",
        "seq": 6,
        "time": 1700000006000,
        "data": {
            "turn": 1,
            "step": 2,
            "error": {"name": "ToolArgsError", "code": "INVALID_ARGS"},
            "message": {
                "id": "res-bad",
                "role": "toolResult",
                "source": {"kind": "tool", "callId": "call-bad"},
                "content": [
                    {
                        "type": "tool-result",
                        "toolCallId": "call-bad",
                        "isError": True,
                        "content": [{"type": "text", "text": "Error: bad arguments"}],
                    }
                ],
            },
        },
    },
    {
        "type": "tool/call",
        "seq": 7,
        "time": 1700000007000,
        "data": {"turn": 1, "step": 3, "callId": "call-row", "name": "run_code"},
    },
    {
        "type": "tool/result",
        "seq": 8,
        "time": 1700000008000,
        "data": {
            "turn": 1,
            "step": 3,
            "error": {"name": "ToolArgsError", "code": "INVALID_ARGS"},
            "message": {
                "id": "res-row",
                "role": "toolResult",
                "source": {"kind": "tool", "callId": "call-row"},
                "content": [
                    {
                        "type": "tool-result",
                        "toolCallId": "call-row",
                        "content": [{"type": "text", "text": "row-level failure"}],
                    }
                ],
            },
        },
    },
]


def _as_v4_result(row: dict) -> dict:
    """session.v4 writes a tool result as the message itself: toolCallId, isError and
    the text blocks sit at the message level instead of in a nested tool-result."""
    if row["type"] != "tool/result":
        return row
    message = row["data"]["message"]
    (block,) = message["content"]
    v4 = {
        "id": message["id"],
        "role": "tool",
        "source": message["source"],
        "toolCallId": block["toolCallId"],
        "isError": block.get("isError", False),
        "content": block["content"],
    }
    return {**row, "data": {**row["data"], "message": v4}}


@pytest.fixture(params=["session.jsonl.zstd", "session.v4.jsonl.zstd"])
def dsh_native_cache(tmp_path, request):
    """A cache holding one dsh session written the way dsh really writes tool rows,
    in the legacy/v3 result shape and in v4's."""
    root = tmp_path / "cache"
    session = root / "raw/dsh/host/sessions/--tmp-proj--/session-9999"
    session.mkdir(parents=True)
    rows = DSH_NATIVE_TOOLS
    if request.param == "session.v4.jsonl.zstd":
        rows = [_as_v4_result(r) for r in rows]
    (session / request.param).write_bytes(
        _frame([{**DSH_HEADER, "id": "session-9999"}]) + _frame(rows)
    )
    return root


def test_dsh_native_tool_results_link_and_carry_their_error_flag(dsh_native_cache):
    errors, conn = _ingested(dsh_native_cache)
    assert errors == 0
    assert _rows(
        conn,
        "SELECT t.call_id, t.is_error, r.native_id FROM tool_calls t"
        " JOIN messages r ON r.id = t.result_message_id ORDER BY t.call_id",
    ) == [
        ("call-bad", 1, "res-bad"),
        ("call-ok", 0, "res-ok"),
        ("call-row", 1, "res-row"),  # flagged by data.error alone
    ]


def test_dsh_tool_result_text_is_stored_and_indexed(dsh_native_cache):
    _, conn = _ingested(dsh_native_cache)
    assert _rows(
        conn,
        "SELECT native_id, text FROM messages WHERE role = 'tool_result' ORDER BY ord",
    ) == [
        ("res-ok", "widget-one"),
        ("res-bad", "Error: bad arguments"),
        ("res-row", "row-level failure"),
    ]
    assert _rows(
        conn,
        "SELECT m.native_id FROM messages_fts f JOIN messages m ON m.id = f.rowid"
        " WHERE messages_fts MATCH '\"widget-one\"'",
    ) == [("res-ok",)]


def test_dsh_arguments_are_unwrapped_from_their_json_string(dsh_native_cache):
    _, conn = _ingested(dsh_native_cache)
    assert _rows(
        conn, "SELECT call_id, arguments FROM tool_calls ORDER BY call_id"
    ) == [
        ("call-bad", '"not json at all"'),  # not JSON: kept as the string it is
        ("call-ok", '{"command": "ls"}'),
        ("call-row", "null"),
    ]


# dsh's bash tool marks a failed run only by appending "[exit code: N]" to the
# result text; isError/data.error stay unset even on a nonzero exit.
DSH_BASH_EXIT_CODE_TOOLS = [
    {
        "type": "user/message",
        "seq": 1,
        "time": 1700000001000,
        "data": {"id": "bu1", "role": "user", "content": [{"type": "text", "text": "run stuff"}]},
    },
    {
        "type": "assistant/message",
        "seq": 2,
        "time": 1700000002000,
        "data": {
            "turn": 1,
            "step": 1,
            "message": {
                "id": "ba1",
                "role": "assistant",
                "content": [{"type": "text", "text": "running it"}],
                "source": {"model": "model-epsilon"},
            },
        },
    },
    {
        "type": "tool/call",
        "seq": 3,
        "time": 1700000003000,
        "data": {"turn": 1, "step": 1, "callId": "bash-fail", "name": "bash", "arguments": '{"command": "false"}'},
    },
    {
        "type": "tool/result",
        "seq": 4,
        "time": 1700000004000,
        "data": {
            "turn": 1,
            "step": 1,
            "message": {
                "id": "bres-fail",
                "role": "toolResult",
                "content": [
                    {
                        "type": "tool-result",
                        "toolCallId": "bash-fail",
                        "isError": False,
                        "content": [{"type": "text", "text": "boom\n[exit code: 1]"}],
                    }
                ],
            },
        },
    },
    {
        "type": "tool/call",
        "seq": 5,
        "time": 1700000005000,
        "data": {"turn": 1, "step": 2, "callId": "bash-ok", "name": "bash", "arguments": '{"command": "true"}'},
    },
    {
        "type": "tool/result",
        "seq": 6,
        "time": 1700000006000,
        "data": {
            "turn": 1,
            "step": 2,
            "message": {
                "id": "bres-ok",
                "role": "toolResult",
                "content": [
                    {
                        "type": "tool-result",
                        "toolCallId": "bash-ok",
                        "isError": False,
                        "content": [{"type": "text", "text": "ok"}],
                    }
                ],
            },
        },
    },
    {
        "type": "tool/call",
        "seq": 7,
        "time": 1700000007000,
        "data": {"turn": 1, "step": 3, "callId": "read-fail", "name": "read", "arguments": '{"path": "x"}'},
    },
    {
        "type": "tool/result",
        "seq": 8,
        "time": 1700000008000,
        "data": {
            "turn": 1,
            "step": 3,
            "message": {
                "id": "rres",
                "role": "toolResult",
                "content": [
                    {
                        "type": "tool-result",
                        "toolCallId": "read-fail",
                        "isError": False,
                        # a non-bash tool's own output can legitimately contain the same
                        # text; it must not be read as that tool's exit status.
                        "content": [{"type": "text", "text": "grep hit: '[exit code: 1]'"}],
                    }
                ],
            },
        },
    },
]


@pytest.fixture
def dsh_bash_exit_cache(tmp_path):
    root = tmp_path / "cache"
    session = root / "raw/dsh/host/sessions/--tmp-proj--/session-8888"
    session.mkdir(parents=True)
    (session / "session.jsonl.zstd").write_bytes(
        _frame([{**DSH_HEADER, "id": "session-8888"}]) + _frame(DSH_BASH_EXIT_CODE_TOOLS)
    )
    return root


def test_dsh_bash_is_error_is_derived_from_the_exit_code_marker(dsh_bash_exit_cache):
    errors, conn = _ingested(dsh_bash_exit_cache)
    assert errors == 0
    assert _rows(
        conn,
        "SELECT t.call_id, t.name, t.is_error FROM tool_calls t ORDER BY t.call_id",
    ) == [
        ("bash-fail", "bash", 1),  # isError absent, but "[exit code: 1]" -> derived error
        ("bash-ok", "bash", 0),  # no exit-code marker at all -> untouched
        ("read-fail", "read", 0),  # non-bash tool: the marker text is not interpreted
    ]


# ------------------------------------------------------- claude tool results


CLAUDE_RESULT_LINES = [
    {
        "type": "assistant",
        "uuid": "ra1",
        "parentUuid": None,
        "timestamp": "2026-01-01T00:00:01.000Z",
        "message": {
            "role": "assistant",
            "model": "model-alpha",
            "content": [
                {"type": "tool_use", "id": "tu9", "name": "Read", "input": {"f": "a"}},
                {"type": "tool_use", "id": "tu8", "name": "Read", "input": {"f": "b"}},
            ],
        },
    },
    {
        "type": "user",
        "uuid": "rr1",
        "parentUuid": "ra1",
        "timestamp": "2026-01-01T00:00:02.000Z",
        "message": {
            "role": "user",
            "content": [
                {
                    "type": "tool_result",
                    "tool_use_id": "tu9",
                    "is_error": True,
                    "content": "<tool_use_error>File has not been read yet."
                    "</tool_use_error>",
                }
            ],
        },
    },
    {
        "type": "user",
        "uuid": "rr2",
        "parentUuid": "rr1",
        "timestamp": "2026-01-01T00:00:03.000Z",
        "message": {
            "role": "user",
            "content": [
                {
                    "type": "tool_result",
                    "tool_use_id": "tu8",
                    "is_error": False,
                    "content": [
                        {"type": "text", "text": "widget-one"},
                        {"type": "tool_reference", "name": "Read"},
                        {"type": "text", "text": "widget-two"},
                    ],
                }
            ],
        },
    },
]


def test_claude_tool_result_text_covers_both_content_shapes(tmp_path):
    path = tmp_path / "s9.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in CLAUDE_RESULT_LINES))
    parsed = tr.parse_claude(path, "raw/claude/host/projects/-tmp-proj/s9.jsonl")
    results = [m for m in parsed.messages if m.role == "tool_result"]
    # a plain string is the whole result; a block list keeps only its text blocks
    assert [m.text for m in results] == [
        "<tool_use_error>File has not been read yet.</tool_use_error>",
        "widget-one\nwidget-two",
    ]
    assert [m.results for m in results] == [[("tu9", True)], [("tu8", False)]]


CLAUDE_MIXED_RESULT_LINES = [
    {
        "type": "assistant",
        "uuid": "ma1",
        "parentUuid": None,
        "timestamp": "2026-01-01T00:00:01.000Z",
        "message": {
            "role": "assistant",
            "model": "model-alpha",
            "content": [{"type": "tool_use", "id": "tu7", "name": "Read", "input": {"f": "a"}}],
        },
    },
    {
        "type": "user",
        "uuid": "mr1",
        "parentUuid": "ma1",
        "timestamp": "2026-01-01T00:00:02.000Z",
        "message": {
            "role": "user",
            "content": [
                {"type": "text", "text": "the user typed this alongside the result"},
                {"type": "tool_result", "tool_use_id": "tu7", "content": "widget-one"},
            ],
        },
    },
]


def test_claude_tool_result_keeps_sibling_text_blocks(tmp_path):
    path = tmp_path / "s10.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in CLAUDE_MIXED_RESULT_LINES))
    parsed = tr.parse_claude(path, "raw/claude/host/projects/-tmp-proj/s10.jsonl")
    (result,) = [m for m in parsed.messages if m.role == "tool_result"]
    assert result.text == "the user typed this alongside the result\nwidget-one"


# ------------------------------------------------------------- cache tokens


def _write_lines(path: Path, records) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in records))
    return path


def test_every_harness_stores_cache_read_and_write_tokens(tmp_path):
    """Every harness reports `input` exclusive of the prompt cache, so the cache
    reads and writes must land in their own columns or processed volume is lost."""
    root = tmp_path / "cache"
    _write_lines(
        root / "raw/claude/host/projects/-tmp-proj/c1.jsonl",
        [
            {
                "type": "assistant",
                "uuid": "ca1",
                "parentUuid": None,
                "timestamp": "2026-01-01T00:00:01.000Z",
                "message": {
                    "role": "assistant",
                    "usage": {
                        "input_tokens": 2,
                        "output_tokens": 3,
                        "cache_read_input_tokens": 500,
                        "cache_creation_input_tokens": 70,
                    },
                    "content": [{"type": "text", "text": "claude reply"}],
                },
            }
        ],
    )
    _write_lines(
        root / "raw/pi/host/default/2026-01-01T00-00-00-000Z_p1.jsonl",
        [
            {"type": "session", "version": 3, "id": "p1", "cwd": "/tmp/proj"},
            {
                "type": "message",
                "id": "pa1",
                "parentId": None,
                "timestamp": "2026-01-01T00:00:01.000Z",
                "message": {
                    "role": "assistant",
                    "usage": {"input": 4, "output": 5, "cacheRead": 600, "cacheWrite": 80},
                    "content": [{"type": "text", "text": "pi reply"}],
                },
            },
        ],
    )
    d = root / "raw/dsh/host/sessions/--tmp-proj--/session-tok"
    d.mkdir(parents=True)
    body = json.loads(json.dumps(DSH_BODY[:4]))
    body[3]["data"]["usage"] = {
        "inputTokens": 6,
        "outputTokens": 7,
        "cacheReadTokens": 700,
        "cacheWriteTokens": 90,
    }
    (d / "session.v3.jsonl.zstd").write_bytes(
        _frame([{**DSH_HEADER, "id": "session-tok", "version": 3}]) + _frame(body)
    )

    errors, conn = _ingested(root)
    assert errors == 0
    assert _rows(
        conn,
        "SELECT harness, input_tokens, output_tokens, cache_read_tokens,"
        " cache_write_tokens FROM messages WHERE role = 'assistant' ORDER BY harness",
    ) == [
        ("claude", 2, 3, 500, 70),
        ("dsh", 6, 7, 700, 90),
        ("pi", 4, 5, 600, 80),
    ]
    conn.close()


def test_cache_tokens_stay_null_when_the_harness_omits_them(cache):
    _, conn = _ingested(cache)
    assert _rows(
        conn,
        "SELECT count(*) FROM messages WHERE role = 'assistant'"
        " AND (cache_read_tokens IS NOT NULL OR cache_write_tokens IS NOT NULL)",
    ) == [(0,)]
    conn.close()


# ------------------------------------------- claude subagents and per-call usage


def _claude_user(uuid: str, text: str) -> dict:
    return {
        "type": "user",
        "uuid": uuid,
        "parentUuid": None,
        "timestamp": "2026-01-01T00:00:01.000Z",
        "cwd": "/tmp/proj",
        "message": {"role": "user", "content": text},
    }


@pytest.mark.parametrize("padding", ["", "\0" * 32])  # what a crash can leave of a block
def test_a_record_torn_mid_file_costs_only_that_record(tmp_path, capsys, padding):
    """A full disk cuts a record short with no newline; the next append lands on the
    same line. The fragment is dropped, the glued record and the rest of the file kept."""
    first, torn, glued, last = (json.dumps(_claude_user(u, u)) for u in ("m1", "m2", "m3", "m4"))
    path = tmp_path / "s.jsonl"
    cut = torn.index("{", 1) + 1  # JSON that starts with `{` and NULs passes for UTF-32
    path.write_text(f"{first}\n{torn[:cut]}{padding}{glued}\n{last}\n")

    parsed = tr.parse_claude(path, "s.jsonl")

    assert [m.native_id for m in parsed.messages] == ["m1", "m3", "m4"]
    assert "torn: " in capsys.readouterr().err


def _claude_block_row(uuid: str, parent: str, msg_id: str, block: dict, usage: dict) -> dict:
    """One row of a multi-block API response: Claude Code writes a row per content
    block, each repeating the response's message.id and usage."""
    return {
        "type": "assistant",
        "uuid": uuid,
        "parentUuid": parent,
        "timestamp": "2026-01-01T00:00:02.000Z",
        "message": {
            "id": msg_id,
            "role": "assistant",
            "model": "model-alpha",
            "usage": usage,
            "content": [block],
        },
    }


def test_a_workflow_agent_nested_under_subagents_is_a_subagent_of_its_session(tmp_path):
    """Workflow agents live at `<session>/subagents/workflows/<run>/agent-<id>.jsonl`,
    two levels below a direct subagent; both belong to the session that owns `subagents/`."""
    root = tmp_path / "cache"
    proj = root / "raw/claude/host/projects/-tmp-proj"
    _write_lines(proj / "sess-1.jsonl", [_claude_user("m1", "main")])
    _write_lines(proj / "sess-1/subagents/agent-d1.jsonl", [_claude_user("d1", "direct")])
    _write_lines(
        proj / "sess-1/subagents/workflows/wf_run1/agent-w1.jsonl",
        [_claude_user("w1", "workflow")],
    )

    errors, conn = _ingested(root)
    assert errors == 0
    assert _rows(
        conn,
        "SELECT native_id, kind, parent_native_id, project_key FROM sessions"
        " WHERE harness = 'claude' ORDER BY native_id",
    ) == [
        ("agent-d1", "subagent", "sess-1", "-tmp-proj"),
        ("agent-w1", "subagent", "sess-1", "-tmp-proj"),
        ("sess-1", "main", None, "-tmp-proj"),
    ]
    conn.close()


def _token_rows(conn, native_id: str):
    return _rows(
        conn,
        "SELECT m.native_id, m.input_tokens, m.output_tokens, m.cache_read_tokens,"
        " m.cache_write_tokens FROM messages m JOIN sessions s ON s.id = m.session_id"
        " WHERE s.native_id = ? AND m.role = 'assistant' ORDER BY m.ord",
        native_id,
    )


def test_streamed_partial_usage_is_counted_once_at_its_final_value(tmp_path):
    """Subagent files carry partial streaming usage on a response's early rows; the
    response must count once, at each field's maximum, not summed and not first-row."""
    root = tmp_path / "cache"
    partial = {"input_tokens": 5, "output_tokens": 1, "cache_read_input_tokens": 100}
    final = {
        "input_tokens": 5,
        "output_tokens": 40,
        "cache_read_input_tokens": 100,
        "cache_creation_input_tokens": 20,
    }
    _write_lines(
        root / "raw/claude/host/projects/-tmp-proj/sess-2/subagents/agent-s1.jsonl",
        [
            _claude_user("u1", "go"),
            _claude_block_row("b1", "u1", "msg_1", {"type": "text", "text": "a"}, partial),
            _claude_block_row(
                "b2", "b1", "msg_1", {"type": "tool_use", "id": "t1", "name": "X", "input": {}},
                partial,
            ),
            _claude_block_row(
                "b3", "b2", "msg_1", {"type": "tool_use", "id": "t2", "name": "Y", "input": {}},
                final,
            ),
        ],
    )

    errors, conn = _ingested(root)
    assert errors == 0
    assert _token_rows(conn, "agent-s1") == [
        ("b1", None, None, None, None),
        ("b2", None, None, None, None),
        ("b3", 5, 40, 100, 20),
    ]
    conn.close()


def test_usage_repeated_across_a_responses_rows_is_counted_once(tmp_path):
    """Main-session files repeat the identical usage on every row of a response, so
    storing it per row would double a SUM over messages."""
    root = tmp_path / "cache"
    usage = {
        "input_tokens": 3,
        "output_tokens": 7,
        "cache_read_input_tokens": 50,
        "cache_creation_input_tokens": 10,
    }
    _write_lines(
        root / "raw/claude/host/projects/-tmp-proj/sess-3.jsonl",
        [
            _claude_user("u1", "go"),
            _claude_block_row("c1", "u1", "msg_2", {"type": "text", "text": "a"}, usage),
            _claude_block_row(
                "c2", "c1", "msg_2", {"type": "tool_use", "id": "t1", "name": "X", "input": {}},
                usage,
            ),
        ],
    )

    errors, conn = _ingested(root)
    assert errors == 0
    assert _token_rows(conn, "sess-3") == [
        ("c1", None, None, None, None),
        ("c2", 3, 7, 50, 10),
    ]
    conn.close()


# ---------------------------------------------------- native-id dedup (aliasing)


DUP_SESSION_LINE = {
    "type": "user",
    "uuid": "dup-session",
    "parentUuid": None,
    "timestamp": "2026-01-01T00:00:01.000Z",
    "cwd": "/tmp/repo",
    "message": {"role": "user", "content": "hello"},
}


def test_duplicate_native_id_across_aliased_project_dirs_keeps_one_session(tmp_path):
    """Two host project dirs can alias the same repo (e.g. a plain `~/dotfiles`
    symlink and `~/.dotted-name`), each holding a byte-identical copy of the same
    session. Ingest must keep exactly one row per (harness, native_id), not one
    per copy."""
    root = tmp_path / "cache"
    body = json.dumps(DUP_SESSION_LINE) + "\n"
    for alias in ("alias-a", "alias-b"):
        d = root / "raw/claude/host/projects" / alias
        d.mkdir(parents=True)
        # session id is the file stem; both files use the same one on purpose
        (d / "dup-session.jsonl").write_text(body)

    errors, conn = _ingested(root)
    assert errors == 0
    rows = _rows(
        conn, "SELECT project_key FROM sessions WHERE native_id = 'dup-session'"
    )
    assert len(rows) == 1  # only one alias's copy survived
    conn.close()


@pytest.mark.parametrize("longer_dir", ["proj-a", "proj-b"])  # either one is parsed first
def test_a_resumed_sessions_shorter_prefix_copy_is_dropped(tmp_path, longer_dir):
    """Resuming a session from a renamed checkout leaves the log up to the resume in
    the old project dir and all of it in the new one: only the longer copy is indexed."""
    root = tmp_path / "cache"
    records = [
        _claude_rec("u1", None, content="start"),
        _claude_rec("a1", "u1", rtype="assistant", content=[{"type": "text", "text": "ok"}]),
        _claude_rec("u2", "a1", content="resumed here"),
    ]
    shorter_dir = "proj-b" if longer_dir == "proj-a" else "proj-a"
    _write_lines(root / f"raw/claude/host/projects/{longer_dir}/resumed.jsonl", records)
    _write_lines(root / f"raw/claude/host/projects/{shorter_dir}/resumed.jsonl", records[:2])

    errors, conn = _ingested(root)
    assert errors == 0
    assert _rows(conn, "SELECT project_key FROM sessions WHERE native_id = 'resumed'") == [
        (longer_dir,),
    ]
    assert _rows(conn, "SELECT count(*) FROM messages") == [(3,)]
    conn.close()


def test_an_already_duplicated_database_heals_on_the_next_ingest(tmp_path):
    """Simulates the pre-fix state: two files already indexed as separate sessions
    under the same native_id, at a stale parser_version. Re-running `ingest` with
    no `--rebuild` must collapse them to one row — bumping PARSER_VERSION is what
    forces the stale duplicate to be re-parsed and caught by the dedup check."""
    root = tmp_path / "cache"
    body = json.dumps(DUP_SESSION_LINE) + "\n"
    paths = {}
    for alias in ("alias-a", "alias-b"):
        d = root / "raw/claude/host/projects" / alias
        d.mkdir(parents=True)
        p = d / "dup-session.jsonl"
        p.write_text(body)
        paths[alias] = p

    conn = tr.open_db(root)
    for alias, p in paths.items():
        st = p.stat()
        cur = conn.execute(
            "INSERT INTO files (harness, relpath, size, mtime, parser_version,"
            " status, parsed_at) VALUES ('claude', ?, ?, ?, ?, 'ok', '')",
            (
                p.relative_to(root).as_posix(),
                st.st_size,
                int(st.st_mtime),
                tr.PARSER_VERSION - 1,  # stale: forces a re-parse on next ingest
            ),
        )
        conn.execute(
            "INSERT INTO sessions (harness, native_id, file_id, kind)"
            " VALUES ('claude', 'dup-session', ?, 'main')",
            (cur.lastrowid,),
        )
    conn.commit()
    assert conn.execute(
        "SELECT count(*) FROM sessions WHERE native_id = 'dup-session'"
    ).fetchone()[0] == 2  # the fabricated pre-fix duplicated state
    conn.close()

    tr.ingest(root, rebuild=False)

    conn = tr.open_db(root)
    assert conn.execute(
        "SELECT count(*) FROM sessions WHERE native_id = 'dup-session'"
    ).fetchone()[0] == 1
    conn.close()


def test_a_native_id_collision_between_different_content_keeps_both_sessions(tmp_path):
    """A subagent tool can give its own log a generic filename (e.g. a workflow's
    journal.jsonl), which becomes that file's native_id too — so unrelated
    workflow runs collide on the SAME native_id despite being genuinely
    different content. Deduping on native_id alone would silently drop one of
    them; the content check must tell this apart from a true alias duplicate."""
    root = tmp_path / "cache"
    for alias, text in (("wf-a", "hello from workflow A"), ("wf-b", "a different workflow entirely")):
        d = root / "raw/claude/host/projects" / alias
        d.mkdir(parents=True)
        line = {
            "type": "user",
            "uuid": "journal",  # same filename -> same native_id in both
            "parentUuid": None,
            "timestamp": "2026-01-01T00:00:01.000Z",
            "cwd": "/tmp/repo",
            "message": {"role": "user", "content": text},
        }
        (d / "journal.jsonl").write_text(json.dumps(line) + "\n")

    errors, conn = _ingested(root)
    assert errors == 0
    rows = _rows(
        conn,
        "SELECT s.project_key, m.text FROM sessions s JOIN messages m"
        " ON m.session_id = s.id WHERE s.native_id = 'journal' ORDER BY s.project_key",
    )
    # both survive — neither is silently treated as a duplicate of the other
    assert rows == [
        ("wf-a", "hello from workflow A"),
        ("wf-b", "a different workflow entirely"),
    ]
    conn.close()


def test_messages_do_not_store_the_original_record(cache):
    _, conn = _ingested(cache)
    columns = {row[1] for row in conn.execute("PRAGMA table_info(messages)")}
    conn.close()
    assert "raw" not in columns


def test_two_logs_of_one_agent_that_differ_only_in_line_metadata_are_one_session(tmp_path):
    """Claude logs a workflow agent at subagents/agent-<id>.jsonl and again under
    subagents/workflows/<run>/; the second copy adds per-line metadata (version,
    entrypoint) but carries the same messages."""
    root = tmp_path / "cache"
    d = root / "raw/claude/host/projects/proj"
    d.mkdir(parents=True)
    (d / "dup-session.jsonl").write_text(json.dumps(DUP_SESSION_LINE) + "\n")
    tagged = {**DUP_SESSION_LINE, "version": "2.1.302", "entrypoint": "sdk-cli"}
    (d / "workflows").mkdir()
    (d / "workflows/dup-session.jsonl").write_text(json.dumps(tagged) + "\n")

    errors, conn = _ingested(root)

    assert _rows(conn, "SELECT count(*) FROM sessions WHERE native_id = 'dup-session'") == [(1,)]
    conn.close()


# ------------------------------------------------------------------ general


def test_ingest_reports_progress_slow_files_and_phase_timings(cache, capsys, monkeypatch):
    monkeypatch.setattr(tr, "PROGRESS_EVERY_S", 0.0)
    monkeypatch.setattr(tr, "SLOW_FILE_S", 0.0)
    tr.ingest(cache, rebuild=False)
    err = capsys.readouterr().err
    assert "progress: " in err
    assert "slow: raw/claude/host/projects/-tmp-proj/s1.jsonl parse=" in err
    assert "timing: files=" in err
    assert "timing: annotate=" in err


def test_ingest_is_incremental_and_rebuildable(cache, capsys):
    assert tr.ingest(cache, rebuild=False).errors == 1
    assert "parsed=5 unchanged=0 errors=1" in capsys.readouterr().out
    conn = tr.open_db(cache)
    before = _rows(
        conn,
        "SELECT (SELECT count(*) FROM sessions), (SELECT count(*) FROM messages),"
        " (SELECT count(*) FROM tool_calls), (SELECT count(*) FROM files)",
    )
    conn.close()

    tr.ingest(cache, rebuild=False)
    assert "parsed=0 unchanged=6 errors=0" in capsys.readouterr().out

    touched = cache / "raw/claude/host/projects/-tmp-proj/s1.jsonl"
    os.utime(touched, (1800000000, 1800000000))
    tr.ingest(cache, rebuild=False)
    assert "parsed=1 unchanged=5 errors=0" in capsys.readouterr().out

    tr.ingest(cache, rebuild=True)
    assert "parsed=5 unchanged=0 errors=1" in capsys.readouterr().out
    conn = tr.open_db(cache)
    after = _rows(
        conn,
        "SELECT (SELECT count(*) FROM sessions), (SELECT count(*) FROM messages),"
        " (SELECT count(*) FROM tool_calls), (SELECT count(*) FROM files)",
    )
    assert after == before == [(5, 18, 3, 6)]


def _content(root: Path) -> dict[str, list[tuple]]:
    """Every row of the index with its ids replaced by (session native_id, ord) keys."""
    conn = tr.open_db(root)
    key = "(SELECT s.native_id || '/' || m.ord FROM messages m JOIN sessions s" \
          " ON s.id = m.session_id WHERE m.id = {})"
    out = {
        "files": _rows(conn, "SELECT harness, relpath, status FROM files ORDER BY relpath"),
        "sessions": _rows(
            conn,
            "SELECT s.harness, s.native_id, f.relpath, cwd, project_key, kind,"
            " parent_native_id, started_at, ended_at, model, title, fingerprint"
            " FROM sessions s JOIN files f ON f.id = s.file_id ORDER BY 1, 2, 3",
        ),
        "messages": _rows(
            conn,
            f"SELECT {key.format('x.id')}, native_id, parent_native_id, on_main_path,"
            " role, ts, text, model, stop_reason, input_tokens, output_tokens, injected,"
            " norm_key, harness, cache_read_tokens, cache_write_tokens"
            " FROM messages x ORDER BY 1",
        ),
        "tool_calls": _rows(
            conn,
            f"SELECT {key.format('t.message_id')}, call_id, name, arguments,"
            f" {key.format('t.result_message_id')}, is_error, harness"
            " FROM tool_calls t ORDER BY 1, 2",
        ),
        "session_signals": _rows(
            conn,
            "SELECT s.harness, s.native_id, g.signals_version, g.message_count,"
            " g.ends_on_user, g.correction FROM session_signals g"
            " JOIN sessions s ON s.id = g.session_id ORDER BY 1, 2",
        ),
    }
    conn.close()
    return out


def test_a_full_build_and_an_incremental_ingest_store_identical_rows(tmp_path):
    full = build_cache(tmp_path / "full")
    tr.ingest(full, rebuild=True)
    incremental = tmp_path / "incremental"
    incremental.mkdir()
    tr.ingest(incremental, rebuild=False)  # an empty first generation
    shutil.copytree(full / "raw", incremental / "raw")
    assert tr.ingest(incremental, rebuild=False).parsed == 5  # the incremental path
    assert _content(full)["tool_calls"]  # the comparison covers result links
    assert _content(incremental) == _content(full)


def test_a_second_annotate_with_no_new_data_changes_no_rows(cache):
    tr.ingest(cache, rebuild=False)
    conn = tr.open_db(cache)
    conn.executescript(
        "CREATE TABLE updates (n INTEGER); INSERT INTO updates VALUES (0);"
        "CREATE TRIGGER count_updates AFTER UPDATE ON messages"
        " BEGIN UPDATE updates SET n = n + 1; END;"
    )
    conn.close()
    tr.annotate(cache)
    conn = tr.open_db(cache)
    assert _rows(conn, "SELECT n FROM updates") == [(0,)]
    conn.close()


def test_fts_finds_a_message_by_a_word_in_its_text(cache):
    _, conn = _ingested(cache)
    hits = _rows(
        conn,
        "SELECT m.native_id FROM messages_fts f JOIN messages m ON m.id = f.rowid"
        " JOIN sessions s ON s.id = m.session_id"
        " WHERE messages_fts MATCH 'shelf' AND s.harness = 'claude'"
        " ORDER BY m.native_id",
    )
    assert hits == [("sa1",), ("su1",)]

    # a re-parse must not leave the index stale
    tr.ingest(cache, rebuild=True)
    conn = tr.open_db(cache)
    assert _rows(
        conn,
        "SELECT count(*) FROM messages_fts WHERE messages_fts MATCH 'shelf'",
    ) == [(4,)]


def _pi_session(path: Path, word: str) -> Path:
    """A one-message pi session; `zz` sorts last, so its rows hold the top ids."""
    return _write_lines(path, [
        {"type": "session", "version": 3, "id": path.stem, "cwd": "/tmp/proj"},
        {"type": "message", "id": "m1", "message": {
            "role": "user", "content": [{"type": "text", "text": f"say {word}"}]}},
    ])


def _fts_hits(root: Path, word: str) -> int:
    conn = tr.open_db(root)
    # integrity-check raises if the index disagrees with the messages it covers
    conn.execute("INSERT INTO messages_fts(messages_fts) VALUES('integrity-check')")
    hits = conn.execute(
        "SELECT count(*) FROM messages_fts WHERE messages_fts MATCH ?", (word,)
    ).fetchone()[0]
    conn.close()
    return hits


def test_a_full_build_leaves_a_clean_full_text_index_covering_every_message(cache):
    _, conn = _ingested(cache)
    meta = dict(conn.execute("SELECT key, value FROM meta"))
    max_id = conn.execute("SELECT max(id) FROM messages").fetchone()[0]
    conn.close()
    assert (meta["fts_dirty"], meta["fts_max_id"]) == ("0", str(max_id))


def test_an_incrementally_reparsed_file_swaps_its_old_words_for_its_new_ones(cache):
    path = _pi_session(cache / "raw/pi/host/default/zz.jsonl", "aardvark")
    tr.ingest(cache, rebuild=False)
    _pi_session(path, "zebrafish")
    tr.ingest(cache, rebuild=False)
    assert (_fts_hits(cache, "aardvark"), _fts_hits(cache, "zebrafish")) == (0, 1)


def test_a_removed_files_words_leave_the_full_text_index(cache):
    path = _pi_session(cache / "raw/pi/host/default/zz.jsonl", "aardvark")
    tr.ingest(cache, rebuild=False)
    path.unlink()
    tr.ingest(cache, rebuild=False)
    assert _fts_hits(cache, "aardvark") == 0


def _signals(root: Path) -> dict[str, tuple]:
    """native_id -> (signals_version, message_count, ends_on_user, correction)."""
    conn = tr.open_db(root)
    rows = conn.execute(
        "SELECT s.native_id, g.signals_version, g.message_count, g.ends_on_user, g.correction"
        " FROM session_signals g JOIN sessions s ON s.id = g.session_id"
    ).fetchall()
    conn.close()
    return {r[0]: r[1:] for r in rows}


def test_ingest_stores_signals_for_main_sessions_only(cache):
    tr.ingest(cache, rebuild=False)
    conn = tr.open_db(cache)
    main = {r[0] for r in conn.execute("SELECT native_id FROM sessions WHERE kind = 'main'")}
    conn.close()
    assert set(_signals(cache)) == main


def test_an_incrementally_reparsed_file_gets_fresh_signals(cache):
    path = _pi_session(cache / "raw/pi/host/default/zz.jsonl", "aardvark")
    tr.ingest(cache, rebuild=False)
    assert _signals(cache)["zz"] == (tr.signals.SIGNALS_VERSION, 1, 1, None)

    _pi_session(path, "that again")  # a new size, so the run sees a changed file
    tr.ingest(cache, rebuild=False)
    assert _signals(cache)["zz"] == (tr.signals.SIGNALS_VERSION, 1, 1, "say that again")


def test_a_removed_files_session_loses_its_signals(cache):
    path = _pi_session(cache / "raw/pi/host/default/zz.jsonl", "aardvark")
    tr.ingest(cache, rebuild=False)
    path.unlink()
    tr.ingest(cache, rebuild=False)
    assert "zz" not in _signals(cache)


def test_a_signals_version_change_recomputes_every_row_without_reparsing(cache, monkeypatch):
    tr.ingest(cache, rebuild=False)
    before = _signals(cache)
    monkeypatch.setattr(tr.signals, "SIGNALS_VERSION", tr.signals.SIGNALS_VERSION + 1)

    assert tr.ingest(cache, rebuild=False).parsed == 0
    assert _signals(cache) == {
        native_id: (tr.signals.SIGNALS_VERSION, *row[1:]) for native_id, row in before.items()
    }


def test_a_failed_full_text_batch_builds_the_full_text_anew_and_the_run_succeeds(
    cache, monkeypatch
):
    tr.ingest(cache, rebuild=False)
    _pi_session(cache / "raw/pi/host/default/zz.jsonl", "aardvark")

    class FailingBatch(sqlite3.Connection):
        def execute(self, sql, *args):
            if sql.startswith("INSERT INTO messages_fts(rowid, text)"):
                raise sqlite3.OperationalError("disk full")
            return super().execute(sql, *args)

    real_connect = sqlite3.connect
    monkeypatch.setattr(
        sqlite3, "connect", lambda *a, **kw: real_connect(*a, factory=FailingBatch, **kw)
    )
    assert tr.main(["ingest", "--dest", str(cache)]) == 0
    monkeypatch.undo()
    conn = tr.open_db(cache)
    assert _rows(conn, "SELECT value FROM meta WHERE key = 'fts_dirty'") == [("0",)]
    assert _rows(conn, "SELECT count(*) FROM messages_fts WHERE messages_fts MATCH 'aardvark'") == [(1,)]
    conn.close()


def test_stats_table_counts_every_harness(cache):
    _, conn = _ingested(cache)
    table = tr.stats(conn)
    lines = [line.split() for line in table.splitlines()]
    assert lines[0] == [
        "harness",
        "files",
        "ok",
        "error",
        "sessions",
        "messages",
        "tool_calls",
    ]
    assert lines[1] == ["claude", "2", "2", "0", "2", "8", "1"]
    assert lines[2] == ["pi", "2", "1", "1", "1", "5", "1"]
    assert lines[3] == ["dsh", "2", "2", "0", "2", "5", "1"]
    assert lines[4] == ["total", "6", "5", "1", "5", "18", "3"]


def test_json_lines_splits_on_newline_only_and_drops_a_torn_tail(tmp_path):
    # U+2028 inside a JSON string is not a record boundary; a NUL-padded final
    # line is a crash-torn write and must not fail the whole file.
    good = '{"type": "user", "note": "line separator inside"}'
    path = tmp_path / "s.jsonl"
    path.write_text(good + "\n" + good + "\n" + "\x00" * 16, encoding="utf-8")
    assert list(tr._json_records(path)) == [json.loads(good)] * 2


# ------------------------------------------------- claude SessionStart context


def _hook_attachment(uuid: str, parent: str | None, attachment: dict) -> dict:
    return {
        "type": "attachment",
        "uuid": uuid,
        "parentUuid": parent,
        "timestamp": "2026-01-01T00:00:00.500Z",
        "attachment": attachment,
    }


def _session_start_success(uuid: str, parent: str | None, stdout: str) -> dict:
    return _hook_attachment(
        uuid,
        parent,
        {
            "type": "hook_success",
            "hookEvent": "SessionStart",
            "hookName": "SessionStart:startup",
            "content": "",
            "stdout": stdout,
            "stderr": "stderr-must-not-be-indexed",
            "exitCode": 0,
            "command": "command-must-not-be-indexed",
        },
    )


def _digest_stdout(text: str) -> str:
    return json.dumps(
        {
            "hookSpecificOutput": {
                "hookEventName": "SessionStart",
                "additionalContext": text,
            }
        }
    )


def _parse_lines(tmp_path, records):
    path = _write_lines(tmp_path / "ss.jsonl", records)
    return tr.parse_claude(path, "raw/claude/host/projects/-tmp-proj/ss.jsonl")


def test_session_start_hook_success_is_one_injected_system_row(tmp_path):
    parsed = _parse_lines(
        tmp_path,
        [
            _session_start_success("h1", None, _digest_stdout("widget digest alpha")),
            {**_claude_user("u1", "count the widgets"), "parentUuid": "h1"},
        ],
    )
    system = [m for m in parsed.messages if m.role == "system"]
    assert [(m.text, m.injected, m.native_id) for m in system] == [
        ("widget digest alpha", True, "h1")
    ]


def test_session_start_context_is_injected_in_the_index(tmp_path):
    root = tmp_path / "cache"
    _write_lines(
        root / "raw/claude/host/projects/-tmp-proj/ss.jsonl",
        [
            _session_start_success("h1", None, _digest_stdout("widget digest alpha")),
            {**_claude_user("u1", "count the widgets"), "parentUuid": "h1"},
        ],
    )
    errors, conn = _ingested(root)
    assert errors == 0
    assert _rows(conn, "SELECT role, text, injected FROM messages ORDER BY ord") == [
        ("system", "widget digest alpha", 1),
        ("user", "count the widgets", 0),
    ]


def test_session_start_context_in_both_record_kinds_is_one_row(tmp_path):
    parsed = _parse_lines(
        tmp_path,
        [
            _session_start_success("h1", None, _digest_stdout("widget digest alpha")),
            _hook_attachment(
                "h2",
                "h1",
                {
                    "type": "hook_additional_context",
                    "hookEvent": "SessionStart",
                    "hookName": "SessionStart",
                    "content": ["widget digest alpha"],
                },
            ),
        ],
    )
    assert [(m.role, m.text) for m in parsed.messages] == [
        ("system", "widget digest alpha")
    ]


def test_a_background_session_start_hooks_context_is_one_injected_system_row(tmp_path):
    # A hook that runs in the background answers later, in a record type of its own.
    parsed = _parse_lines(
        tmp_path,
        [
            _claude_user("u1", "count the widgets"),
            _hook_attachment(
                "h1",
                "u1",
                {
                    "type": "async_hook_response",
                    "processId": "async_hook_1",
                    "hookEvent": "SessionStart",
                    "hookName": "SessionStart:startup",
                    "stdout": _digest_stdout("widget digest alpha"),
                    "stderr": "stderr-must-not-be-indexed",
                    "exitCode": 0,
                },
            ),
        ],
    )
    assert [(m.role, m.text, m.injected) for m in parsed.messages] == [
        ("user", "count the widgets", False),
        ("system", "widget digest alpha", True),
    ]
    assert tr.COVERAGE["claude"]["rec:attachment/async_hook_response"].startswith("parsed")


def test_other_hook_attachments_are_never_indexed(tmp_path):
    parsed = _parse_lines(
        tmp_path,
        [
            _hook_attachment(
                "p1",
                None,
                {
                    "type": "hook_success",
                    "hookEvent": "PostToolUse",
                    "hookName": "PostToolUse:Bash",
                    "content": "tool output repeated",
                    "stdout": _digest_stdout("tool output repeated"),
                },
            ),
            _hook_attachment(
                "p2",
                "p1",
                {
                    "type": "hook_additional_context",
                    "hookEvent": "PostToolUse",
                    "hookName": "PostToolUse:Bash",
                    "content": ["tool output repeated"],
                },
            ),
        ],
    )
    assert parsed.messages == []


def test_session_start_non_json_stdout_is_skipped_without_error(tmp_path):
    parsed = _parse_lines(
        tmp_path,
        [
            _session_start_success("h1", None, "plain text, not json"),
            _session_start_success("h2", "h1", json.dumps(["not", "an", "object"])),
            _session_start_success("h3", "h2", ""),
        ],
    )
    assert parsed.messages == []


# ---------------------------------------------- lock, generations, exit codes

LOCK_HOLDER = """
import fcntl, os, sys, time
fd = os.open(sys.argv[1], os.O_RDWR | os.O_CREAT)
fcntl.flock(fd, fcntl.LOCK_EX)
os.write(fd, str(os.getpid()).encode())
print("held", flush=True)
time.sleep(600)
"""


@pytest.fixture
def hold_lock():
    """Start a subprocess that holds `<root>/ingest.lock` until killed."""
    procs = []

    def start(root: Path) -> subprocess.Popen:
        proc = subprocess.Popen(
            [sys.executable, "-c", LOCK_HOLDER, str(root / "ingest.lock")],
            stdout=subprocess.PIPE,
            text=True,
        )
        procs.append(proc)
        assert proc.stdout.readline() == "held\n"
        return proc

    yield start
    for proc in procs:
        proc.kill()
        proc.wait()


def _index_state(root: Path) -> dict:
    """Every byte of the index: the link target and each file under gens/."""
    state = {p.name: p.read_bytes() for p in sorted((root / "gens").iterdir())}
    state["link"] = os.readlink(root / "transcripts.db")
    return state


def _reader(root: Path) -> sqlite3.Connection:
    """Opens the index the way the review and query scripts do."""
    return sqlite3.connect(f"file:{root / 'transcripts.db'}?mode=ro", uri=True)


def _session_count(conn) -> int:
    return conn.execute("SELECT count(*) FROM sessions").fetchone()[0]


def test_ingest_exits_75_and_changes_nothing_while_another_run_holds_the_lock(
    cache, hold_lock, capsys
):
    tr.ingest(cache, rebuild=False)
    before = _index_state(cache)
    holder = hold_lock(cache)
    capsys.readouterr()

    assert tr.main(["ingest", "--dest", str(cache), "--rebuild"]) == 75
    assert f"another ingest is running (pid {holder.pid})" in capsys.readouterr().err
    assert _index_state(cache) == before


def test_ingest_says_when_it_parses_every_file_again(cache, capsys, monkeypatch):
    said = "parsing every file in the cache"
    tr.ingest(cache, rebuild=False)
    err = capsys.readouterr().err
    assert said in err and "a few minutes" in err
    assert "building the full-text index, which prints nothing until it is done" in err
    tr.ingest(cache, rebuild=False)
    assert said not in capsys.readouterr().err
    monkeypatch.setattr(tr, "PARSER_VERSION", tr.PARSER_VERSION + 1)
    tr.ingest(cache, rebuild=False)
    assert said in capsys.readouterr().err


def test_ingest_succeeds_once_the_lock_holder_is_killed(cache, hold_lock):
    holder = hold_lock(cache)
    holder.send_signal(signal.SIGKILL)
    holder.wait()

    assert tr.main(["ingest", "--dest", str(cache)]) == 0


def test_annotate_exits_75_while_another_run_holds_the_lock(cache, hold_lock):
    tr.ingest(cache, rebuild=False)
    hold_lock(cache)

    assert tr.main(["annotate", "--dest", str(cache)]) == 75


def test_annotate_exits_0_however_many_messages_it_flags(cache):
    tr.ingest(cache, rebuild=False)

    assert tr.main(["annotate", "--dest", str(cache), "--min-sessions", "1"]) == 0


def test_a_full_build_is_annotated_before_it_goes_live(cache, monkeypatch):
    tr.ingest(cache, rebuild=False)
    live = cache / "transcripts.db"
    seen = []
    real = tr._annotate

    def spy(conn, *args, **kw):
        seen.append((Path(conn.execute("PRAGMA database_list").fetchone()[2]).name, Path(os.readlink(live)).name))
        return real(conn, *args, **kw)

    monkeypatch.setattr(tr, "_annotate", spy)
    tr.ingest(cache, rebuild=True)

    annotated, live_at_the_time = seen[0]
    assert annotated != live_at_the_time
    assert Path(os.readlink(live)).name == annotated


def test_a_full_build_never_scans_a_table_to_delete_a_message(cache, monkeypatch):
    """A resumed session replaces its shorter copy during the build. SQLite looks up every
    foreign key that points at a deleted row: without an index, one whole scan per row."""
    unindexed = []
    real = tr._ingest_files

    def spy(conn, *args, **kw):
        for (table,) in _rows(conn, "SELECT name FROM sqlite_master WHERE type = 'table'"):
            indexed = {col[1] for col in _rows(conn, f"PRAGMA table_info({table})") if col[5] == 1}
            for index in _rows(conn, f"PRAGMA index_list({table})"):
                indexed.add(_rows(conn, f"PRAGMA index_info({index[1]})")[0][2])
            keys = {fk[3] for fk in _rows(conn, f"PRAGMA foreign_key_list({table})")}
            unindexed.extend((table, key) for key in keys - indexed)
        return real(conn, *args, **kw)

    monkeypatch.setattr(tr, "_ingest_files", spy)
    tr.ingest(cache, rebuild=True)
    assert unindexed == []


def test_the_full_text_build_searches_its_own_index_instead_of_scanning_it(cache):
    """FTS5 deletes each segment it merges away by a range of ids. Statistics taken while the
    table was empty made SQLite scan all of it each time: 28 minutes instead of 2."""
    tr.ingest(cache, rebuild=True)
    conn = sqlite3.connect(cache / "transcripts.db")  # not open_db: it renews the statistics
    plan = _rows(conn, "EXPLAIN QUERY PLAN DELETE FROM messages_fts_data WHERE id >= ? AND id <= ?",
                 1, 2)
    conn.close()
    assert [step[3].split()[0] for step in plan] == ["SEARCH"]


def test_a_reader_opened_before_a_rebuild_keeps_reading_the_old_generation(cache):
    tr.ingest(cache, rebuild=False)
    old = _reader(cache)
    assert _session_count(old) == 5
    (cache / "raw/claude/host/projects/-tmp-proj/s1/subagents/agent-a.jsonl").unlink()

    tr.ingest(cache, rebuild=True)

    assert _session_count(old) == 5
    assert _session_count(_reader(cache)) == 4


def test_the_first_full_build_replaces_a_plain_database_with_a_symlink(cache):
    plain = tr.open_db(cache)  # an index from before generations: a plain file
    plain.execute("CREATE TABLE leftover (x)")
    plain.commit()
    (cache / "transcripts.db-shm").touch()  # as if a reader still held the old file
    (cache / "transcripts.db-wal").touch()
    plain.close()

    tr.ingest(cache, rebuild=True)

    live = cache / "transcripts.db"
    assert live.is_symlink()
    assert [p.name for p in (cache / "gens").iterdir()] == [Path(os.readlink(live)).name]
    assert not (cache / "transcripts.db-wal").exists()
    assert not (cache / "transcripts.db-shm").exists()


def test_a_parser_version_change_compares_every_file_and_keeps_the_ids_of_equal_rows(cache, monkeypatch):
    tr.ingest(cache, rebuild=False)
    first = os.readlink(cache / "transcripts.db")
    rows = "SELECT id, text FROM messages ORDER BY id"
    before = _rows(tr.open_db(cache), rows)
    monkeypatch.setattr(tr, "PARSER_VERSION", tr.PARSER_VERSION + 1)

    assert tr.ingest(cache, rebuild=False).parsed == 5

    assert os.readlink(cache / "transcripts.db") == first
    assert _rows(tr.open_db(cache), rows) == before
    assert _rows(tr.open_db(cache), "SELECT value FROM meta WHERE key = 'parser_version'") == [
        (str(tr.PARSER_VERSION),)
    ]


def test_an_older_parser_never_rebuilds_a_newer_ones_index(cache, monkeypatch):
    tr.ingest(cache, rebuild=False)
    first = os.readlink(cache / "transcripts.db")
    monkeypatch.setattr(tr, "PARSER_VERSION", tr.PARSER_VERSION - 1)

    with pytest.raises(RuntimeError, match="newer than this code"):
        tr.ingest(cache, rebuild=False)
    assert os.readlink(cache / "transcripts.db") == first


def test_an_unchanged_parser_version_stays_incremental(cache):
    tr.ingest(cache, rebuild=False)
    first = os.readlink(cache / "transcripts.db")

    tr.ingest(cache, rebuild=False)

    assert os.readlink(cache / "transcripts.db") == first


def test_a_newer_schema_is_refused_rather_than_rebuilt(cache):
    tr.ingest(cache, rebuild=False)
    conn = tr.open_db(cache)
    conn.execute(f"PRAGMA user_version = {tr.SCHEMA_VERSION + 1}")
    conn.close()
    first = os.readlink(cache / "transcripts.db")

    with pytest.raises(RuntimeError, match="newer than this code"):
        tr.ingest(cache, rebuild=False)
    assert os.readlink(cache / "transcripts.db") == first


def test_cmd_ingest_exits_0_and_reports_the_count_when_a_file_fails_to_parse(cache, capsys):
    assert tr.main(["ingest", "--dest", str(cache)]) == 0  # the pi v1 fixture fails

    assert "errors: 1 files failed to parse or to be read" in capsys.readouterr().err
    (row,) = _rows(tr.open_db(cache), "SELECT relpath FROM files WHERE status = 'error'")
    assert row[0].endswith("v1.jsonl")


# ------------------------------------------- native authorship, kept records, coverage


def _claude_rec(uuid, parent, rtype="user", content="hi", **extra) -> dict:
    return {
        "type": rtype,
        "uuid": uuid,
        "parentUuid": parent,
        "timestamp": "2026-01-01T00:00:01.000Z",
        "cwd": "/tmp/proj",
        "message": {"role": rtype, "content": content},
        **extra,
    }


def _queued(uuid, parent, prompt, kind=None) -> dict:
    origin = {"origin": {"kind": kind}} if kind else {}
    return _hook_attachment(uuid, parent, {"type": "queued_command", "prompt": prompt, **origin})


def test_claude_turns_the_harness_wrote_are_injected_system_rows(tmp_path):
    parsed = _parse_lines(tmp_path, [
        _claude_rec("h", None, content="fix the build", origin={"kind": "human"}),
        _claude_rec("m", "h", content="Stop hook feedback: add a status line", isMeta=True),
        _claude_rec("c", "m", content="This session is being continued", isCompactSummary=True),
        _claude_rec("t", "c", content="task done", origin={"kind": "task-notification"}),
        _claude_rec("o", "t", content="<task-notification>old</task-notification>"),
        _claude_rec("u", "o", content="no, stop"),
    ])
    assert [(m.native_id, m.role, m.injected) for m in parsed.messages] == [
        ("h", "user", False), ("m", "system", True), ("c", "system", True),
        ("t", "system", True), ("o", "system", True), ("u", "user", False),
    ]


@pytest.mark.parametrize("records,kind", [
    ([_claude_rec("a", None, entrypoint="sdk-cli")], "scripted"),
    ([_claude_rec("a", None, entrypoint="sdk-cli"),
      _claude_rec("b", "a", content="done", entrypoint="sdk-cli",
                  origin={"kind": "task-notification"})], "scripted"),
    # A person on a phone starts one through the SDK too.
    ([_claude_rec("a", None, entrypoint="sdk-cli", origin={"kind": "human"})], "main"),
    ([_claude_rec("a", None, entrypoint="sdk-cli"), _queued("b", "a", "wait", "human")], "main"),
    ([_claude_rec("a", None, entrypoint="cli")], "main"),
    ([_claude_rec("a", None)], "main"),  # an older log names no entrypoint
])
def test_a_claude_session_a_script_started_is_scripted(tmp_path, records, kind):
    assert _parse_lines(tmp_path, records).session.kind == kind


def test_a_scripted_sessions_subagent_stays_a_subagent(tmp_path):
    path = _write_lines(tmp_path / "agent-a.jsonl", [_claude_rec("a", None, entrypoint="sdk-cli")])
    parsed = tr.parse_claude(path, "raw/claude/host/projects/-tmp-proj/s1/subagents/agent-a.jsonl")
    assert (parsed.session.kind, parsed.session.parent_native_id) == ("subagent", "s1")


def test_injected_claude_turns_stay_injected_after_annotate(tmp_path):
    """annotate recomputes `injected` from scratch; a system row survives that."""
    root = tmp_path / "cache"
    _write_lines(root / "raw/claude/host/projects/-tmp-proj/s.jsonl", [
        _claude_rec("h", None, content="fix it"),
        _claude_rec("m", "h", content="a reminder", isMeta=True),
    ])
    errors, conn = _ingested(root)
    assert errors == 0
    assert _rows(conn, "SELECT native_id, role, injected FROM messages ORDER BY ord") == [
        ("h", "user", 0), ("m", "system", 1),
    ]


def test_a_claude_mid_turn_prompt_is_one_row_in_its_place(tmp_path):
    parsed = _parse_lines(tmp_path, [
        _claude_rec("u1", None, content="start"),
        _claude_rec("a1", "u1", rtype="assistant", content=[{"type": "text", "text": "working"}]),
        _queued("q1", "a1", "actually use sqlite", "human"),
        _queued("q2", "q1", "<task-notification>x</task-notification>"),
        _queued("q3", "q2", "repeat me"),
        _claude_rec("u2", "q3", content="repeat me\n<system-reminder>r</system-reminder>"),
        _queued("q4", "u2", "quoted later"),
        _claude_rec("c", "q4", content="Summary. All user messages: - quoted later - more",
                    isCompactSummary=True),
    ])
    assert [(m.native_id, m.role) for m in parsed.messages] == [
        ("u1", "user"), ("a1", "assistant"), ("q1", "user"), ("q2", "system"),
        ("u2", "user"), ("q4", "user"), ("c", "system"),
    ]
    assert parsed.messages[2].text == "actually use sqlite"
    assert [m.ord for m in parsed.messages] == list(range(7))


def test_a_claude_mid_turn_prompt_said_again_later_is_kept(tmp_path):
    """Short replies repeat: "yes" at 01:00 is not a copy of the "yes" at 03:00."""
    parsed = _parse_lines(tmp_path, [
        _claude_rec("u1", None, content="start"),
        _queued("q1", "u1", "yes", "human") | {"timestamp": "2026-01-01T01:00:00.000Z"},
        _queued("q2", "q1", "yes", "human") | {"timestamp": "2026-01-01T02:59:00.000Z"},
        _claude_rec("u2", "q2", content="yes", timestamp="2026-01-01T03:00:00.000Z"),
    ])
    assert [m.native_id for m in parsed.messages] == ["u1", "q1", "u2"]


def test_a_claude_output_style_is_one_system_row_per_change(tmp_path):
    def style(uuid, parent, prompt):
        return _queued(uuid, parent, "") | {"attachment": {
            "type": "output_style_instructions", "style": {"name": "terse", "prompt": prompt}}}

    parsed = _parse_lines(tmp_path, [
        style("s1", None, "Answer in one line."),
        _claude_rec("u1", "s1", content="hi"),
        style("s2", "u1", "Answer in one line."),
        style("s3", "s2", "Answer in two lines."),
    ])
    assert [(m.native_id, m.role, m.text) for m in parsed.messages] == [
        ("s1", "system", "Output style: terse\n\nAnswer in one line."),
        ("u1", "user", "hi"),
        ("s3", "system", "Output style: terse\n\nAnswer in two lines."),
    ]


def test_claude_main_path_runs_through_records_that_are_not_indexed(tmp_path):
    parsed = _parse_lines(tmp_path, [
        _claude_rec("u1", None, content="go"),
        _hook_attachment("h1", "u1", {"type": "hook_success", "hookEvent": "PostToolUse"}),
        {"type": "system", "subtype": "turn_duration", "uuid": "s1", "parentUuid": "h1"},
        _claude_rec("a1", "s1", rtype="assistant", content=[{"type": "text", "text": "done"}]),
    ])
    assert [(m.native_id, m.parent_native_id, m.on_main_path) for m in parsed.messages] == [
        ("u1", None, True), ("a1", "u1", True),
    ]


def test_claude_custom_title_wins_and_an_api_error_is_its_stop_reason(tmp_path):
    parsed = _parse_lines(tmp_path, [
        {"type": "custom-title", "customTitle": "mine"},
        _claude_rec("u1", None, content="go"),
        _claude_rec("a1", "u1", rtype="assistant", content=[{"type": "text", "text": "API Error"}],
                    isApiErrorMessage=True, error="rate_limit"),
        {"type": "ai-title", "aiTitle": "generated"},
    ])
    assert parsed.session.title == "mine"
    assert parsed.messages[-1].stop_reason == "api_error:rate_limit"


def test_a_claude_session_that_ends_on_an_api_error_keeps_its_model(tmp_path):
    def answer(uuid, parent, model):
        rec = _claude_rec(uuid, parent, rtype="assistant", content=[{"type": "text", "text": "x"}])
        rec["message"]["model"] = model
        return rec

    parsed = _parse_lines(tmp_path, [
        _claude_rec("u1", None, content="go"),
        answer("a1", "u1", "claude-opus-5-5"),
        answer("a2", "a1", "<synthetic>") | {"isApiErrorMessage": True, "error": "rate_limit"},
    ])
    assert parsed.session.model == "claude-opus-5-5"


def _parse_dsh_rows(tmp_path, rows):
    path = tmp_path / "s" / "session.jsonl.zstd"
    path.parent.mkdir(parents=True)
    path.write_bytes(_frame([DSH_HEADER]) + _frame(rows))
    return tr.parse_dsh(path, "raw/dsh/host/sessions/--tmp-proj--/s/session.jsonl.zstd")


def _dsh_user(seq: int, kind: str, text: str) -> dict:
    return {"type": "user/message", "seq": seq, "time": 1700000000000 + seq, "data": {
        "id": f"u{seq}", "role": "user", "source": {"kind": kind},
        "content": [{"type": "text", "text": text}],
    }}


def test_dsh_injected_turns_compaction_summaries_and_interrupts_are_kept(tmp_path):
    parsed = _parse_dsh_rows(tmp_path, [
        _dsh_user(1, "user", "fix it"),
        _dsh_user(2, "goal", "keep going"),
        {"type": "assistant/message", "seq": 3, "time": 1700000000003, "data": {
            "interrupted": True,
            "message": {"id": "a3", "role": "assistant", "content": [{"type": "text", "text": "half"}]},
        }},
        {"type": "compaction/summary", "seq": 4, "time": 1700000000004, "data": {
            "compactionId": "c4", "summary": [{"type": "text", "text": "## Summary"}],
        }},
    ])
    assert [(m.native_id, m.role, m.injected, m.stop_reason, m.text) for m in parsed.messages] == [
        ("u1", "user", False, None, "fix it"),
        ("u2", "system", True, None, "keep going"),
        ("a3", "assistant", False, "interrupted", "half"),
        ("c4", "system", True, None, "## Summary"),
    ]


def test_a_dsh_tool_call_block_without_its_call_row_is_kept(tmp_path):
    parsed = _parse_dsh_rows(tmp_path, [
        {"type": "assistant/message", "seq": 1, "time": 1700000000001, "data": {"message": {
            "id": "a1", "role": "assistant",
            "content": [{"type": "tool-call", "id": "c1", "name": "bash", "arguments": {"command": "ls"}}],
        }}},
    ])
    assert [(c.call_id, c.name) for c in parsed.messages[0].tool_calls] == [("c1", "bash")]


def test_ingest_names_a_record_shape_coverage_does_not_know(tmp_path, capsys):
    root = tmp_path / "cache"
    _write_lines(root / "raw/claude/host/projects/-tmp-proj/s.jsonl", [
        _claude_rec("u1", None, content="go"), {"type": "brand-new-record"},
    ])
    errors, _ = _ingested(root)
    assert errors == 0
    assert "coverage: claude rec:brand-new-record unknown x1" in capsys.readouterr().err


def test_coverage_exits_0_on_known_shapes_and_1_on_an_unknown_one(cache, capsys):
    assert tr.main(["coverage", "--dest", str(cache)]) == 0
    _write_lines(cache / "raw/claude/host/projects/-tmp-proj/new.jsonl", [
        _claude_rec("u1", None, content="go"), {"type": "surprise"},
    ])
    assert tr.main(["coverage", "--dest", str(cache)]) == 1
    assert "claude\trec:surprise\t1\tUNKNOWN" in capsys.readouterr().out


def _annotated_user_rows(tmp_path, texts_per_session):
    """Index one user row per text in each of three sessions, annotate, return (text, injected)."""
    conn = tr.open_db(tmp_path)
    conn.execute("INSERT INTO files (id, harness, relpath, size, mtime, parser_version, status,"
                 " parsed_at) VALUES (1, 'claude', 'a.jsonl', 1, 1, ?, 'ok', 'now')",
                 (tr.PARSER_VERSION,))
    for n in range(3):
        sid = conn.execute("INSERT INTO sessions (harness, native_id, file_id, kind)"
                           " VALUES ('claude', ?, 1, 'main')", (f"s{n}",)).lastrowid
        for ord_, text in enumerate(texts_per_session):
            conn.execute("INSERT INTO messages (session_id, ord, on_main_path, role, text,"
                         " norm_key) VALUES (?, ?, 1, 'user', ?, ?)",
                         (sid, ord_, text, tr._norm_key(text)))
    conn.commit()
    conn.close()
    tr.annotate(tmp_path)
    conn = sqlite3.connect(tmp_path / "transcripts.db")
    rows = dict(conn.execute("SELECT DISTINCT text, injected FROM messages"))
    conn.close()
    return rows


def test_annotate_never_flags_a_short_reply_the_human_typed_in_many_sessions(tmp_path):
    assert _annotated_user_rows(tmp_path, ["yes"]) == {"yes": 0}


def test_annotate_flags_long_text_repeated_across_sessions(tmp_path):
    standing = "Always check for a dev container first. " * 10
    assert _annotated_user_rows(tmp_path, [standing]) == {standing: 1}


def _remote_control_session(root: Path) -> Path:
    """A main log, Remote Control's mirror of its tail, and a subagent beside the mirror."""
    proj = root / "raw/claude/host/projects/-tmp-proj"
    turns = [_claude_rec("u1", None, content="start"),
             _claude_rec("u2", "u1", content="more"),
             _claude_rec("u3", "u2", content="done")]
    _write_lines(proj / "sess-rc.jsonl", turns)
    _write_lines(proj / "sess-rc/remote-control/sess-rc.jsonl", turns[1:])
    _write_lines(proj / "sess-rc/remote-control/sess-rc/subagents/agent-r1.jsonl",
                 [_claude_user("r1", "sub")])
    return proj


def test_a_remote_control_mirror_is_not_a_second_main_session(tmp_path):
    root = tmp_path / "cache"
    _remote_control_session(root)

    errors, conn = _ingested(root)

    assert errors == 0
    assert _rows(conn, "SELECT native_id, kind, parent_native_id FROM sessions"
                       " ORDER BY native_id") == [
        ("agent-r1", "subagent", "sess-rc"),
        ("sess-rc", "main", None),
    ]
    conn.close()


def test_an_indexed_remote_control_mirror_is_dropped_on_the_next_incremental_run(
        tmp_path, monkeypatch):
    root = tmp_path / "cache"
    _remote_control_session(root)
    with monkeypatch.context() as m:  # an index built before mirrors were recognized
        m.setattr(tr, "_is_remote_control_copy", lambda path: False)
        tr.ingest(root, False)
    conn = tr.open_db(root)
    assert _rows(conn, "SELECT count(*) FROM sessions WHERE kind = 'main'") == [(2,)]
    conn.close()

    errors, conn = _ingested(root)

    assert errors == 0
    assert _rows(conn, "SELECT f.relpath FROM sessions s JOIN files f ON f.id = s.file_id"
                       " WHERE s.kind = 'main'") == [
        ("raw/claude/host/projects/-tmp-proj/sess-rc.jsonl",)]
    conn.close()


def test_a_subagent_starts_at_its_own_first_record_not_the_copied_parent_turn(tmp_path):
    """Claude copies the parent's opening turn into each subagent log as an injected row
    carrying the parent's (earlier) timestamp."""
    root = tmp_path / "cache"
    copied = _queued("p1", None, "the parent's request", kind="unclassified")
    copied["timestamp"] = "2026-01-01T00:00:00.000Z"
    brief = _claude_rec("b1", "p1", content="the brief")
    brief["timestamp"] = "2026-01-01T05:00:00.000Z"
    _write_lines(root / "raw/claude/host/projects/-tmp-proj/s9/subagents/agent-x.jsonl",
                 [copied, brief])

    errors, conn = _ingested(root)

    assert errors == 0
    assert _rows(conn, "SELECT started_at, ended_at FROM sessions WHERE native_id = 'agent-x'") == [
        ("2026-01-01T05:00:00.000Z", "2026-01-01T05:00:00.000Z")]
    conn.close()


# ------------------------------------- call durations, turn durations, hook hints, task output


def _at(uuid, parent, ts, rtype="user", content="hi", **extra) -> dict:
    return {**_claude_rec(uuid, parent, rtype, content, **extra), "timestamp": ts}


def _tool_use(call_id, **inp) -> list:
    return [{"type": "tool_use", "id": call_id, "name": "Bash", "input": {"command": "x", **inp}}]


def _tool_result(call_id, text="done") -> list:
    return [{"type": "tool_result", "tool_use_id": call_id, "content": text}]


def _notification(call_id, output_file=None) -> str:
    out = f"<output-file>{output_file}</output-file>" if output_file else ""
    return (f"<task-notification><task-id>t1</task-id><tool-use-id>{call_id}</tool-use-id>"
            f"{out}<status>completed</status></task-notification>")


def _calls(parsed) -> dict:
    return {c.call_id: (c.duration_ms, c.background) for m in parsed.messages for c in m.tool_calls}


def test_a_call_runs_from_its_call_started_record_to_its_result(tmp_path):
    parsed = _parse_lines(tmp_path, [
        _at("u", None, "2026-01-01T00:00:00.000Z", content="go"),
        _at("a", "u", "2026-01-01T00:00:01.000Z", "assistant", _tool_use("c1")),
        {"type": "call-started", "toolUseId": "c1", "timestamp": "2026-01-01T00:00:01.200Z"},
        _at("r", "a", "2026-01-01T00:00:03.000Z", content=_tool_result("c1")),
        _at("a2", "r", "2026-01-01T00:00:04.000Z", "assistant", _tool_use("c2")),
        _at("r2", "a2", "2026-01-01T00:00:04.500Z", content=_tool_result("c2")),
    ])
    # c1 from its call-started record, c2 (no such record) from its message
    assert _calls(parsed) == {"c1": (1800, False), "c2": (500, False)}


def test_a_background_call_runs_until_its_task_notification(tmp_path):
    parsed = _parse_lines(tmp_path, [
        _at("u", None, "2026-01-01T00:00:00.000Z", content="go"),
        _at("a", "u", "2026-01-01T00:00:01.000Z", "assistant",
            _tool_use("bg", run_in_background=True) + _tool_use("lost", run_in_background=True)),
        _at("r", "a", "2026-01-01T00:00:01.100Z", content=_tool_result("bg", "running in background")),
        _at("r2", "r", "2026-01-01T00:00:01.100Z", content=_tool_result("lost", "running")),
        # delivered with a preamble before the tag, as Claude sometimes writes it
        _at("n", "r2", "2026-01-01T00:01:01.000Z",
            content="[SYSTEM NOTIFICATION - NOT USER INPUT]\n" + _notification("bg"),
            origin={"kind": "task-notification"}),
    ])
    # the launch acknowledgement is not the end; a task that never reported has no duration
    assert _calls(parsed) == {"bg": (60000, True), "lost": (None, True)}


def test_a_turn_duration_lands_on_the_turns_last_message(tmp_path):
    parsed = _parse_lines(tmp_path, [
        _at("u", None, "2026-01-01T00:00:00.000Z", content="go"),
        _at("a", "u", "2026-01-01T00:00:05.000Z", "assistant", "done"),
        {"type": "system", "subtype": "stop_hook_summary", "uuid": "s", "parentUuid": "a",
         "timestamp": "2026-01-01T00:00:05.100Z", "hookAdditionalContext": ["cite evidence"]},
        {"type": "system", "subtype": "turn_duration", "uuid": "t", "parentUuid": "s",
         "durationMs": 5100, "timestamp": "2026-01-01T00:00:05.200Z"},
    ])
    # the Stop hook's row sits after the turn's last message; the duration skips it
    assert [(m.native_id, m.role, m.turn_ms) for m in parsed.messages] == [
        ("u", "user", None), ("a", "assistant", 5100), ("s", "system", None)]


def _hook(uuid, parent, kind, event, tool_use, text, name=None) -> dict:
    body = ({"stdout": json.dumps({"hookSpecificOutput": {"additionalContext": text}})}
            if kind == "hook_success" else {"content": [text]})
    return _hook_attachment(uuid, parent, {"type": kind, "hookEvent": event,
                                           "hookName": name or event, "toolUseID": tool_use, **body})


def test_prompt_and_pre_tool_hook_context_is_one_labelled_row_per_firing(tmp_path):
    parsed = _parse_lines(tmp_path, [
        _hook("p1", None, "hook_additional_context", "UserPromptSubmit", "hook-1", "answer first"),
        _hook("h1", "p1", "hook_success", "PreToolUse", "c1", "capture rc", "PreToolUse:Bash"),
        _hook("h2", "h1", "hook_additional_context", "PreToolUse", "c1", "capture rc", "PreToolUse:Bash"),
        _hook("h3", "h2", "hook_additional_context", "PreToolUse", "c2", "capture rc", "PreToolUse:Bash"),
        {"type": "system", "subtype": "stop_hook_summary", "uuid": "s", "parentUuid": "h3",
         "timestamp": "2026-01-01T00:00:02.000Z", "hookAdditionalContext": ["cite evidence"]},
    ])
    assert [(m.role, m.injected, m.text) for m in parsed.messages] == [
        ("system", True, "UserPromptSubmit hook additional context: answer first"),
        ("system", True, "PreToolUse:Bash hook additional context: capture rc"),  # c1, twice written
        ("system", True, "PreToolUse:Bash hook additional context: capture rc"),  # c2
        ("system", True, "Stop hook additional context: cite evidence"),
    ]


def test_ingest_stores_durations_and_appends_an_exported_task_output(tmp_path):
    root = tmp_path / "cache"
    out = "/tmp/claude-1000/-proj/sess/tasks/bg1.output"
    (root / "task-outputs/sess").mkdir(parents=True)
    (root / "task-outputs/sess/bg1.output").write_text("build ok rc=0")
    _write_lines(root / "raw/claude/host/projects/-proj/sess.jsonl", [
        _at("u", None, "2026-01-01T00:00:00.000Z", content="go"),
        _at("a", "u", "2026-01-01T00:00:01.000Z", "assistant", _tool_use("bg", run_in_background=True)),
        _at("r", "a", "2026-01-01T00:00:01.100Z", content=_tool_result("bg", "running")),
        _at("n", "r", "2026-01-01T00:00:11.000Z", content=_notification("bg", out),
            origin={"kind": "task-notification"}),
        _at("a2", "n", "2026-01-01T00:00:12.000Z", "assistant", "the build passed"),
        {"type": "system", "subtype": "turn_duration", "uuid": "t", "parentUuid": "a2",
         "durationMs": 12000, "timestamp": "2026-01-01T00:00:12.100Z"},
    ])
    errors, conn = _ingested(root)
    assert errors == 0
    assert _rows(conn, "SELECT name, duration_ms, background FROM tool_calls") == [("Bash", 10000, 1)]
    note = _rows(conn, "SELECT text FROM messages WHERE native_id = 'n'")[0][0]
    assert note.endswith("<task-output>\nbuild ok rc=0\n</task-output>")
    assert _rows(conn, "SELECT native_id FROM messages WHERE turn_ms = 12000") == [("a2",)]


def test_claude_side_records_become_events_once_each(tmp_path):
    hooks = [{"command": "command hook 1", "durationMs": 66}, {"command": "command hook 2", "durationMs": 4100}]
    request = {"type": "api-request", "id": "q1", "timestamp": "2026-01-01T00:00:00.500Z",
               "querySource": "repl_main_thread", "params": {"model": "claude-opus-5-5"}}
    pr = {"type": "pr-link", "prNumber": 5, "prRepository": "o/r",
          "prUrl": "https://github.com/o/r/pull/5", "timestamp": "2026-01-01T00:00:03.000Z"}
    parsed = _parse_lines(tmp_path, [
        {"type": "permission-mode", "permissionMode": "default"},
        _at("u", None, "2026-01-01T00:00:00.000Z", content="go"),
        request, request,  # a resumed log repeats a record
        {"type": "permission-mode", "permissionMode": "default"},
        {"type": "permission-mode", "permissionMode": "auto"},
        _at("a", "u", "2026-01-01T00:00:02.000Z", "assistant", "done"),
        pr, {**pr, "timestamp": "2026-01-01T00:00:04.000Z"},
        {"type": "system", "subtype": "stop_hook_summary", "uuid": "s", "parentUuid": "a",
         "timestamp": "2026-01-01T00:00:05.000Z", "hookInfos": hooks, "hookAdditionalContext": []},
        {"type": "system", "subtype": "model_fallback", "uuid": "f", "timestamp": "2026-01-01T00:00:06.000Z",
         "originalModel": "claude-fable-5-1", "fallbackModel": "claude-sonnet-5"},
        {"type": "system", "subtype": "api_error", "uuid": "e", "timestamp": "2026-01-01T00:00:07.000Z",
         "error": {"message": "Connection error.", "formatted": "Unable to connect to API (ECONNRESET)",
                   "connection": {"code": "ECONNRESET"}}},
        {"type": "system", "subtype": "model_refusal_no_fallback", "uuid": "x",
         "timestamp": "2026-01-01T00:00:08.000Z", "content": "", "originalModel": "claude-opus-5-5",
         "apiRefusalCategory": "cyber", "apiRefusalExplanation": "a safeguard flagged this message"},
    ])
    assert [(e.ts, e.kind, e.name, e.value, e.duration_ms) for e in parsed.events] == [
        (None, "permission_mode", None, "default", None),  # before any timestamped record
        ("2026-01-01T00:00:00.500Z", "api_request", "repl_main_thread", "claude-opus-5-5", None),
        ("2026-01-01T00:00:00.500Z", "permission_mode", None, "auto", None),
        ("2026-01-01T00:00:03.000Z", "pr_link", "o/r", "https://github.com/o/r/pull/5", None),
        ("2026-01-01T00:00:05.000Z", "stop_hook", "command hook 1", None, 66),
        ("2026-01-01T00:00:05.000Z", "stop_hook", "command hook 2", None, 4100),
        ("2026-01-01T00:00:06.000Z", "model_fallback", "claude-fable-5-1", "claude-sonnet-5", None),
        ("2026-01-01T00:00:07.000Z", "api_error", "ECONNRESET", "Unable to connect to API (ECONNRESET)", None),
        ("2026-01-01T00:00:08.000Z", "model_refusal", "claude-opus-5-5", "cyber", None),
    ]
    assert set(e.kind for e in parsed.events) <= set(tr.EVENT_KINDS)


def test_ingest_appends_a_persisted_outputs_full_text_and_stores_events(tmp_path):
    root = tmp_path / "cache"
    project = root / "raw/claude/host/projects/-proj"
    (project / "sess/tool-results").mkdir(parents=True)
    (project / "sess/tool-results/b1.txt").write_text("line 1\n" + "x" * 3000 + "\nFAILED test_z")
    preview = ("<persisted-output>\nOutput too large (3.0KB). Full output saved to: "
               "/srv/agent/.claude/projects/-proj/sess/tool-results/b1.txt\n\n"
               "Preview (first 2KB):\nline 1\n</persisted-output>")
    _write_lines(project / "sess.jsonl", [
        _at("u", None, "2026-01-01T00:00:00.000Z", content="go"),
        {"type": "api-request", "id": "q1", "timestamp": "2026-01-01T00:00:00.500Z",
         "querySource": "repl_main_thread", "params": {"model": "claude-opus-5-5"}},
        _at("a", "u", "2026-01-01T00:00:01.000Z", "assistant", _tool_use("c1")),
        _at("r", "a", "2026-01-01T00:00:02.000Z", content=_tool_result("c1", preview)),
        # a path outside a tool-results dir is never read
        _at("a2", "r", "2026-01-01T00:00:03.000Z", "assistant", _tool_use("c2")),
        _at("r2", "a2", "2026-01-01T00:00:04.000Z", content=_tool_result(
            "c2", "<persisted-output>\nFull output saved to: /etc/passwd\n</persisted-output>")),
    ])
    errors, conn = _ingested(root)
    assert errors == 0
    text = _rows(conn, "SELECT text FROM messages WHERE native_id = 'r'")[0][0]
    assert text.startswith(preview) and text.endswith("FAILED test_z\n</full-output>")
    assert "<full-output>" not in _rows(conn, "SELECT text FROM messages WHERE native_id = 'r2'")[0][0]
    assert _rows(conn, "SELECT count(*) FROM messages_fts WHERE messages_fts MATCH 'test_z'") == [(1,)]
    assert _rows(conn, "SELECT kind, name, value FROM events") == [
        ("api_request", "repl_main_thread", "claude-opus-5-5")]


def test_dsh_jobs_time_their_calls_and_approvals_and_retries_are_events(tmp_path):
    side = [
        {"type": "job/settled", "seq": 20, "time": 1700000004000, "data": {
            "jobId": "bash-1", "kind": "bash", "startedAt": 1700000003100, "finishedAt": 1700000003600,
            "toolCall": {"callId": "bash-fail"}, "status": "completed"}},
        {"type": "approval/asked", "seq": 21, "time": 1700000010000, "data": {
            "id": "ap1", "toolName": "bash", "callId": "bash-ok", "reason": "outside workspace"}},
        {"type": "approval/decided", "seq": 22, "time": 1700000012500, "data": {"id": "ap1", "outcome": "rejected"}},
        {"type": "approval/asked", "seq": 23, "time": 1700000013000, "data": {"id": "ap2", "toolName": "edit"}},
        {"type": "llm/retry", "seq": 24, "time": 1700000014000, "data": {
            "retry": 1, "failure": {"code": "SERVER", "message": "500: timeout"}}},
    ]
    root = tmp_path / "cache"
    session = root / "raw/dsh/host/sessions/--tmp-proj--/session-7777"
    session.mkdir(parents=True)
    (session / "session.jsonl.zstd").write_bytes(
        _frame([{**DSH_HEADER, "id": "session-7777"}]) + _frame(DSH_BASH_EXIT_CODE_TOOLS + side))
    errors, conn = _ingested(root)
    assert errors == 0
    calls = dict(_rows(conn, "SELECT call_id, duration_ms FROM tool_calls"))
    assert calls["bash-fail"] == 500  # the job's own start and finish, not message to result
    assert calls["bash-ok"] == 4000  # no job: its message to its result, as before
    assert _rows(conn, "SELECT ts, kind, name, value, duration_ms FROM events ORDER BY id") == [
        (tr.to_iso(1700000010000), "approval", "bash", "rejected", 2500),
        (tr.to_iso(1700000013000), "approval", "edit", None, None),
        (tr.to_iso(1700000014000), "api_error", "SERVER", "500: timeout", None),
    ]


def test_a_claude_subagent_records_the_call_that_spawned_it(tmp_path):
    root = tmp_path / "cache"
    proj = root / "raw/claude/host/projects/-tmp-proj"
    _write_lines(proj / "sess-1.jsonl", [_claude_user("m1", "main")])
    _write_lines(proj / "sess-1/subagents/agent-d1.jsonl", [_claude_user("d1", "review it")])
    (proj / "sess-1/subagents/agent-d1.meta.json").write_text(
        json.dumps({"agentType": "general-purpose", "toolUseId": "toolu_01abc"}))
    _write_lines(proj / "sess-1/subagents/agent-d2.jsonl", [_claude_user("d2", "no meta file")])

    errors, conn = _ingested(root)
    assert errors == 0
    assert _rows(conn, "SELECT native_id, parent_call_id FROM sessions WHERE kind = 'subagent'"
                       " ORDER BY native_id") == [("agent-d1", "toolu_01abc"), ("agent-d2", None)]


def test_of_sessions_that_share_an_id_the_first_path_has_the_lowest_row(tmp_path):
    """Readers take `min(id)` of them, so it must not depend on which log came first."""
    root = tmp_path / "cache"
    projects = root / "raw/claude/host/projects"
    order = "SELECT project_key FROM sessions WHERE native_id = 'shared' ORDER BY id"
    for i, project in enumerate(("proj-b", "proj-c", "proj-a")):
        text = f"typed in {project}"
        _write_lines(projects / project / "shared.jsonl", [_claude_rec(f"u{i}", None, content=text)])
        tr.ingest(root, rebuild=False)

    conn = tr.open_db(root)
    assert _rows(conn, order) == [("proj-a",), ("proj-b",), ("proj-c",)]
    found = "SELECT m.text FROM messages_fts f JOIN messages m ON m.id = f.rowid WHERE messages_fts MATCH ?"
    assert _rows(conn, found.replace("?", "'typed'") + " ORDER BY m.id") == [
        ("typed in proj-a",), ("typed in proj-b",), ("typed in proj-c",)
    ]
    ids = _rows(conn, "SELECT id FROM sessions ORDER BY id")
    (projects / "proj-a/shared.jsonl").touch()
    tr.ingest(root, rebuild=False)  # in order now: nothing moves
    assert _rows(tr.open_db(root), "SELECT id FROM sessions ORDER BY id") == ids


def test_a_damaged_index_is_built_anew(cache, capsys, monkeypatch):
    tr.ingest(cache, rebuild=False)
    first = (cache / "transcripts.db").resolve()
    rows = "SELECT harness, ord, role, text FROM messages ORDER BY harness, text, ord"
    conn = tr.open_db(cache)
    before = _rows(conn, rows)
    page, size = conn.execute(
        "SELECT rootpage, page_size FROM sqlite_schema, pragma_page_size WHERE name = 'messages'"
    ).fetchone()
    conn.close()
    with first.open("r+b") as f:
        f.seek((page - 1) * size)
        f.write(bytes(size))
    monkeypatch.setattr(tr, "PARSER_VERSION", tr.PARSER_VERSION + 1)  # so that the run reads the rows

    assert tr.main(["ingest", "--dest", str(cache)]) == 0

    assert "malformed: building a new index" in capsys.readouterr().err
    assert (cache / "transcripts.db").resolve() != first
    assert _rows(tr.open_db(cache), rows) == before


def test_another_failure_of_the_database_ends_the_run_and_keeps_the_index(cache, monkeypatch):
    tr.ingest(cache, rebuild=False)
    first = (cache / "transcripts.db").resolve()

    def full(*_):
        raise sqlite3.OperationalError("database or disk is full")

    monkeypatch.setattr(tr, "_ingest_files", full)
    with pytest.raises(sqlite3.OperationalError):
        tr.main(["ingest", "--dest", str(cache)])
    assert (cache / "transcripts.db").resolve() == first


def test_an_index_of_an_older_schema_is_built_anew(cache):
    tr.ingest(cache, rebuild=False)
    first = os.readlink(cache / "transcripts.db")
    conn = tr.open_db(cache)
    conn.execute("ALTER TABLE messages DROP COLUMN turn_ms")
    conn.execute(f"PRAGMA user_version = {tr.SCHEMA_VERSION - 1}")
    conn.close()

    with pytest.raises(RuntimeError, match="run `ingest`"):
        tr.open_db(cache)
    tr.ingest(cache, rebuild=False)

    assert os.readlink(cache / "transcripts.db") != first
    assert "turn_ms" in {r[1] for r in tr.open_db(cache).execute("PRAGMA table_info(messages)")}
