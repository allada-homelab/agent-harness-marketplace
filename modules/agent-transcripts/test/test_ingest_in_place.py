"""The row comparison: an index brought up to date in place holds what a new one would hold, search included."""
import copy
import itertools
import json
import os
import random
import sqlite3
import sys
from collections import Counter
from pathlib import Path

import pytest
import zstandard

sys.path.insert(
    0,
    str(Path(__file__).resolve().parent.parent / "skills/transcript-ingest"),
)
import transcripts as tr

ANIMALS = ("aardvark", "badger", "cougar", "dingo", "emu")
STANDING = "Always check for a dev container before running a project command. " * 4


def _say(uuid, content, rtype="user", **extra) -> dict:
    return {"type": rtype, "uuid": uuid, "timestamp": "2026-01-01T00:00:01.000Z",
            "message": {"role": rtype, "content": content}, **extra}


def _call(uuid, call_id, **inp) -> dict:
    return _say(uuid, [{"type": "tool_use", "id": call_id, "name": "Bash", "input": inp}], "assistant")


def _result(uuid, call_id, text, is_error=False) -> dict:
    return _say(uuid, [{"type": "tool_result", "tool_use_id": call_id, "content": text, "is_error": is_error}])


def _log(root: Path, name: str, records, folder: str = "p") -> Path:
    """Write a Claude log whose time says that it changed."""
    path = root / "raw/claude/host/projects" / folder / f"{name}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    changed = path.stat().st_mtime + 1 if path.exists() else 1_700_000_000
    path.write_text("".join(json.dumps(r) + "\n" for r in records))
    os.utime(path, (changed, changed))
    return path


def _rows(root: Path, sql: str, *params) -> list[tuple]:
    conn = sqlite3.connect(root / "transcripts.db")
    rows = conn.execute(sql, params).fetchall()
    conn.close()
    return rows


def _hits(root: Path, word: str) -> int:
    conn = sqlite3.connect(root / "transcripts.db")
    # with rank 1 it also compares the index with the text of the messages, and raises
    conn.execute("INSERT INTO messages_fts(messages_fts, rank) VALUES ('integrity-check', 1)")
    n = conn.execute("SELECT count(*) FROM messages_fts WHERE messages_fts MATCH ?", (word,)).fetchone()[0]
    conn.close()
    return n


def _emus(root: Path) -> None:
    """Another session, the first in the index. FTS5 finds a wrong 'delete' by itself, and the run
    then builds the index anew, only when no other row is left in it."""
    _log(root, "a", [_say(f"e{i}", "emu") for i in range(3)])


def test_a_kept_message_keeps_its_row_and_search_follows_every_change(tmp_path):
    _log(tmp_path, "s", [_say("u1", "aardvark"), _say("u2", "badger"), _say("u3", "cougar")])
    tr.ingest(tmp_path, rebuild=False)
    before = dict(_rows(tmp_path, "SELECT native_id, id FROM messages"))

    _log(tmp_path, "s", [_say("u0", "dingo"), _say("u1", "aardvark"), _say("u3", "emu")])
    tr.ingest(tmp_path, rebuild=False)

    assert _rows(tmp_path, "SELECT native_id, id FROM messages ORDER BY ord") == [
        ("u0", max(before.values()) + 1), ("u1", before["u1"]), ("u3", before["u3"])]
    assert [_hits(tmp_path, w) for w in ANIMALS] == [1, 0, 0, 1, 1]


@pytest.mark.parametrize("results,linked", [
    ([], (None, None)),  # the result's row goes, the call stays
    ([_result("r2", "c1", "late", True)], ("r2", 1)),
    ([_result("r1", "c1", "first"), _result("r2", "c1", "again")], ("r2", 0)),
    ([_result("r1", "other", "moved")], (None, None)),
])
def test_a_call_keeps_its_row_whatever_happens_to_its_result(tmp_path, results, linked):
    _log(tmp_path, "s", [_call("a1", "c1"), _result("r1", "c1", "first")])
    tr.ingest(tmp_path, rebuild=False)
    call = _rows(tmp_path, "SELECT id FROM tool_calls")

    _log(tmp_path, "s", [_call("a1", "c1"), *results])
    tr.ingest(tmp_path, rebuild=False)

    assert _rows(tmp_path, "SELECT id FROM tool_calls") == call
    assert _rows(tmp_path, "SELECT m.native_id, t.is_error FROM tool_calls t"
                           " LEFT JOIN messages m ON m.id = t.result_message_id") == [linked]


@pytest.mark.parametrize("more,sql", [
    ({"type": "custom-title", "customTitle": "Widgets"}, "SELECT title = 'Widgets' FROM sessions"),
    ({"type": "permission-mode", "permissionMode": "plan"}, "SELECT value = 'plan' FROM events"),
    ({"type": "call-started", "toolUseId": "c1", "timestamp": "2026-01-01T00:00:00.000Z"},
     "SELECT duration_ms = 1000 FROM tool_calls"),
])
def test_a_change_outside_the_messages_is_stored(tmp_path, more, sql):
    records = [_call("a1", "c1"), _result("r1", "c1", "done")]
    _log(tmp_path, "s", records)
    tr.ingest(tmp_path, rebuild=False)
    _log(tmp_path, "s", [*records, more])
    tr.ingest(tmp_path, rebuild=False)
    assert _rows(tmp_path, sql) == [(1,)]


def _refuse_writes(root: Path) -> None:
    conn = sqlite3.connect(root / "transcripts.db")
    for table, op in itertools.product(("sessions", "messages", "tool_calls", "events"), ("INSERT", "UPDATE", "DELETE")):
        conn.execute(f"CREATE TRIGGER no_{op}_{table} BEFORE {op} ON {table} BEGIN SELECT RAISE(ABORT, '{op} {table}'); END")
    conn.close()


def test_a_parser_update_that_reads_the_same_content_writes_no_row(tmp_path, monkeypatch):
    # ids that repeat or are missing pair in order, and `annotate` owns the injected flag
    _log(tmp_path, "s", [_say("u1", "one"), _say("u1", "two"), _say(None, "three"), _say(None, "four"),
                         _call("a1", "c1", a=1), _result("r1", "c1", "done"), {"type": "mode"}])
    for name in "abc":
        _log(tmp_path, name, [_say("u1", STANDING)])
    tr.ingest(tmp_path, rebuild=False)
    _refuse_writes(tmp_path)
    monkeypatch.setattr(tr, "PARSER_VERSION", tr.PARSER_VERSION + 1)
    assert tr.ingest(tmp_path, rebuild=False).parsed == 4


def test_a_change_beside_the_text_leaves_the_full_text_index_alone(tmp_path):
    answer = _say("a1", "badger", "assistant")
    _log(tmp_path, "s", [answer])
    tr.ingest(tmp_path, rebuild=False)
    index = "SELECT id, block FROM messages_fts_data ORDER BY id"
    before = _rows(tmp_path, index)
    answer["message"]["usage"] = {"input_tokens": 7}
    _log(tmp_path, "s", [answer])
    tr.ingest(tmp_path, rebuild=False)
    assert _rows(tmp_path, "SELECT input_tokens FROM messages") == [(7,)]
    assert _rows(tmp_path, index) == before


def test_new_messages_are_found_after_the_newest_ones_were_deleted(tmp_path):
    _log(tmp_path, "a", [_say("u1", "aardvark")])
    top = _log(tmp_path, "z", [_say("u2", "badger"), _say("u3", "cougar")])
    tr.ingest(tmp_path, rebuild=False)
    top.unlink()
    tr.ingest(tmp_path, rebuild=False)  # SQLite would give the ids of the deleted rows again
    _log(tmp_path, "b", [_say("u4", "dingo")])
    tr.ingest(tmp_path, rebuild=False)
    assert [_hits(tmp_path, w) for w in ANIMALS] == [1, 0, 0, 1, 0]


def test_rows_a_killed_older_version_left_unindexed_are_searchable_after_the_next_run(tmp_path):
    _emus(tmp_path)
    _log(tmp_path, "s", [_say("u1", "aardvark"), _say("u2", "badger"), _say("u3", "cougar"), _say("u4", "cougar")])
    tr.ingest(tmp_path, rebuild=False)
    conn = sqlite3.connect(tmp_path / "transcripts.db")
    with conn:
        conn.execute(tr.FTS_FORGET + " FROM messages WHERE id > 4")
        conn.execute("UPDATE meta SET value = '4' WHERE key = 'fts_max_id'")
    conn.close()
    _log(tmp_path, "s", [_say("u1", "aardvark"), _say("u2", "badger"), _say("u3", "dingo")])
    tr.ingest(tmp_path, rebuild=False)
    assert [_hits(tmp_path, w) for w in ANIMALS] == [1, 1, 0, 1, 3]


@pytest.mark.parametrize("statement", ["FTS_FORGET", "FTS_ADD"])
def test_a_failed_full_text_change_rebuilds_the_index(tmp_path, monkeypatch, statement):
    _log(tmp_path, "s", [_say("u1", "aardvark"), _say("u2", "badger")])
    tr.ingest(tmp_path, rebuild=False)
    _log(tmp_path, "s", [_say("u1", "cougar"), _say("u2", "badger")])
    monkeypatch.setattr(tr, statement, "INSERT INTO no_such_table SELECT id")
    tr.ingest(tmp_path, rebuild=False)
    assert [_hits(tmp_path, w) for w in ANIMALS] == [0, 1, 1, 0, 0]


def test_a_log_that_no_longer_parses_leaves_the_injected_count(tmp_path):
    for name in "abc":
        _log(tmp_path, name, [_say("u1", STANDING)])
    tr.ingest(tmp_path, rebuild=False)
    flags = "SELECT injected FROM messages"
    assert _rows(tmp_path, flags) == [(1,), (1,), (1,)]

    _log(tmp_path, "c", [_say("u1", STANDING), {"type": "assistant", "message": "not an object"}])
    assert tr.ingest(tmp_path, rebuild=False).errors == 1

    assert _rows(tmp_path, flags) == [(0,), (0,)]


def test_a_session_comes_back_when_its_only_copy_left_can_be_read_again(tmp_path):
    stored, other = (_log(tmp_path, "s", [_say("u1", "aardvark")], folder) for folder in ("p", "q"))
    tr.ingest(tmp_path, rebuild=False)
    stored.unlink()
    other.chmod(0)
    assert tr.ingest(tmp_path, rebuild=False).errors == 1
    other.chmod(0o600)  # neither its size nor its time changes
    tr.ingest(tmp_path, rebuild=False)
    assert _hits(tmp_path, "aardvark") == 1


def test_a_log_that_cannot_be_read_does_not_hold_the_index_at_the_old_parser_version(tmp_path, monkeypatch):
    log = _log(tmp_path, "s", [_say("u1", "aardvark")])
    tr.ingest(tmp_path, rebuild=False)
    monkeypatch.setattr(tr, "PARSER_VERSION", tr.PARSER_VERSION + 1)
    log.chmod(0)
    assert tr.ingest(tmp_path, rebuild=False).errors == 1
    # sweep.py refuses an index in which one file has an older version
    assert _rows(tmp_path, "SELECT parser_version FROM files") == [(tr.PARSER_VERSION,)]
    log.chmod(0o600)
    assert tr.ingest(tmp_path, rebuild=False).parsed == 1


def test_a_log_that_cannot_be_read_does_not_hold_back_another_of_its_name(tmp_path):
    texts = "SELECT text FROM messages ORDER BY text"
    log, unreadable = (_log(tmp_path, "s", [_say("u1", "aardvark")], folder) for folder in ("p", "q"))
    unreadable.chmod(0)
    for rebuild in (False, True):  # the first index is a new file as well
        assert tr.ingest(tmp_path, rebuild=rebuild) == (1, 1)
        assert _rows(tmp_path, texts) == [("aardvark",)]
    _log(tmp_path, "s", [_say("u1", "aardvark"), _say("u2", "badger")])
    assert tr.ingest(tmp_path, rebuild=False) == (1, 1)
    assert _rows(tmp_path, texts) == [("aardvark",), ("badger",)]

    unreadable.chmod(0o600)
    log.chmod(0)  # it holds the stored session, of which the other copy has only a part
    assert tr.ingest(tmp_path, rebuild=False).errors == 1
    assert _rows(tmp_path, texts) == [("aardvark",), ("badger",)]


def test_the_kept_copy_takes_the_parent_link_of_a_dropped_one(tmp_path):
    for folder in ("p/main/subagents", "q/main/subagents"):
        log = _log(tmp_path, "agent-1", [_say("u1", "aardvark")], folder)
    log.with_name("agent-1.meta.json").write_text('{"toolUseId": "c1"}')  # only beside the second copy
    tr.ingest(tmp_path, rebuild=False)
    assert _rows(tmp_path, "SELECT f.relpath LIKE '%/p/%', parent_call_id FROM sessions s"
                           " JOIN files f ON f.id = s.file_id") == [(1, "c1")]


def _dsh_log(root: Path, data: str) -> None:
    path = root / "raw/dsh/host/sessions/p/bad/session.v4.jsonl.zstd"
    path.parent.mkdir(parents=True)
    path.write_bytes(zstandard.ZstdCompressor().compress(
        b'{"type":"session","id":"bad"}\n{"type":"user/message","seq":1,"data":%s}\n' % data.encode()))


@pytest.mark.parametrize("data,stored", [
    ('{"id":"u1","content":"cut \\ud83d"}', [("cut ?",)]),  # half an emoji: what a harness that cuts text writes
    ('{"id":{"a":1},"content":"an id SQLite cannot hold"}', []),
])
def test_a_value_the_index_cannot_hold_never_ends_the_run(tmp_path, data, stored):
    _log(tmp_path, "fine", [_say("u1", "aardvark")])
    tr.ingest(tmp_path, rebuild=False)
    _dsh_log(tmp_path, data)
    _log(tmp_path, "new", [_say("u1", "badger")])

    assert tr.ingest(tmp_path, rebuild=False).errors == (not stored)

    assert _rows(tmp_path, "SELECT text FROM messages WHERE harness = 'dsh'") == stored
    assert _hits(tmp_path, "badger") == 1


def test_a_call_id_that_is_not_a_number_never_ends_the_run(tmp_path):
    _log(tmp_path, "bad", [_call("a1", float("nan"))])  # SQLite takes NaN for NULL, which the column refuses
    _log(tmp_path, "fine", [_say("u1", "badger")])
    assert tr.ingest(tmp_path, rebuild=False) == (1, 1)
    assert _hits(tmp_path, "badger") == 1


def test_a_refused_value_undoes_what_was_written_for_its_file(tmp_path):
    _emus(tmp_path)
    _log(tmp_path, "s", [_say("a1", "badger", "assistant"), _say("u1", "aardvark")])
    tr.ingest(tmp_path, rebuild=False)
    answer = _say("a1", "cougar", "assistant")
    answer["message"]["usage"] = {"input_tokens": 2**70}  # SQLite holds 64 bits; the old text has left the index by then
    _log(tmp_path, "s", [answer, _say("u1", "aardvark")])
    assert tr.ingest(tmp_path, rebuild=False).errors == 1
    assert _rows(tmp_path, "SELECT status, (SELECT count(*) FROM messages) FROM files ORDER BY relpath") == [
        ("ok", 3), ("error", 3)]
    assert [_hits(tmp_path, w) for w in ANIMALS] == [0, 0, 0, 0, 3]


# ------------------------------------------------------- any change at all


def _message(r) -> tr.Message:
    role = r.choice(("user", "assistant", "tool_result"))
    return tr.Message(
        ord=0, native_id=r.choice((None, "a", "b", f"u{r.random()}")), parent_native_id=None,
        on_main_path=r.random() < 0.5, role=role, ts=None,
        text=r.choice(("", *ANIMALS, "aardvark badger", "nul\0emu", STANDING)),
        model=r.choice((None, "", "m")), stop_reason=None, input_tokens=r.choice((None, 0, 7)), output_tokens=None,
        turn_ms=r.choice((None, 0, 7)),
        tool_calls=[tr.ToolCall(r.choice("xyz"), "Bash", r.choice(ANIMALS), background=r.random() < 0.5)
                    for _ in range(r.randrange(3))] if role == "assistant" else [],
        results=[(r.choice("xyz"), r.random() < 0.5) for _ in range(r.randrange(3))] if role == "tool_result" else [])


def _changed(r, name: str, old: tr.ParsedFile | None) -> tr.ParsedFile:
    """A session, or what is left of `old` after some rows went, moved, changed or came."""
    messages = [m for m in copy.deepcopy(old.messages) if r.random() < 0.8] if old else []
    if r.random() < 0.3:
        r.shuffle(messages)
    for m in messages:
        if r.random() < 0.3:
            fresh = _message(r)
            for f in r.sample(("text", "role", "native_id", "model", "turn_ms", "results"), 2):
                setattr(m, f, getattr(fresh, f))
        r.shuffle(m.tool_calls)
        del m.tool_calls[r.randint(1, 9):]
    for _ in range(r.randrange(4)):
        messages.insert(r.randint(0, len(messages)), _message(r))
    for i, m in enumerate(messages):
        m.ord = i
    events = [tr.Event(None, "api_error", r.choice(ANIMALS), duration_ms=r.choice((None, 7))) for _ in range(r.randrange(3))]
    session = tr.Session(name, title=r.choice((None, *ANIMALS)), kind=r.choice(("main", "subagent")),
                         parent_call_id=r.choice((None, "x")))
    return tr._finalize(session, messages, Counter(), events)


def _everything(root: Path) -> dict[str, list[tuple]]:
    """Every column of every row, with the log and ord in the place of the ids."""
    session = "(SELECT f.relpath FROM sessions s JOIN files f ON f.id = s.file_id WHERE s.id = {})"
    message = "(SELECT " + session.format("m.session_id") + " || m.ord FROM messages m WHERE m.id = {})"
    where = {"files": ["relpath"], "sessions": [session.format("x.id")], "messages": [message.format("x.id")],
             "tool_calls": [message.format("x.message_id"), message.format("x.result_message_id")],
             "events": [session.format("x.session_id")], "session_signals": [session.format("x.session_id")]}
    out = {}
    for table, places in where.items():
        columns = [c for _, c, *_ in _rows(root, f"PRAGMA table_info({table})")
                   if c not in ("id", "file_id", "session_id", "message_id", "result_message_id", "parsed_at")]
        # the calls of a message and the events of a session in their order, all others by place
        out[table] = sorted(_rows(root, f"SELECT {', '.join(places + columns)} FROM {table} x ORDER BY rowid"),
                            key=lambda row: row[0])
    out["words"] = [_hits(root, w) for w in ANIMALS]
    return out


@pytest.mark.parametrize("seed", range(20))
def test_an_index_updated_in_place_equals_a_new_one(tmp_path, monkeypatch, seed):
    r, world, writes = random.Random(seed), {}, itertools.count()  # relpath -> (size, what the parser returns or raises)

    def parse(path, relpath):
        _, content = world[relpath]
        if isinstance(content, Exception):
            raise content
        return copy.deepcopy(content)

    monkeypatch.setattr(tr, "PARSERS", dict.fromkeys(tr.HARNESSES, parse))
    monkeypatch.setattr(tr, "iter_raw_files", lambda root: [
        tr.RawFile("claude", relpath, size, 0) for relpath, (size, _) in sorted(world.items())])
    old, new = tmp_path / "old", tmp_path / "new"
    old.mkdir(), new.mkdir()
    for _ in range(4):
        for name, folder in r.sample([(n, f) for n in "stu" for f in "pq"], 3):
            relpath = f"raw/claude/host/projects/{folder}/{name}.jsonl"
            _, content = world.pop(relpath, (0, None))
            if r.random() < 0.8:  # else the file is gone
                copies = [c for k, (_, c) in world.items() if k.endswith(f"/{name}.jsonl")]
                content = (ValueError("unreadable") if r.random() < 0.1 else copies[0] if copies and r.random() < 0.3
                           else _changed(r, name, content if isinstance(content, tr.ParsedFile) else None))
                world[relpath] = (next(writes), content)
        tr.ingest(old, rebuild=False)
        tr.ingest(new, rebuild=True)
        assert _everything(old) == _everything(new)
