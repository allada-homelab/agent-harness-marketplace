---
name: databases-best-practices
description: Use when working with SQLite or PostgreSQL (Postgres) from Python — sqlite3, aiosqlite, WAL/PRAGMAs, busy_timeout, STRICT tables, psycopg v3, asyncpg, SQLAlchemy 2.0 (DeclarativeBase, Mapped, naming_convention, async_sessionmaker), PgBouncer, Alembic migrations, CREATE INDEX CONCURRENTLY, statement_timeout, lock_timeout, idle_in_transaction_session_timeout, SKIP LOCKED, UPSERT/RETURNING, JSONB, TIMESTAMPTZ, UUIDv7, EXPLAIN ANALYZE, or pg_stat_statements. Covers SQLITE- and PG- rules; FastAPI route/lifespan wiring lives in fastapi-best-practices.
user-invocable: false
---

# Databases best practices

A curated rule set for using SQLite and PostgreSQL correctly from Python:
connection settings, transactions, concurrency, schema, SQLAlchemy 2.0, and
migrations.

## Start here — read `./references/`, not just the rule index

**The rule index below is a map, not the full guidance.** Before writing or
reviewing database code, open the matching file(s) under `./references/` and
read the full **What / Why / How / When NOT to apply** entry for every rule you
apply — never guess PRAGMA ordering, driver `connect_args` (`options` vs
`server_settings`), PgBouncer prepared-statement flags, or Alembic
`autocommit_block()` caveats from a one-line summary. Cite the rule ID when
explaining a change.

Wiring an async SQLAlchemy engine and sessions into FastAPI (`AsyncSession` in
routes, engine in `lifespan`) lives in
[`fastapi-best-practices`](../fastapi-best-practices/SKILL.md)
([async database rules](../fastapi-best-practices/references/async-db.md)).
Language-level Python concerns live in
[`python-best-practices`](../python-best-practices/SKILL.md).

## When to apply this skill

Activate when any of these are true:

- A file imports `sqlite3` or `aiosqlite`, opens a `.db`/`.sqlite` file, or runs `PRAGMA` statements; or the user asks about WAL, `SQLITE_BUSY`, busy timeouts, `STRICT` tables, backups, or SQLite migrations.
- A file configures PostgreSQL (`psycopg`, `asyncpg`, `create_async_engine`, `pool_size`, `PgBouncer`, `DeclarativeBase`, `Mapped`), an Alembic `env.py` or migration script, or runs `SELECT ... FOR UPDATE`, `SKIP LOCKED`, `CONCURRENTLY`, or advisory locks.
- The user asks whether SQLite fits a workload, how to size a pool, how to run zero-downtime migrations, or how to avoid deadlocks and `MissingGreenlet` errors.
- The user references a `SQLITE-` or `PG-` rule ID.

## Coverage

- **SQLite connections & concurrency** (`sqlite-connections.md`) — WAL mode + verification, `synchronous=NORMAL`, `timeout`, `foreign_keys`, `BEGIN IMMEDIATE`, single writer + `mode=ro` reader pool, `autocommit=True` (3.12+), `cache_size`/`temp_store`, `trusted_schema=OFF`, asyncio offloading + Alembic batch mode.
- **SQLite schema & queries** (`sqlite-schema-queries.md`) — `user_version` migrations, bound parameters, `STRICT` tables + integer cents, UTC ISO-8601 `TEXT` timestamps, `RETURNING`, `ON CONFLICT` UPSERT.
- **SQLite operations** (`sqlite-ops.md`) — `PRAGMA optimize=0x10002`, batched `executemany`, workload boundaries + `mmap_size`, `quick_check`/`foreign_key_check`, live `Connection.backup()`/`VACUUM INTO`, WAL size cap + shutdown checkpoint.
- **PostgreSQL connections & concurrency** (`postgres-connections.md`) — pool sizing + pre-ping/recycle, `SELECT ... FOR UPDATE` ordering, statement/lock/idle-in-tx/transaction timeouts, `psycopg` v3 vs `asyncpg` + PgBouncer prepared statements, no network I/O inside transactions, `SKIP LOCKED` queues.
- **PostgreSQL migrations & Alembic** (`postgres-migrations.md`) — advisory-lock serialization, `compare_metadata` drift tests, upgrade/downgrade round-trip tests, `CREATE INDEX CONCURRENTLY`, online enum additions, deterministic `naming_convention`, two-step `NOT VALID` constraints, expand-and-contract zero-downtime DDL.
- **PostgreSQL schema & SQLAlchemy 2.0** (`postgres-schema-sqlalchemy.md`) — `async_sessionmaker(expire_on_commit=False)` + explicit eager loading, explicit FK indexing, idiomatic PG types (`TIMESTAMPTZ`, `NUMERIC`, `TEXT`, `IDENTITY`, `JSONB`, `uuidv7()`), parameterization + `psycopg.sql.Identifier` + `ON CONFLICT ... RETURNING`, SQLAlchemy 2.0 `DeclarativeBase`/`Mapped`/`select()`, `EXPLAIN (ANALYZE, BUFFERS)` + `pg_stat_statements`.

## Applicability

Rules with no `when:` tag apply to every database project. Run each check once,
then read the untagged rules plus the rules whose tag matched.

| Tag | Applies when | Detect |
|---|---|---|
| `sqlite` | The repo uses SQLite | `git grep -lE '\b(sqlite3\|aiosqlite)\b\|sqlite://\|PRAGMA[[:space:]]' -- '*.py' '*.sql' 'alembic.ini'` |
| `postgres` | The repo uses PostgreSQL | `git grep -lE '\b(psycopg\|psycopg2\|asyncpg)\b\|postgresql(\+[a-z0-9_]+)?://\|postgres:[0-9]' -- '*.py' '*.sql' '*compose*.y*ml' 'alembic.ini'` |
| `sqlalchemy` | The repo uses SQLAlchemy | `git grep -lE '\b(sqlalchemy\|DeclarativeBase\|create_async_engine\|create_engine\|async_sessionmaker)\b' -- '*.py'` |
| `alembic` | The repo uses Alembic migrations | `git ls-files \| grep -E '(^\|/)alembic\.ini$\|(^\|/)alembic/env\.py$'` |

Rules were last checked on 2026-11-30 against SQLite 3.53.1, Python 3.14/3.15,
SQLAlchemy 2.0.54, Alembic 1.20.1, psycopg 3, asyncpg, and PostgreSQL 17/18.

## Rules — SQLite connections & concurrency

See [`references/sqlite-connections.md`](./references/sqlite-connections.md).

- **SQLITE-001** — Set `journal_mode=WAL` on the writer and check the mode it returns. _(when: sqlite)_
- **SQLITE-002** — Use `synchronous=NORMAL` with WAL: never corrupt, but the last commits can be lost on power loss; define one canonical `CONNECTION_PRAGMAS` tuple. _(when: sqlite)_
- **SQLITE-003** — Give every connection a busy timeout (in Python, `connect(timeout=)` is it). _(when: sqlite)_
- **SQLITE-004** — Turn `foreign_keys` on for every connection; it's off by default. _(when: sqlite)_
- **SQLITE-005** — Start writes with `BEGIN IMMEDIATE`; roll back a failed `COMMIT` only if `in_transaction`. _(when: sqlite)_
- **SQLITE-006** — One writer connection and a pool of `mode=ro` readers (opened after WAL is enabled), each read in one explicit transaction. _(when: sqlite)_
- **SQLITE-011** — Use `sqlite3` with `autocommit=True` (3.12+; `isolation_level=None` on 3.11) and `check_same_thread=False`, one thread per connection at a time. _(when: sqlite)_ _(requires python>=3.12)_
- **SQLITE-012** — Set `cache_size` (negative means KiB) and `temp_store=MEMORY` on every connection. _(when: sqlite)_
- **SQLITE-020** — Run `PRAGMA trusted_schema = OFF` (and Python 3.12+ `SQLITE_DBCONFIG_DEFENSIVE`) on connections opening untrusted files or registering custom SQL functions. _(when: sqlite)_
- **SQLITE-022** — Never call `sqlite3` or hold its `threading.Lock` directly inside an `async def` event loop; offload via `asyncio.to_thread()` or `aiosqlite`, and set `render_as_batch=True` for Alembic on SQLite. _(when: sqlite)_

## Rules — SQLite schema & queries

See [`references/sqlite-schema-queries.md`](./references/sqlite-schema-queries.md).

- **SQLITE-008** — Key migrations on `PRAGMA user_version`, each step and its bump in one `BEGIN IMMEDIATE` transaction. _(when: sqlite)_
- **SQLITE-009** — Pass every value as a bound parameter (pair with `LiteralString`, PY-122). _(when: sqlite)_
- **SQLITE-010** — Use `STRICT` tables (`INTEGER PRIMARY KEY`, never `INT`), `CHECK` constraints, and money as integer cents. _(when: sqlite)_
- **SQLITE-015** — Store timestamps as UTC ISO-8601 `TEXT` generated by SQLite (`strftime`), paired with aware UTC datetimes (PY-073). _(when: sqlite)_
- **SQLITE-016** — Read back generated values with `RETURNING`; `fetchall()` before `COMMIT`, never with `executemany`, rows in arbitrary order. _(when: sqlite)_
- **SQLITE-017** — Insert-or-update with UPSERT (`ON CONFLICT(col) DO UPDATE SET … = excluded.…`); `INSERT OR REPLACE` deletes the row (new id, FK cascades). _(when: sqlite)_

## Rules — SQLite operations

See [`references/sqlite-ops.md`](./references/sqlite-ops.md).

- **SQLITE-007** — Run `PRAGMA optimize = 0x10002` at open (after migrations), periodically under `write_lock`, and at close. _(when: sqlite)_ _(requires sqlite>=3.46)_
- **SQLITE-013** — Batch many writes into one transaction (`executemany`). _(when: sqlite)_
- **SQLITE-014** — Know when not to use SQLite (network filesystems, many hosts or writers); leave `mmap_size` off unless measured. _(when: sqlite)_
- **SQLITE-018** — Check restored, copied, or crashed databases via `Path.as_uri()` `mode=ro` with `trusted_schema = OFF`, `PRAGMA quick_check`, and `foreign_key_check`; pass only on `[("ok",)]`. _(when: sqlite)_
- **SQLITE-019** — Back up a live database with chunked `Connection.backup(pages=100, sleep=0.05)` (or `VACUUM INTO`) to a temp file + `os.replace()`; never copy a live WAL `.db`, and check with SQLITE-018. _(when: sqlite)_
- **SQLITE-021** — Cap retained WAL size (`PRAGMA journal_size_limit`) and checkpoint cleanly on shutdown (`PRAGMA wal_checkpoint(TRUNCATE)`). _(when: sqlite)_

## Rules — PostgreSQL connections & concurrency

See [`references/postgres-connections.md`](./references/postgres-connections.md).

- **PG-001** — Size the per-process pool against `max_connections` with `pool_pre_ping`, `pool_recycle`, and `pool_timeout`; disable prepared statements when using `NullPool` behind PgBouncer. _(when: postgres)_
- **PG-013** — Lock every row a transaction will change with `SELECT … FOR UPDATE` (or `FOR NO KEY UPDATE` for parent rows), in one consistent order (`ORDER BY id`). _(when: postgres)_
- **PG-014** — Set `statement_timeout`, a shorter `lock_timeout`, and `idle_in_transaction_session_timeout` on every app connection (`options` for `psycopg`, `server_settings` for `asyncpg`); set `SET LOCAL lock_timeout` before migration DDL. _(when: postgres)_
- **PG-019** — Choose `psycopg` v3 (default single sync+async driver) vs `asyncpg` deliberately, match `connect_args` to the driver, and disable client prepared statements behind PgBouncer transaction pooling (`prepare_threshold=None` / `statement_cache_size=0`). _(when: postgres)_
- **PG-023** — Never hold a database transaction open across network I/O (HTTP calls, queues, sleeps). _(when: postgres)_
- **PG-024** — Use `SELECT … FOR UPDATE SKIP LOCKED` for database-backed job queues and worker claims. _(when: postgres)_
- **PG-026** — Set `transaction_timeout` on PostgreSQL 17+ to cap chatty long-running transactions that evade statement and idle timeouts. _(when: postgres)_ _(requires postgres>=17)_

## Rules — PostgreSQL migrations & Alembic

See [`references/postgres-migrations.md`](./references/postgres-migrations.md).

- **PG-003** — Serialize concurrent migrators with `pg_advisory_xact_lock` inside Alembic's transaction (or session-level `pg_advisory_lock` + `try/finally: unlock` when using `autocommit_block()`), honoring `context.config.attributes["url"]`. _(when: alembic)_
- **PG-004** — Test that SQLAlchemy models match the migrated schema (`compare_metadata` with `compare_type=True` and `compare_server_default=True`); review every autogenerated migration. _(when: alembic)_
- **PG-005** — Test each migration's upgrade → downgrade → upgrade round trip against the real Postgres image (bounding around irreversible `PG-016` enum revisions). _(when: alembic)_
- **PG-015** — Index live tables with `CREATE INDEX CONCURRENTLY` inside Alembic's `autocommit_block()`; drop any leftover `INVALID` index first, never `IF NOT EXISTS`. _(when: alembic)_
- **PG-016** — Add an enum value with `ALTER TYPE … ADD VALUE` inside Alembic's `autocommit_block()` and use it only after the block; downgrades cannot drop it. _(when: alembic)_
- **PG-017** — Define a deterministic `MetaData(naming_convention=...)` on SQLAlchemy `DeclarativeBase` so Alembic names every constraint predictably. _(when: sqlalchemy)_
- **PG-021** — Add `CHECK` and `FOREIGN KEY` constraints to live tables in two online steps: `ADD CONSTRAINT … NOT VALID`, then `VALIDATE CONSTRAINT`. _(when: postgres)_
- **PG-029** — Use expand-and-contract DDL for zero-downtime rolling deploys (never drop/rename columns or rewrite column types while old replicas are running). _(when: alembic)_

## Rules — PostgreSQL schema & SQLAlchemy 2.0

See [`references/postgres-schema-sqlalchemy.md`](./references/postgres-schema-sqlalchemy.md).

- **PG-018** — Configure `async_sessionmaker(expire_on_commit=False)` and explicit eager loading (`selectinload`/`joinedload` + `lazy="raise"`) to eliminate async `MissingGreenlet` crashes and N+1 storms. _(when: sqlalchemy)_
- **PG-020** — Index every foreign-key column explicitly (PostgreSQL never auto-indexes FKs). _(when: postgres)_
- **PG-022** — Choose idiomatic Postgres column types: `TIMESTAMPTZ`, `NUMERIC` for money/decimals, `TEXT` over `VARCHAR(N)`, `GENERATED ALWAYS AS IDENTITY` over `SERIAL`, `JSONB` over `JSON`, and `uuidv7()` on PG 18+. _(when: postgres)_
- **PG-025** — Parameterize every value, quote dynamic identifiers with `psycopg.sql.Identifier`, and use `INSERT … ON CONFLICT … DO UPDATE … RETURNING` for atomic upserts. _(when: postgres)_
- **PG-027** — Use SQLAlchemy 2.0 `DeclarativeBase`, `Mapped[T]` / `mapped_column()`, and 2.0 `select()`; never legacy `session.query()` or `declarative_base()`. _(when: sqlalchemy)_
- **PG-028** — Diagnose slow queries with `EXPLAIN (ANALYZE, BUFFERS)` and enable `pg_stat_statements` in production. _(when: postgres)_
