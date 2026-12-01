# agent-transcripts

Export Claude Code, pi and dsh transcripts into one on-device cache and index them in a
derived sqlite database. Eleven portable skills: `transcript-export-claude`,
`transcript-export-pi` and `transcript-export-dsh` each do a read-only, incremental export
of one harness's raw session files (host directories plus dev-container docker volumes for
claude and dsh) into a cache root outside any git worktree, `transcript-ingest` builds
the derived sqlite index over everything exported, `transcript-query` reads it to answer
questions about tool use, sessions and activity across harnesses, `transcript-sweep`
scans it for sessions worth a closer look, `transcript-review` judges those sessions one
at a time, `transcript-analyze` reads one whole session and writes an analysis of it,
`transcript-mine` runs analyze's fan-out read over the last N days in one command,
`transcript-deep` analyzes every session in depth, newest first, one reader per session,
`transcript-learn` turns what sessions taught into changes to each repo's agent knowledge,
and the optional `transcript-decide` labels turns and sessions with a decision model.
The raw files are
canonical; the database is rebuildable and safe to delete. The three export skills call the
one script that ships beside the ingest skill.

Because the index holds the user's whole chat history, `transcript-query` is built around
aggregates: its helper caps every cell and every result set, so answering a question does not
empty transcript prose into the context asking it.
Its cost recipes rank sessions, models, subagent types and tools by cache-weighted token
units, and charge each tool result for every later API call that reads it again.

The query skill ships four scripts. `query.py` runs one arbitrary capped SELECT. `search.py`
answers "which sessions talk about X" and adds two knobs for a real hunt: `--exclude-injected`
drops the standing instructions the ingest `annotate` pass flags as `injected`, and `--errors`
ranks by matches that also carry a failure signal. `excerpt.py` writes bounded per-session
excerpts (head/tail sampling, truncation flags, a `manifest.json`) into a durable, non-repo
work dir, with `--next` to pull the messages after the head window. `cluster.py` groups judged
sessions by shared failure signature, and `verdict.schema.json` validates a fan-out of excerpt
readers. The ingest `annotate` pass marks a message `injected` when it is a `system` message or
a non-`tool_result` message repeated across several sessions — the standing-instruction
signature — so those scripts can filter it out. A user row under 200 characters is never
marked, so a short reply the human typed in many sessions ("yes", "commit and push") stays
visible; still, never use the flag to decide whether the human said something.

## The sweep

`transcript-sweep` is the deterministic first pass between indexing and analysis: one
ordered scan of the index flags tool errors, error streaks, retries of a failed call,
duplicate calls, shell one-liners a dedicated tool covers, and oversized results or
sessions, then records the flags in `findings.db` (and JSONL only with `--out`). Only the
script reads transcripts — the model reads a counts summary and reports where it landed — so
a small local model can run it. Judging the flags is `transcript-review`'s job.

## The review

`transcript-review` is the semantic second pass: the sweep sees what SQL can count, this
skill sees what only reading can find — a failing approach retried unchanged, a tool used
against its contract, the user having to interrupt, work claimed done with nothing in the
session showing it. Its script does everything mechanical. `queue` picks candidates (sessions
the sweep flagged heavily, sessions whose last turn is the user's, sessions holding a short
correction, plus a seeded random sample as a control), `view` renders exactly one session
capped to a character budget with every injected harness block — system reminders, task
notifications, hook output, runtime-context snapshots — replaced by a `[stripped: …]` marker
and every line labelled with its message ord, and `record` validates the verdict: all
thirteen rubric categories answered, and every `present` finding carrying an ord and a quote
that really occurs in that message. A quote a model invented is rejected, so a small local
model reading one view at a time can do the judging. The session's final report — the last
assistant text and a subagent's `SubagentHandback` arguments — is shown in full and never
elided, and `grep` searches one whole session, elided messages included, so a claim is checked
against its evidence rather than against what fit the budget. `rollup` counts what
accumulated, by category, tool, project or week.

## The analysis

`transcript-analyze` reads a whole session instead of a budgeted view of it, for the
questions a rubric cannot answer: what the session set out to do, where it turned, why it
ended the way it did, and what to change. Tool results are 53–75% of a session's
characters, so `read` hides them, showing each as its size, except a short result, a failed
result's first 160 characters and a subagent's report. It caps call arguments at 200 characters and
splits the rest into pages of about 30,000 characters, preferring to break at a user turn.
`expand` shows any hidden text on demand. `record-analysis` refuses an analysis unless the
run logged a read of every page and every cited quote occurs in its message. `themes`
groups recorded analyses by outcome, problem category and label, and recommendation
target. Its commands live in `transcript-review`'s script, which they share code with. A
session longer than four pages is split across child agents.

The same skill reads weeks of sessions through a fan-out. `corpus.py sizes` splits each
session's characters into human turns, assistant prose, system rows and tool traffic.
`corpus.py plan` picks three strata (the sessions where the human typed most, a seeded
random control, and whole scripted runs found by their shared template opening), renders
each with `review.py read --all`, and packs them into reader-sized batches in the cache's
work dir. That view re-creates one session as a single file: every human turn, assistant prose, one line per
tool call, results hidden behind short hints, system rows by kind (a skill body as one
line, a compaction as a marked boundary with what the agent was doing, a background
subagent's report shown and linked to its session), and, for sessions too large to read
whole, an outline that folds scripted loops. `review.py expand` shows the full text behind
any line, including a tool call's arguments. `corpus.py anchors` lists the moments to start
a deep read from (corrections, interrupts, "tests pass" claims, and each push or merge with
the human turn before it), `corpus.py thread <PR|ticket|branch>` follows one piece of work
across sessions, and `review.py read --around <ord>` opens one moment in context. The skill ships the reader and synthesis
briefs the fan-out uses, and a table of which setup answers which question.
`/transcript-mine 7` runs the whole fan-out over the last seven days with these defaults:
refresh the index, plan, read, synthesize, verify, and report, asking before
`transcript-learn` lands anything.

## The deep run

`transcript-deep` reads the whole history, not a sample: one reader agent per main session,
newest last activity first, up to `--fanout` (default 10) at once. Each reader runs
`transcript-analyze`'s page loop on its session, may hand the session's subagent transcripts
and long page ranges to up to `--sub-fanout` (default 5) children, records its analysis
under one run id and writes a markdown file per transcript into the run's work dir.
`corpus.py deep-plan` writes the queue once (sessions with at least two human turns and one
assistant message, leaving out any active in the last hour), `deep-next` claims the next
sessions, and `deep-status` counts what is done, where done means the session's markdown file
exists, so a stopped run resumes where it left off. `review.py themes --run-id` rolls the run
up at the end.

## The learning pass

`transcript-learn` closes the loop: the other passes say what went wrong, this one makes the
next session in that repo go right. It mines sessions that hold a lesson signal — a review
finding a repo could have prevented, a short user correction, an analysis's
recommendations — one at a time, and records each lesson with its repo, its home (`wiki`,
`skill`, `hook` or `rule`, the narrowest that fits), a label and verbatim evidence.
`learn-queue` works out a session's repo from the paths it touched rather than its working
directory, which is often a parent directory, a scratch directory or a dev container path;
a worktree path counts for its main checkout and `--map` rewrites a container prefix.
`lessons` groups lessons by repo and label, so the number of sessions behind a lesson is
its evidence. Applying is one agent per repo: it re-checks each lesson against the default
branch, writes the ones that still hold, opens one pull request with lesson statements only
— never transcript text — and records the outcome with `lesson-status`, so a lesson is
never applied twice. Its commands live in `transcript-review`'s script.

## The decision labels

`transcript-decide` is optional: it runs only when `DECISION_URL` points at a gateway serving
a decision model (`decision-default`), and nothing else here depends on it. It asks fixed
batteries of yes/no and choice questions — one state per human turn, one per session's
first request and final report — and stores the raw probabilities. States never include tool
results and are capped, so none comes near the model's token limit. `calibrate` scores a
battery's signals against the review's labels, because a decision model is only reliable on
questions the text answers outright; its answers rank and label sessions, never exclude them.

All four passes write `findings.db`, a small sqlite database beside the index in the cache root,
keyed by `(harness, native_id)` so findings survive rebuilding the index. Like the index it
is derived from private transcripts and never enters a git repo.

## Install

- Claude Code: `/plugin marketplace add allada-homelab/agent-harness-marketplace` then
  `/plugin install agent-transcripts@agent-harness-marketplace`
- pi: the whole repo installs as one package
  (`pi install git:github.com/allada-homelab/agent-harness-marketplace`); narrow with
  `settings.packages`
- dsh: `dsh plugin --profile <p> add "github:allada-homelab/agent-harness-marketplace#v0.1.0&path:/modules/agent-transcripts"`

Tests: `uv run --with pytest --with zstandard --python 3.12 pytest -q modules/agent-transcripts/test`.
