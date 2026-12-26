---
name: transcript-query
description: Query the agent-transcripts sqlite index to measure tool use, sessions, projects and activity across Claude Code, pi and dsh without loading transcript prose into context. Use when the user wants to find an old chat or session ("find the session where we built X", "which chat was that in"), "query transcripts", "how often did I use X", "find sessions where …", "which sessions or tools cost the most tokens", or any question answered from chat history. Aggregates first, bounded excerpts only where judgment is required.
tags: [observability]
---

# transcript-query

Answers questions from the index the `transcript-ingest` skill builds. Everything here is
read-only: the query path never writes to the database and never touches `raw/`.

## The rule that matters

**Aggregate first; read prose only one message at a time, and only when a count cannot
answer the question.** The index holds the user's entire chat history across three harnesses.
A single message in it can exceed a megabyte, and the message text as a whole runs to
hundreds of megabytes, so a `SELECT text FROM messages WHERE …` over many rows empties
private conversations into context and destroys the session it was meant to inform.

In practice:

- Selecting `count(*)`, `avg`, `sum`, ids, names, timestamps and other metadata: always fine.
- Selecting `text` across many rows: never. Group and count instead.
- Selecting one message's `text` to adjudicate a specific case: fine, through the excerpt
  form below, which caps what comes back.

`./query.py` enforces the caps rather than trusting discipline: every cell is truncated and
every result set is limited. Raising `--width` or `--limit` far above the defaults is the
moment to ask whether an aggregate would do.

## Running a query

Go through the script, not the `sqlite3` binary: it opens the index read-only and applies the
caps.

```bash
uv run --script ./query.py "SELECT harness, count(*) FROM sessions GROUP BY 1"
```

Placeholders are positional, which keeps user-supplied strings out of the SQL text:

```bash
uv run --script ./query.py "SELECT count(*) FROM tool_calls WHERE name = ?" Bash
```

Options: `--dest DIR` overrides the cache root (same resolution as the ingest
skill), `--limit N` sets the row cap (default 50), `--width N` the per-cell character cap
(default 200). If the index does not exist yet, run
`uv run --script ../transcript-ingest/transcripts.py refresh` first.

## Worked queries

Tool use, ranked, with failure counts:

```sql
SELECT name, count(*) AS n, sum(is_error) AS errs
FROM tool_calls GROUP BY 1 ORDER BY n DESC
```

Where the work happened:

```sql
SELECT project_key, count(*) AS sessions
FROM sessions GROUP BY 1 ORDER BY sessions DESC
```

Activity by month:

```sql
SELECT strftime('%Y-%m', started_at, 'localtime') AS month, count(*) AS sessions
FROM sessions WHERE started_at IS NOT NULL GROUP BY 1 ORDER BY 1 DESC
```

Which tools fail most, ignoring rare ones:

```sql
SELECT name, round(100.0 * sum(is_error) / count(*), 1) AS pct_error
FROM tool_calls GROUP BY 1 HAVING count(*) > 100 ORDER BY pct_error DESC
```

Main conversations versus subagent transcripts:

```sql
SELECT harness, kind, count(*) FROM sessions GROUP BY 1, 2
```

A Claude `subagent` is any file under a session's `subagents/` directory, and its
`parent_native_id` is that session. That includes Workflow agents, which sit at
`subagents/workflows/<run>/agent-<id>.jsonl`; each run's `journal.jsonl` there is a
`subagent` row with no messages. Count Workflow agents by their file:

```sql
SELECT count(*) AS workflow_agents
FROM sessions s JOIN files f ON f.id = s.file_id
WHERE s.harness = 'claude' AND f.relpath LIKE '%/subagents/workflows/%/agent-%'
```

Tokens processed per harness. `input_tokens` excludes the prompt cache on every harness,
so summing it alone undercounts a cache-heavy session by an order of magnitude; add the
cache columns (`NULL` where the harness did not report them). Each Claude API call's usage
sits on one row of its response, the others `NULL`, so a sum counts it once per session. The
calls that a continued session repeats count twice (0.2% of one index, seen 2026-12-25; "Schema
facts that change answers" says how to leave them out):

```sql
SELECT harness, sum(input_tokens) AS uncached, sum(cache_read_tokens) AS cache_read,
       sum(cache_write_tokens) AS cache_write,
       sum(coalesce(input_tokens, 0) + coalesce(cache_read_tokens, 0)
           + coalesce(cache_write_tokens, 0)) AS prompt_processed,
       sum(output_tokens) AS output
FROM messages GROUP BY 1
```

What ran beside the conversation is in `events` (kinds in the ingest skill's schema). Which
sessions fell back to another model, or asked for one the session did not answer with:

```sql
SELECT s.native_id, e.kind, e.name, e.value, e.ts
FROM events e JOIN sessions s ON s.id = e.session_id
WHERE e.kind = 'model_fallback'
   OR (e.kind = 'api_request' AND e.name LIKE 'repl_main_thread%' AND e.value <> s.model)
ORDER BY e.ts DESC LIMIT 50
```

How much a session says, without tool traffic. Tool results are their own `tool_result`
rows and call arguments live in `tool_calls`; an assistant message that makes calls has
empty text. So user plus assistant text is the conversation itself (`system` rows are
counted apart because they are mostly harness text):

```sql
SELECT s.native_id,
       sum(CASE WHEN m.role IN ('user', 'assistant') THEN length(m.text) END) AS chat,
       sum(CASE WHEN m.role = 'system' THEN length(m.text) END) AS system_rows,
       sum(CASE WHEN m.role = 'tool_result' THEN length(m.text) END) AS results
FROM sessions s JOIN messages m ON m.session_id = s.id
WHERE s.kind = 'main' AND s.started_at >= ?
GROUP BY 1 ORDER BY chat DESC
```

`../transcript-analyze/corpus.py sizes` prints the same split as percentiles.

### Where the tokens go: cost by session, model and tool

Token kinds and models are not priced alike, so a raw sum ranks the wrong things first. The
recipes count in **dollars at list price**. `query.py` adds the SQL function
`dollars(model, input, output, cache_read, cache_write)` for the tokens of one API call. Its
prices stand in one table at the top of `query.py`, with the date they were read on the
[price list](https://platform.claude.com/docs/en/about-claude/pricing). Give it one call at a
time and sum the results: Haiku 5.5 costs more in a call with a prompt over 100,000 tokens.

**A model that is not in the table has no price, not a price of 0.** `dollars` gives `NULL`
for it, and `sum` skips a `NULL` without a word. So the recipes show `unknown` where nothing in
a row has a price. Where a row can mix models, its `no_price` column says what the sum leaves
out: read that `usd` as "at least". Both kinds of row sort first, so the row limit cannot hide
them. Tell the user about both. For a new Claude model, read the price list
and add a row to the table.

What the dollars are not:

- Not a bill. A subscription is not billed per token, and a discount does not show. Use them to
  compare.
- Not the price of the day of the call: the table holds one price per model.
- Every cache write counts as a one-hour write (2× the input price), which is what Claude Code
  does. The five-minute cache is 1.25×, and the index does not split the two.
- Fast mode (twice the price) and US-only inference (1.1×) are not in the index, so such calls
  come out too low.

The index does not hold every token Claude Code spends. Background calls (titles,
classifiers, compaction) write no message row. In one index, the message rows held 87% of
the cost that Claude Code's own `cost-state` records report, and 43% of Haiku's (seen
2026-11-18).

Each recipe takes a start date (`2026-10-01`), read as UTC (see "Schema facts that change
answers").

The costliest sessions, with each subagent rolled into the session that started it:

```sql
WITH u AS (
  SELECT s.harness, coalesce(s.parent_native_id, s.native_id) AS root, s.kind = 'subagent' AS sub,
         m.model, dollars(m.model, m.input_tokens, m.output_tokens, m.cache_read_tokens,
                          m.cache_write_tokens) AS usd
  FROM messages m JOIN sessions s ON s.id = m.session_id
  WHERE m.output_tokens IS NOT NULL AND m.ts >= ?
)
SELECT u.root, p.project_key, p.started_at, coalesce(round(sum(usd), 2), 'unknown') AS usd,
       round(100.0 * sum(CASE WHEN sub THEN usd END) / sum(usd)) AS pct_subagent,
       group_concat(DISTINCT CASE WHEN usd IS NULL THEN coalesce(u.model, 'unnamed') END) AS no_price
FROM u LEFT JOIN sessions p ON p.native_id = u.root AND p.harness = u.harness AND p.kind <> 'subagent'
GROUP BY u.harness, u.root ORDER BY no_price IS NOT NULL DESC, usd DESC
```

A session's cost by model, main thread against subagents (the place to see whether
subagents run on a cheaper model):

```sql
SELECT s.kind, m.model, count(*) AS api_calls,
       coalesce(round(sum(dollars(m.model, m.input_tokens, m.output_tokens, m.cache_read_tokens,
                                  m.cache_write_tokens)), 2), 'unknown') AS usd
FROM messages m JOIN sessions s ON s.id = m.session_id
WHERE m.output_tokens IS NOT NULL AND m.ts >= ?
GROUP BY 1, 2 ORDER BY usd DESC
```

**What a tool costs is not its output size.** A tool result enters the context once, as a
cache write. After that, every API call in the session reads it from the cache again,
until a compaction removes it. So a 4,000-token result read again by 200 later Opus 5.6 calls
costs 0.16 dollars for the reads, on top of 0.03 for the write. The next recipe charges each result
the write at the price of the model that made the call, and a cache read at the price of each
later call. A result with a call in that chain that has no price is not in `usd`; `no_price`
counts them. The token count is an estimate of
characters ÷ 4 (of an output Claude cut, only the preview: the `<full-output>` that ingest
appended never entered the context), and the result's context ends at the next compaction
summary (Claude only; other harnesses mark compaction differently). Each result row belongs to exactly one call
(seen 2026-11-18), so no result is counted twice:

```sql
-- recipe: tool-residency
WITH priced AS (  -- read_usd: one token that this call reads from the cache
  SELECT *, CASE WHEN output_tokens IS NOT NULL THEN dollars(model, 0, 0, 1, 0, prompt) END AS read_usd
  FROM (SELECT *, coalesce(input_tokens, 0) + coalesce(cache_read_tokens, 0)
                  + coalesce(cache_write_tokens, 0) AS prompt
        FROM messages
        WHERE harness = 'claude'
          AND session_id IN (SELECT session_id FROM messages WHERE ts >= ?))
),
seq AS (
  SELECT m.id, m.session_id, m.model, m.prompt, m.output_tokens IS NOT NULL AS has_usage,
         coalesce(nullif(instr(m.text, char(10) || char(10) || '<full-output>'), 0) - 1,
                  length(m.text)) AS chars,
         sum(m.output_tokens IS NOT NULL) OVER w AS calls_before,
         total(m.read_usd) OVER w AS read_before,
         sum(m.output_tokens IS NOT NULL AND m.read_usd IS NULL) OVER w AS unpriced_before,
         sum(m.role = 'system' AND m.text LIKE 'This session is being continued from a previous%')
           OVER w AS epoch
  FROM priced m
  WINDOW w AS (PARTITION BY m.session_id ORDER BY m.ord)
),
span AS (SELECT session_id, epoch, max(calls_before) AS calls_end, max(read_before) AS read_end,
                max(unpriced_before) AS unpriced_end
         FROM seq GROUP BY 1, 2),
result AS (
  SELECT t.name, t.arguments, r.chars, sp.calls_end - r.calls_before AS later_calls,
         CASE WHEN sp.unpriced_end = r.unpriced_before
              THEN r.chars / 4.0 * (dollars(c.model, 0, 0, 0, 1, u.prompt)
                                    + sp.read_end - r.read_before) END AS usd
  FROM tool_calls t
  JOIN seq r ON r.id = t.result_message_id
  JOIN seq c ON c.id = t.message_id
  -- the last row of the same response: ingest stores the usage only there
  LEFT JOIN seq u ON u.session_id = c.session_id AND u.has_usage
                 AND u.calls_before = c.calls_before + NOT c.has_usage
  JOIN span sp ON sp.session_id = r.session_id AND sp.epoch = r.epoch
)
SELECT name, count(*) AS calls, round(avg(chars) / 4) AS avg_tokens,
       round(avg(later_calls)) AS avg_later_calls,
       coalesce(round(sum(usd), 2), 'unknown') AS usd, sum(usd IS NULL) AS no_price
FROM result GROUP BY 1 ORDER BY no_price > 0 DESC, usd DESC
```

To see which targets of one tool cost the most (the files `Read` loads, the commands
`Bash` runs, the URLs `WebFetch` gets), keep the `WITH` steps above. Then
replace the final `SELECT` with this one, and pass the tool name as a second parameter:

```sql
SELECT coalesce(json_extract(arguments, '$.file_path'), json_extract(arguments, '$.url'),
                substr(json_extract(arguments, '$.command'), 1, 40),
                substr(arguments, 1, 60)) AS target,
       count(*) AS calls, round(avg(chars) / 4) AS avg_tokens,
       coalesce(round(sum(usd), 2), 'unknown') AS usd, sum(usd IS NULL) AS no_price
FROM result WHERE name = ? GROUP BY 1 ORDER BY no_price > 0 DESC, usd DESC
```

Cost by Claude subagent type (`Explore`, `implementer`, …) and model. The type is in the
`Agent` call's arguments (no type means `general-purpose`). The call's result text names
the agent as `agentId: <17 hex chars>`, and the subagent's session is `agent-<that id>`
(seen 2026-11-18). Workflow agents are not started by an `Agent` call, so they do not
appear here:

```sql
WITH spawn AS (
  SELECT DISTINCT coalesce(json_extract(t.arguments, '$.subagent_type'), 'general-purpose')
           AS agent_type,
         'agent-' || substr(r.text, instr(r.text, 'agentId: ') + 9, 17) AS native_id
  FROM tool_calls t JOIN messages r ON r.id = t.result_message_id
  WHERE t.harness = 'claude' AND t.name = 'Agent' AND r.text LIKE '%agentId: %'
),
cost AS (
  SELECT s.native_id, m.model,
         dollars(m.model, m.input_tokens, m.output_tokens, m.cache_read_tokens,
                 m.cache_write_tokens) AS usd
  FROM messages m JOIN sessions s ON s.id = m.session_id
  WHERE s.harness = 'claude' AND s.kind = 'subagent' AND m.output_tokens IS NOT NULL
    AND m.ts >= ?
)
SELECT sp.agent_type, c.model, count(DISTINCT c.native_id) AS agents,
       coalesce(round(sum(c.usd), 2), 'unknown') AS usd,
       round(sum(c.usd) / count(DISTINCT c.native_id), 2) AS usd_per_agent
FROM cost c JOIN spawn sp ON sp.native_id = c.native_id
GROUP BY 1, 2 ORDER BY usd DESC
```

## Schema facts that change answers

Each was confirmed against a real index; get one wrong and a count or a judgment is wrong.

- **Every timestamp is UTC, and the user's day is not.** `substr(started_at, 1, 10)` put 14%
  of one user's sessions, the evening ones, on the next day (seen 2026-12-25). Group by
  `date(started_at, 'localtime')`, and compare a date the user names as
  `ts >= strftime('%Y-%m-%dT%H:%M:%S', '2026-10-01', 'utc')`.
- **`on_main_path = 0` is not "off to the side".** Every message before a compaction is off
  the main path, and so is every message the user typed while the agent was working. In
  long sessions most messages are off it (seen 2026-11-16). For the whole conversation,
  order by `ord` and do not filter on `on_main_path`.
- **`injected` is a frequency guess, not a source label.** The ingest `annotate` pass marks
  text seen in several sessions. Before 0.14.0 that also caught short human replies ("yes",
  "go", "commit and push": 770 rows in one index, seen 2026-11-16); it now skips user rows
  under 200 characters, from the next ingest that parses anything (or
  `transcripts.py annotate`). Use it to drop standing instructions from a search, never to
  decide whether the human said something. To strip harness text from a user row, remove
  `<system-reminder>` and similar blocks by structure, as `review.py` does.
- **Mid-turn messages are ordinary `user` rows** (ingested from `queued_command`
  attachments, `on_main_path = 0`). A copy may also appear inside a `tool_result`; the
  `user` row is the one to count.
- **`system` rows are mostly harness text,** distinguishable by their opening:
  `Base directory for this skill:` (a skill body, reloaded on every invocation; one
  scheduled session reloaded skills 677 times, 26 million characters),
  `This session is being continued from a previous` (a compaction summary),
  `<agent-message` or `Another Claude session sent a message` (a subagent's or peer's
  report), `<task-notification>`.
- **A final report may live in `tool_calls.arguments`, not in message text.** A subagent or
  headless run that answers through `StructuredOutput` or `SubagentHandback` leaves its
  message text empty. Read it with
  `SELECT name, arguments FROM tool_calls WHERE message_id = ?`, or
  `../transcript-review/review.py expand <session> <ord>`.
- **A background subagent's result is not its report.** The `Agent` call's result says the
  agent was launched; the report arrives later as a `system` row. Join a call to the
  subagent's own session on `parent_call_id = tool_calls.call_id`; where that is `NULL`, its
  first user message equals the call's `prompt` argument.
- **`parent_native_id` is the main session, not the agent that dispatched.** Claude files a
  worker's own subagents beside the worker, under the main session (767 of 4,150 subagents in
  one index, seen 2026-12-22). The session that made the `parent_call_id` call is the real
  parent. A forked subagent's log also holds copies of the main session's calls, so when both
  hold the call, the main session made it.
- **A continued session repeats the end of the one before it.** Claude copies the latest
  messages, their ids, token counts and tool calls included, into the new file (up to 470
  messages, seen 2026-12-22). A sum over both sessions counts them twice: count each
  `messages.native_id` once. `../transcript-review/review.py read <session> --index` names the
  session it continues and the last copied ord.
- **Scripted sessions are a kind of their own.** Headless review rounds and scheduled jobs are
  `kind = 'scripted'`, so `kind = 'main'` is what a person took part in (half of the sessions
  that are not subagents were scripted in one index, seen 2026-12-23). Their prompt still counts
  as `user` text: without the filter they top any "most user text" ranking. pi and dsh logs do
  not mark them.

## Full-text search

The `messages_fts` index searches message text. Search returns **where** something was
discussed, not the text itself. An ingest commits it together with the messages. Only a version
of this module before 0.32.0 can leave it behind them; `search.py` and `excerpt.py --term` check
`meta` first and refuse such an index with `full-text index is stale; run: uv run --script
…/transcript-ingest/transcripts.py ingest` and exit 2. Run that command and retry. A hand-written
`MATCH` in `query.py` gets no such check: it is current only when `meta.fts_dirty = 0` and
`meta.fts_max_id >= max(messages.id)`.

```sql
SELECT s.harness, s.native_id, count(*) AS hits
FROM messages_fts
JOIN messages m ON m.id = messages_fts.rowid
JOIN sessions s ON s.id = m.session_id
WHERE messages_fts MATCH ?
GROUP BY 1, 2 ORDER BY hits DESC
```

Two traps, both of which fail loudly:

- **Match against the table name, never a table alias.** `WHERE f MATCH ?` with `f` as an
  alias raises "no such column: f". Write `messages_fts MATCH ?`.
- **Quote any term containing a hyphen or punctuation.** A bare `force-with-lease` is parsed
  as FTS5 operators and raises a syntax error; pass it as `"force-with-lease"`, quotes
  included, so it is one phrase. (`--term` of `search.py` and `excerpt.py` does that for you and
  keeps FTS5's phrases, `AND`/`OR`/`NOT`, groups, `NEAR(a b, 4)` and `prefix*`.)

## Hunting a topic: `search.py`, `excerpt.py`, `cluster.py`

A plain FTS `MATCH` over `messages_fts` returns **where** a term appears, but it is noisy:
the harness injects standing instructions (e.g. the AGENTS.md "always check for a dev
container first" rule) into every session, so a term that appears in one of those shows up in
hundreds of sessions that never actually discussed it. Three sibling scripts close that gap.
They are read-only and cap output exactly like `query.py`.

### `search.py` — which sessions, with two noise knobs

`search.py` builds the FTS join for you and adds the two knobs that make a real hunt usable:

```bash
# Drop the injected standing-instruction messages, then rank by error context.
uv run --script ./search.py --term 'devcontainer' --harness dsh --exclude-injected --errors
# Only sessions with >= 3 real mentions.
uv run --script ./search.py --term '"devcontainer-cli"' --min-hits 3
```

- `--exclude-injected` drops messages the ingest `annotate` pass flagged as standing
  instructions, so hit counts reflect what a session actually *did*. On an index annotated
  before 0.14.0 it also drops short human replies (see "Schema facts that change
  answers").
- `--errors` adds `error_hits`, the number of matches that also carry a failure signal (`error`,
  `failed`, `permission denied`, `not found`, `exit code`, …), and sorts by it, so problem
  sessions float up. It reads the text of every match, which takes seconds for a common word.
- `--harness` / `--roles` narrow to a harness and/or role; `--min-hits` filters the tail.

### `excerpt.py` — bounded, durable per-session excerpts

When you have a matched set and need to read (or hand to a subagent) what each session
actually said, `excerpt.py` writes one capped file per session plus a `manifest.json`, into a
durable, non-repo work dir (default `<cache>/work/<run>/`):

```bash
uv run --script ./excerpt.py --term 'devcontainer' --harness dsh --run devcontainer-audit
# Explicit sessions, then read the messages AFTER the head window.
uv run --script ./excerpt.py --ids 18651,18761 --run devcontainer-audit
uv run --script ./excerpt.py --next 18651 --offset 30 --count 30
# After a --term run, repeat its --term and filters, or the offset counts other messages.
uv run --script ./excerpt.py --next 18651 --term 'devcontainer' --offset 30 --count 30
```

Each excerpt file has a header (session id, native id, title, project, started, matching
count, `truncated`), the first user message, a **head** sample and a **tail** sample
of the matching messages, and a `… [N messages omitted between head and tail]` marker when the
sample was truncated. The manifest records the query, caps, and per-session `truncated` /
`total_matches` so a follow-up agent knows when an excerpt is incomplete and can pull the next
chunk with `--next`. `--exclude-injected` and `--no-user` tune what goes in.

### `cluster.py` — group judged sessions by shared failure signature

After a batch of subagents returns one-line verdicts, `cluster.py` groups sessions that share a
failure signature (a rootless docker socket path, a `devcontainer.json` lifecycle command,
"permission denied", "not found", …) so a recurring theme surfaces as one group with its
session ids instead of being buried across verdict lines:

```bash
cat verdicts_*.txt | uv run --script ./cluster.py --min 2
```

Input is the verdict format (`<id>|VERDICT=…|SEVERITY=…|<summary>`) or a `<id><TAB><summary>`
TSV. `--min` sets the smallest cluster to report; `--json` emits the groups as data.

### `verdict.schema.json` — validated subagent verdicts

When fanning out excerpt readers, have each return JSON matching `./verdict.schema.json`
— `{session_id, verdict, severity, summary, evidence}` (validated, aggregatable) instead of
prose that has to be re-parsed. On Claude Code, pass the schema as the `schema` of a workflow
`agent()` call; on other harnesses, validate each child's reply against it. To cluster JSON
verdicts, convert them to the TSV form first:
`jq -r '"\(.session_id)\t\(.summary)"' verdicts.jsonl | uv run --script ./cluster.py --min 2`.

## Reading one message

When a count cannot settle a question, resolve a single message id from the search above and
read that one row:

```bash
uv run --script ./query.py "SELECT role, ts, text FROM messages WHERE id = ?" 12345 --width 2000
```

That is the sanctioned path for prose, one message at a time. To judge many flagged cases,
hand each excerpt to a separate subagent (Sonnet on Claude Code, `large-default` on any other harness) and collect verdicts, so the bulk of the text
never lands in the orchestrating context.

## Privacy invariants

- **Query results and anything derived from them never enter a git repo.** Counts may be
  summarized for the user; message text stays on device.
- The database is as sensitive as the raw transcripts it was built from.
- Read-only access only. Rebuilding or repairing the index is the ingest skill's job.
