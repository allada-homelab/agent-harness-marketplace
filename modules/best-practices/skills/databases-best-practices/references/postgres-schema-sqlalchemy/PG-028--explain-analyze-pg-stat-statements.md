---
type: Best-Practice Rule
title: Diagnose slow queries with `EXPLAIN (ANALYZE, BUFFERS)` and enable `pg_stat_statements`
description: Diagnose slow queries with `EXPLAIN (ANALYZE, BUFFERS)` and enable `pg_stat_statements` in production.
tags: [performance, observability]
x-bp-when: postgres
---

**What.** Enable `pg_stat_statements` in production
(`shared_preload_libraries = 'pg_stat_statements'` +
`CREATE EXTENSION IF NOT EXISTS pg_stat_statements`) to rank queries by
total execution time and I/O. Before adding indexes or rewriting a slow
query, inspect its actual plan on realistic data volume with
`EXPLAIN (ANALYZE, BUFFERS)` (wrapped in `BEGIN; … ROLLBACK;` for write
statements).

**Why.** Guessing which query is slow or which index the planner will use
wastes time and adds write-amplifying unused indexes. Plain `EXPLAIN`
shows only planner *estimates*, which can be orders of magnitude wrong
when statistics are stale. `EXPLAIN (ANALYZE, BUFFERS)` shows actual row
counts vs estimates, exact timing per node, and shared buffer hits/reads —
immediately exposing sequential scans, bad row estimates, or disk spills.
`pg_stat_statements` captures the queries that actually dominate total
database time across the whole fleet (including high-frequency 5 ms N+1
queries that never appear in `log_min_duration_statement`).

Sources: <https://www.postgresql.org/docs/18/using-explain.html>,
<https://www.postgresql.org/docs/18/pgstatstatements.html>

> EXPLAIN ANALYZE actually executes the query and reports real run times and row counts alongside estimates; BUFFERS reports shared, local, and temp block hits and reads.
> — PostgreSQL 18 docs (summary)

**How.** Enable in `postgresql.conf` (or Postgres container command
arguments):

```ini
shared_preload_libraries = 'pg_stat_statements'
pg_stat_statements.track = top
```

Inspect top queries by cumulative execution time:

```sql
SELECT calls,
       round(total_exec_time::numeric, 1) AS total_ms,
       round(mean_exec_time::numeric, 1)  AS mean_ms,
       rows,
       left(query, 100) AS query
FROM pg_stat_statements
ORDER BY total_exec_time DESC
LIMIT 15;
```

Inspect a specific query plan (wrap writes in `BEGIN` / `ROLLBACK` so
`ANALYZE` doesn't commit mutations):

```sql
BEGIN;
EXPLAIN (ANALYZE, BUFFERS)
SELECT id, amount FROM invoice WHERE customer_id = 42 ORDER BY created_at DESC LIMIT 20;
ROLLBACK;
```

**When NOT to apply.** Never run `EXPLAIN ANALYZE` on a slow or mutating
statement directly in production without wrapping writes in
`BEGIN; … ROLLBACK;` and setting a `statement_timeout`
([PG-014](../postgres-connections/PG-014--postgres-timeouts.md)) — `EXPLAIN ANALYZE` executes
the query for real. On managed Postgres where `shared_preload_libraries`
is fixed, enable `pg_stat_statements` through the provider's parameter
group instead.
