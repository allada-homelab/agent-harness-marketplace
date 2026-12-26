---
type: gotcha
title: Transcript ingest FTS triggers dominate insert cost
description: "transcripts.py ingest crawls in full text: per-row FTS5 triggers cost ~100x the insert, and PRAGMA optimize on a new, empty index makes each FTS5 merge scan the whole index; use neither."
tags: [performance]
generated: {by: okf-wiki/claude, at: 2026-12-26T14:10:35Z}
verified:
  - {by: okf-wiki/claude-haiku-5-5, at: 2026-10-31T19:04:12Z, commit: c6fd7b12cc95}
  - {by: okf-wiki/deepseek, at: 2026-11-08T08:06:11Z, commit: 31eb5827c384}
  - {by: okf-wiki/claude, at: 2026-12-26T14:10:35Z, commit: 5720bcb07a17}
sources:
  - {id: measure-2026-10-31, resource: local measurement 2026-10-31 on a snapshot of a real 2.3k-file transcript corpus}
  - {id: pr-130, resource: https://github.com/allada-homelab/agent-harness-marketplace/pull/130}
  - {id: v6, resource: commit:8a06b4d, title: Build the full-text index in one pass instead of per-row triggers}
  - {id: design, resource: https://github.com/allada-homelab/agent-harness-marketplace/pull/419, title: "The accepted ingest design of 2026-12-26, with its measurements"}
---

# Transcript ingest FTS triggers dominate insert cost

## Symptom

`transcripts.py ingest` throughput fell as the corpus grew: 5.1 files/s early, 2.7 files/s later. At 883 s, insert time was 867 s against 16 s of parsing [^pr-130].

## What fails

Inserting one 1.8k-message Claude file took 28.9 s with trigger `messages_fts_ai` present and 0.27 s without it; into an empty db it took 0.3 s [^measure-2026-10-31]. Dropping secondary indexes changed nothing. FTS5 `automerge=0` and `crisismerge=64` changed nothing either [^measure-2026-10-31].

`annotate()` runs `UPDATE messages SET injected ...`, which fired the AFTER UPDATE trigger `messages_fts_au` — it re-indexed every touched row even though the indexed text never changes [^measure-2026-10-31].

A second trap has the same symptom. `PRAGMA optimize` on a new database recorded the still empty FTS5 tables as two rows in `sqlite_stat1`. The planner then scanned the whole index for each segment FTS5 merged away: 1,696 s for one build instead of 106 s [^design].

## What works

- No triggers since schema 6 [^v6]. The writer itself changes the full text of the messages it adds, changes or deletes, in the same transaction (`_fts`), and `_fts_finish` adds the new ones at the end [^design].
- `_fts_finish` covers every id above the highest one in `messages_fts_docsize`, so an id at or below it must never go to another message.
- When FTS5 refuses a change, the index is emptied and built again in the same run.
- `_connect` never runs `PRAGMA optimize`; `ingest` runs it once at its end, when the tables are full, and `ANALYZE` skips the full-text tables.

## Why

A trigger runs per row, also when only `injected` changes, and its cost grows with the index. Tuning FTS5's merge settings does not reach it [^measure-2026-10-31]. The writer knows which texts changed and touches only those.

## Verify

- `modules/agent-transcripts/skills/transcript-ingest/transcripts.py` :: /CREATE TRIGGER/ => 0
- `modules/agent-transcripts/skills/transcript-ingest/transcripts.py` :: `def _fts_finish`
- `modules/agent-transcripts/skills/transcript-ingest/transcripts.py` :: `must not run here: it recorded the empty full-text index`
