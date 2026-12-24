#!/usr/bin/env python3
# /// script
# requires-python = ">=3.12"
# ///
"""The findings store: what the sweep and the review skills learned about a session.

`findings.db` sits beside `transcripts.db` in the cache root but is a separate database on
purpose: the index is rebuildable and its `sessions.id` values change on every rebuild, so a
finding is keyed by `(harness, native_id)` — the identity the raw transcript carries — and
survives an ingest --rebuild.

Imported, not run: the sweep and review scripts put this directory on `sys.path` and
`import findings`.
"""

from __future__ import annotations

import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

FINDINGS_NAME = "findings.db"
# Bumped whenever a CREATE TABLE here changes: the statements are IF NOT EXISTS, so an
# existing file would otherwise keep the old shape forever. Stored in PRAGMA user_version.
SCHEMA_VERSION = 7

FINDINGS_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id          INTEGER PRIMARY KEY,
    skill       TEXT NOT NULL,
    model       TEXT,
    agent       TEXT,
    started_at  TEXT NOT NULL,
    args        TEXT
);

CREATE TABLE IF NOT EXISTS sweep_flags (
    id          INTEGER PRIMARY KEY,
    run_id      INTEGER NOT NULL REFERENCES runs(id),
    harness     TEXT NOT NULL,
    native_id   TEXT NOT NULL,
    kind        TEXT NOT NULL,
    severity    TEXT NOT NULL,
    count       INTEGER NOT NULL,
    detail      TEXT NOT NULL,
    evidence    TEXT NOT NULL,
    UNIQUE(harness, native_id, kind)
);

CREATE TABLE IF NOT EXISTS review_flags (
    id           INTEGER PRIMARY KEY,
    run_id       INTEGER NOT NULL REFERENCES runs(id),
    harness      TEXT NOT NULL,
    native_id    TEXT NOT NULL,
    category     TEXT NOT NULL,
    present      INTEGER NOT NULL CHECK(present IN (0,1)),
    confidence   TEXT NOT NULL CHECK(confidence IN ('low','medium','high')),
    evidence_ord INTEGER,
    quote        TEXT,
    note         TEXT,
    created_at   TEXT NOT NULL,
    UNIQUE(run_id, harness, native_id, category)
);

-- What was read, as message ids (they outlive a re-parse that renumbers ords): `read_to` is
-- the last message the analysis covers, NULL on rows older than version 7; `read_after` is the
-- message it starts after, NULL when it starts at the session's first.
CREATE TABLE IF NOT EXISTS session_analyses (
    id          INTEGER PRIMARY KEY,
    run_id      INTEGER NOT NULL REFERENCES runs(id),
    harness     TEXT NOT NULL,
    native_id   TEXT NOT NULL,
    goal        TEXT NOT NULL,
    outcome     TEXT NOT NULL,
    summary     TEXT NOT NULL,
    body        TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    read_after  TEXT,
    read_to     TEXT,
    UNIQUE(run_id, harness, native_id)
);

-- What a run's reader was shown; `ord` is the message expanded, or the last one on a page.
CREATE TABLE IF NOT EXISTS analysis_access (
    id          INTEGER PRIMARY KEY,
    run_id      INTEGER NOT NULL REFERENCES runs(id),
    harness     TEXT NOT NULL,
    native_id   TEXT NOT NULL,
    kind        TEXT NOT NULL CHECK(kind IN ('page','expand')),
    page        INTEGER,
    page_count  INTEGER,
    page_chars  INTEGER,
    ord         INTEGER,
    "offset"    INTEGER,
    at          TEXT NOT NULL
);

-- One row per question per unit (a turn `ord:N` or a session `ord:A-B`); `value` is P(yes)
-- for a noul and the confidence for a choice, whose full split is in `probabilities`.
CREATE TABLE IF NOT EXISTS decision_answers (
    id            INTEGER PRIMARY KEY,
    run_id        INTEGER NOT NULL REFERENCES runs(id),
    harness       TEXT NOT NULL,
    native_id     TEXT NOT NULL,
    battery       TEXT NOT NULL,
    battery_hash  TEXT NOT NULL,
    unit          TEXT NOT NULL,
    qid           TEXT NOT NULL,
    value         REAL,
    label         TEXT,
    probabilities TEXT,
    revision      TEXT NOT NULL,
    created_at    TEXT NOT NULL,
    UNIQUE(harness, native_id, battery, unit, qid)
);

-- One row per mined session (transcript-learn); `body` is its JSON list of lessons, empty
-- when the session taught nothing durable — the row still marks it mined.
CREATE TABLE IF NOT EXISTS session_lessons (
    id          INTEGER PRIMARY KEY,
    run_id      INTEGER NOT NULL REFERENCES runs(id),
    harness     TEXT NOT NULL,
    native_id   TEXT NOT NULL,
    body        TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    UNIQUE(run_id, harness, native_id)
);

-- What applying a lesson cluster `(repo, label)` came to. Append-only: the newest row wins.
CREATE TABLE IF NOT EXISTS lesson_outcomes (
    id          INTEGER PRIMARY KEY,
    repo        TEXT NOT NULL,
    label       TEXT NOT NULL,
    status      TEXT NOT NULL CHECK(status IN ('applied','duplicate','stale','rejected')),
    pr_url      TEXT,
    note        TEXT,
    created_at  TEXT NOT NULL
);

-- transcript-mine's work queue: one row per session a named run will analyze, newest
-- activity first (`position`). A row is done once session_analyses has it for `run_id`.
CREATE TABLE IF NOT EXISTS mine_queue (
    id             INTEGER PRIMARY KEY,
    run            TEXT NOT NULL,
    run_id         INTEGER NOT NULL REFERENCES runs(id),
    position       INTEGER NOT NULL,
    harness        TEXT NOT NULL,
    native_id      TEXT NOT NULL,
    last_activity  TEXT,
    project        TEXT,
    human_turns    INTEGER NOT NULL,
    subagent_count INTEGER NOT NULL,
    chars          INTEGER NOT NULL,
    claimed_at     TEXT,
    UNIQUE(run, harness, native_id)
);

CREATE INDEX IF NOT EXISTS sweep_flags_session ON sweep_flags(harness, native_id);
CREATE INDEX IF NOT EXISTS decision_answers_question ON decision_answers(battery, battery_hash, qid);
CREATE INDEX IF NOT EXISTS analysis_access_session
    ON analysis_access(run_id, harness, native_id);
CREATE INDEX IF NOT EXISTS review_flags_session ON review_flags(harness, native_id);
CREATE INDEX IF NOT EXISTS review_flags_category ON review_flags(category, present);
CREATE INDEX IF NOT EXISTS review_flags_run ON review_flags(run_id);
"""


def open_findings(dest: Path, *, readonly: bool = False) -> sqlite3.Connection:
    """Open `<dest>/findings.db`, creating and migrating it unless `readonly`.

    Read-only callers get a `file:…?mode=ro` connection and a SystemExit naming the sweep
    when the store does not exist yet — the same shape the index connections use.
    """
    db = Path(dest) / FINDINGS_NAME
    if readonly:
        if not db.exists():
            raise SystemExit(f"no findings store at {db}; run the transcript-sweep skill first")
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        if conn.execute("PRAGMA user_version").fetchone()[0] < SCHEMA_VERSION:
            open_findings(dest).close()  # readers name columns an older file lacks
        return conn
    db.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db)
    conn.execute("PRAGMA journal_mode=WAL")
    migrate(conn, db)
    conn.executescript(FINDINGS_SCHEMA)
    conn.commit()
    return conn


def migrate(conn: sqlite3.Connection, db: Path) -> None:
    """Bring an older file up to SCHEMA_VERSION, or refuse to touch it.

    0 → 1 drops `review_flags` so the schema below can recreate it with its UNIQUE key.
    That is destructive, so it only runs while the table is empty; a store that already
    holds review findings is the user's data and this exits rather than guess.
    1 → 2 through 4 → 5 only add tables, which the IF NOT EXISTS schema creates; nothing to do here.
    5 → 6 adds `runs.agent`; older runs keep it NULL (not recorded).
    6 → 7 adds `session_analyses.read_after` and `read_to`, NULL on older rows.
    """
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version >= SCHEMA_VERSION:
        return
    existing = conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'review_flags'"
    ).fetchone()
    if version == 0 and existing:
        rows = conn.execute("SELECT count(*) FROM review_flags").fetchone()[0]
        if rows:
            print(
                f"{db} was written by schema version {version}, this code needs "
                f"{SCHEMA_VERSION}, and the upgrade recreates review_flags — but it holds "
                f"{rows} rows. Move the file aside (rename it) and re-run the sweep and the "
                "review to rebuild it; nothing was changed.",
                file=sys.stderr,
            )
            conn.close()
            raise SystemExit(2)
        conn.execute("DROP TABLE review_flags")
    for table, column in (("runs", "agent"), ("session_analyses", "read_after"),
                          ("session_analyses", "read_to")):
        have = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
        if have and column not in have:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} TEXT")
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")


def start_run(
    conn: sqlite3.Connection, skill: str, model: str | None, agent: str | None, args,
    *, commit: bool = True,
) -> int:
    """Record one invocation and return its id; `args` is JSON-encoded unless already a string.

    `agent` is the harness the analyzing agent ran in (claude, codex, hermes, agy, pi, dsh);
    None for a scripted run with no agent behind it. `commit=False` leaves the row in the
    caller's transaction, so a run whose setup fails leaves no orphan row.
    """
    if args is not None and not isinstance(args, str):
        args = json.dumps(args, ensure_ascii=False)
    cur = conn.execute(
        "INSERT INTO runs (skill, model, agent, started_at, args) VALUES (?, ?, ?, ?, ?)",
        (skill, model, agent, datetime.now(timezone.utc).isoformat(timespec="seconds"), args),
    )
    if commit:
        conn.commit()
    return int(cur.lastrowid)


def replace_sweep_flags(conn, run_id: int, harness: str, native_id: str, records) -> int:
    """Make `records` the session's whole set of sweep flags; returns how many were inserted.

    Delete and insert share one implicit transaction, so a session is never half-flagged. The
    caller commits — a sweep writes thousands of sessions and a commit each would dominate it.
    """
    conn.execute(
        "DELETE FROM sweep_flags WHERE harness = ? AND native_id = ?", (harness, native_id)
    )
    rows = [
        (
            run_id,
            harness,
            native_id,
            rec["kind"],
            rec["severity"],
            rec["count"],
            json.dumps(rec.get("detail") or {}, ensure_ascii=False),
            json.dumps(rec.get("evidence") or [], ensure_ascii=False),
        )
        for rec in records
    ]
    conn.executemany(
        "INSERT INTO sweep_flags (run_id, harness, native_id, kind, severity, count,"
        " detail, evidence) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        rows,
    )
    return len(rows)
