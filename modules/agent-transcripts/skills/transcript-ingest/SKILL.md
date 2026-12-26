---
name: transcript-ingest
description: Export Claude Code, pi and dsh transcripts into the on-device agent-transcripts cache and build or refresh the derived sqlite index over them. Use when the user wants to "export claude, pi or dsh transcripts", "collect chat histories", "index transcripts", "ingest transcripts into sqlite", or "refresh the transcript index". Read-only and incremental; never writes into a git repo. The database is derived and safe to delete; raw files stay canonical. Querying it is the transcript-query skill.
tags: [observability]
---

# transcript-ingest

Copies Claude Code, pi and dsh session files from every place they live on this machine
(host directories and dev-container docker volumes) into the agent-transcripts cache, then
parses them into one sqlite database beside them, so later analysis queries a single schema
instead of re-parsing three formats.

**The raw files are canonical; the database is derived.** Deleting it loses nothing — a
rebuild re-reads `raw/`. A parse failure is recorded against the file and does not stop the
run.

## Refresh: export every harness, then index

```bash
# Dry-run first: lists each source and the file count it would copy, writes nothing.
uv run --script ./transcripts.py refresh --dry-run

# Export claude, pi and dsh, then ingest.
uv run --script ./transcripts.py refresh
```

This is the step every recipe that says "refresh the index" means. A re-run copies only
files whose size or integer mtime changed. A harness with no sessions, or a machine without
docker, gets a warning, not an error. A file that cannot be read is reported and tried again
by the next run; the rest is exported. `refresh` exits as `ingest` does (below). Where each
harness's files come from, the `raw/` layout, the manifest and the single-harness
`export <harness>` command are in `./references/export.md`.

## The commands

```bash
# Index everything new or changed since the last run, without exporting.
uv run --script ./transcripts.py ingest

# Build the index anew in a new file (a schema change does this on its own).
uv run --script ./transcripts.py ingest --rebuild

# Flag standing-instruction boilerplate as `injected` (also auto-run at the end of ingest).
uv run --script ./transcripts.py annotate [--min-sessions N] [--exclude-role R]

# Rebuild the full-text index in one pass.
uv run --script ./transcripts.py fts

# What is in the cache and the index.
uv run --script ./transcripts.py stats

# Every record and block shape in the cache, its count, and whether it is parsed.
uv run --script ./transcripts.py coverage
```

Options: `--dest DIR` overrides the cache root (default `$AGENT_TRANSCRIPT_DIR`, else an
`agent-transcripts` directory inside the user's cache directory) on every command.

## One run at a time, and one transaction per run

- **Lock.** `ingest`, `annotate` and `fts` take an exclusive lock on `<cache>/ingest.lock`. A
  second run started while one holds it prints `another ingest is running (pid N)`, changes
  nothing and exits **75**. The lock dies with its process, so a crash never leaves a stale
  one behind.
- **Only what changed is written.** Ingest parses the new and changed files, or every file
  after a parser update, compares the result with the stored rows and writes the
  differences, search included, in one transaction. Readers see the index as it was before
  the run or after it. A run that is killed changes nothing, and the next one starts over.
  A parser update takes a few minutes on a large cache.
- **New file.** The first index, a new schema, `--rebuild` and an index that SQLite reports
  as damaged are built from nothing under `<cache>/gens/`; then the `transcripts.db` symlink
  moves onto the new file in one rename. Readers keep the old index until then, and the next
  run deletes it. This needs room for a second index. Never edit or delete files under
  `gens/` by hand; `ingest --rebuild` is the way to start over.
- **Full-text index.** It always matches the messages. When FTS5 refuses a change, the run
  builds the index anew. `search.py` and `excerpt.py` still refuse a stale one
  (`full-text index is stale`, exit 2), which only an older version of this module leaves
  behind; the next `ingest` repairs it. `fts` refuses an index of an older schema.
- **Newer index.** An index built by a newer version of this module is refused, never
  rebuilt over: each harness installs its own copy, and two versions rebuilding over each
  other would never settle. Only `ingest --rebuild` replaces it: that is the way back to an
  older version, once every harness has that one.
- **Exit codes.** `ingest` exits **0** when the run completed, even when some files failed
  to parse: those are recorded with `files.status = 'error'`, listed on stderr, and
  counted in an `errors: N files failed to parse or to be read` line. A file that cannot be
  read keeps the session that is stored of it, and the next run tries it again. `ingest`
  exits **1** when the run itself failed and **75** when another run holds the lock.
- **Torn records.** A write cut short by a full disk or a crash leaves a record without its
  tail; the harness's next append then lands on the same line. Ingest drops that fragment,
  keeps the record glued after it and the rest of the file, and prints a
  `torn: <file> line N` warning, so one lost record never drops the whole session. A torn
  final line is dropped the same way.
- **Coverage.** `COVERAGE` in `transcripts.py` lists every record and content-block shape
  each harness writes, as parsed or skipped with a reason. A shape it does not list is new,
  usually after a harness upgrade: ingest still succeeds but prints a
  `coverage: <harness> <shape> unknown xN (e.g. <file>)` line, and `coverage` exits **1**.
  Decide whether the new shape carries data worth indexing, then add it to the parser or
  to the table.

## Schema summary

`transcripts.db` sits beside `raw/`:

- `files` — one row per raw file: `harness`, `relpath` (unique), `size`, `mtime`,
  `parser_version`, `status`, `error`, `parsed_at`. A file is re-parsed when it is new, its
  size or mtime changed, or its recorded parser version is older than the current one. All
  copies of a session (files of the same name, for dsh session directories of the same name)
  are read together, so the order in which they arrived does not matter.
- `sessions` — `harness`, `native_id`, the owning file, `cwd`, `project_key`, `kind`
  (`main`, `subagent` or `scripted`), `parent_native_id`, `started_at`, `ended_at`, `model`, `title`,
  and `fingerprint` — a SHA-256 over the message count and the first and last messages'
  id, role, timestamp and text, which ingest uses to tell a copy of a session (kept once,
  even when its lines carry different metadata, as a Claude workflow agent's second log
  does) from a different session that shares its id (both kept).
  A Claude file anywhere under a session's `subagents/` directory is a `subagent` whose
  `parent_native_id` is that session — direct subagents and Workflow agents
  (`subagents/workflows/<run>/agent-<id>.jsonl`) alike. Its `parent_call_id` is the tool call that
  spawned it, from the `<agent>.meta.json` Claude writes beside the log (`NULL` for logs
  without one, and for pi and dsh). A subagent's `started_at` is its
  first record of its own, not the parent turns Claude copies into its log. Remote
  Control's `<session>/remote-control/<session>.jsonl` mirrors the main log and is not
  indexed; the subagents beside it are. A `scripted` session is one a program started
  (`claude -p`, the Agent SDK) and no person wrote in: Claude logs what started a session and
  who wrote each message. A session a person starts from a phone also comes through the SDK and
  stays `main`. pi and dsh logs do not say, so theirs are `main`.
- `messages` — per session: `ord`, `native_id`, `parent_native_id`, `on_main_path`, `role`
  (`user`, `assistant`, `tool_result`, `system`), `ts`, `text`, `model`, `stop_reason`,
  token counts, and `injected`. The original record is not stored; the raw file is
  canonical. The token counts are
  `input_tokens`, `output_tokens`, `cache_read_tokens` and `cache_write_tokens`, as the
  harness reported them: every harness reports `input_tokens` **exclusive** of the prompt
  cache, so the prompt a turn actually processed is `input_tokens + cache_read_tokens +
  cache_write_tokens` (`NULL` cache columns mean the harness did not report them).
  Claude Code writes one row per content block of an API response, each repeating the
  response's usage, so ingest stores that usage once — each field's maximum across the
  response's rows, on its last row — and leaves the other rows' counts `NULL`. A `sum()`
  over `messages` therefore counts each API call once per session: a continued session also
  holds the last calls of the one before it, with the same `native_id`.
  `user` is the human. A turn the harness wrote in the user's place is a `system` row with
  `injected = 1`, decided by the harness's own author fields, not by its text: Claude's
  `isMeta`, `isCompactSummary` and `origin.kind` (anything but `human`), plus any turn that
  is a `<task-notification>`; dsh's `source.kind` (anything but `user`: goal, plugin,
  agent-instructions, subagent-settled, …). Older records without those fields stay
  `user`, so review still strips known boilerplate from user text (`signals.py`).
  A Claude prompt typed while the agent was working (`queued_command`) is a `user` row in
  its place, unless the file also holds it as an ordinary user record within 10 minutes. A dsh
  `compaction/summary` is a `system` row. A Claude API error's `stop_reason` is
  `api_error:<kind>`; an interrupted dsh response's is `interrupted`. A Claude custom title
  (`/rename`) wins over the generated one. A Claude message's `parent_native_id` skips the
  records that are not indexed (hook attachments, system lines), so `on_main_path` follows
  the whole conversation.
  The other Claude `system` rows are hook context: only the `additionalContext` string
  (from the JSON stdout of a `hook_success` record, or of a background hook's
  `async_hook_response`, or from a `hook_additional_context` record) of a
  SessionStart hook (as it is, one row per distinct text per session), a UserPromptSubmit
  or PreToolUse hook (`<hookName> hook additional context: <text>`, one row per firing), and
  a Stop hook's summary (`Stop hook additional context: <text>`). The allowlist is strict —
  every other attachment (including PostToolUse hooks, which can repeat the tool output) and
  any non-JSON hook stdout is skipped. A `<task-notification>` row whose task output export
  kept (see `references/export.md`) has that output appended as `<task-output>…</task-output>`.
  A Claude tool result cut to a `<persisted-output>` preview has the full text Claude saved
  beside the log (`<session>/tool-results/<id>.txt`) appended as `<full-output>…</full-output>`,
  its last 64 KiB when longer.
  `turn_ms` is set on a turn's last message: Claude's own `turn_duration` for the turn.
  `injected` is `1` for a message
  that is standing-instruction boilerplate — a `system` message, or any non-`tool_result`
  message whose normalized text appears in several distinct sessions (a standing instruction
  the harness prepends to every session). The `annotate` pass computes it; `ingest` runs it
  automatically at the end. The `transcript-query` skill's `search.py --exclude-injected` drops
  these so a term search reflects what sessions actually did, not the instruction text that
  appears everywhere.
- `tool_calls` — per message: `call_id`, `name`, `arguments`, the result message, `is_error`,
  `duration_ms` and `background`. A call runs from its start (Claude's `call-started`
  record, else its message's `ts`) to its result's `ts`; a `background` call (Claude's
  `run_in_background`, or one a task notification names) runs until its task notification
  instead, and has no `duration_ms` if none arrived. A dsh call that ran as a job runs from
  the job's start to its finish (`job/settled`). Only Claude marks `background`.
- `events` — what a session recorded beside the conversation: `ts`, `kind`, `name`, `value`,
  `duration_ms`. `EVENT_KINDS` in `transcripts.py` says what each kind holds: Claude's
  `api_request` (query source and requested model, per API request), `permission_mode` (per
  change), `pr_link` (once per PR), `stop_hook` (each Stop hook's run time; Claude names hooks
  only `command hook N`), `model_fallback`, `model_refusal` (an API refusal that no other model
  answered) and `api_error`; dsh's `approval` (tool, outcome and
  wait) and `api_error` (each `llm/retry`).
- `messages_fts` — an FTS5 external-content index over `messages.text`, changed in the
  transaction that changes the messages (no triggers).
- `meta` — `key`/`value` pairs: `schema_version` and `parser_version` of the last run,
  `built_at` (when it was), and `fts_max_id` and `fts_dirty`, by which `search.py` and
  `excerpt.py`, older installs included, tell a stale full-text index.
- `session_signals` — one row per main session, what `transcript-review`'s `queue` ranks
  by: `message_count`, `ends_on_user`, and `correction` (the first short correcting user
  turn, boilerplate stripped). Every `ingest` fills the rows its new sessions lack; the
  rules and their `signals_version` live in `signals.py`, and a version change recomputes
  every row from the stored messages without re-parsing a file.

`text` holds text blocks only (no tool arguments, no thinking). A message that is still there
when its file is parsed again keeps its row and its `id`. A file that is no longer in the raw set loses
its rows on the next `ingest`. Each dsh session directory is indexed from its
highest-numbered `session.vN.jsonl.zstd` only (the legacy `session.jsonl.zstd` counts as
version 0), since each dsh format upgrade rewrites the whole history into the new file; an
older log loses its rows once a newer one sits beside it. A file matching
`session*.jsonl.zstd` in neither form fails the run (exit 1), so a new naming scheme is
noticed rather than indexed twice.

## Privacy invariants

- **Transcripts and anything derived from them never enter a git repo** — the database is as
  sensitive as the raw files. The worktree guard aborts when the resolved cache root's nearest
  existing ancestor is inside a git worktree (`git rev-parse --is-inside-work-tree`).
- **Sources are read-only.** Host files are copied out, never written to or pruned. Docker
  volumes are read by one throwaway `alpine` container without a network, each mounted `:ro`.
  It lists their files and streams a `tar` of the new and changed ones; nothing execs into a
  work container.
- Raw files in the cache are read, never rewritten; the exports stay the source of truth.
- Fixtures in this repo are synthetic; real transcript text is never copied into it.
