# agent-transcripts

Export Claude Code, pi and dsh transcripts into one on-device cache and index them in a
derived sqlite database. Eight portable skills: `transcript-ingest` does a read-only,
incremental export of every harness's raw session files (host directories plus
dev-container docker volumes for claude and dsh) into a cache root outside any git worktree
and builds the derived sqlite index over them (`transcripts.py refresh` does both),
`transcript-query` reads it to answer
questions about tool use, sessions and activity across harnesses, `transcript-sweep`
scans it for sessions worth a closer look, `transcript-review` judges those sessions one
at a time, `transcript-analyze` reads one whole session and writes an analysis of it,
`transcript-mine` reads every session that was not read before, once, newest first, and
reports what to change,
`transcript-learn` turns what sessions taught into changes to each repo's agent knowledge,
and the optional `transcript-decide` labels turns and sessions with a decision model.
The raw files are
canonical; the database is rebuildable and safe to delete.

Because the index holds the user's whole chat history, `transcript-query` is built around
aggregates: its helper caps every cell and every result set, so answering a question does not
empty transcript prose into the context asking it.
Its cost recipes rank sessions, models, subagent types and tools in dollars at list
price (a model without a known price shows as unknown), and charge each tool result for every later API call that reads it again.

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
correction, plus a seeded random sample as a control, and never a session a script
started), `view` renders exactly one session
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

`transcript-analyze` reads a whole session instead of a budgeted view of it, for the questions
a rubric cannot answer: what the session set out to do, where it turned, why it ended the way
it did, and what to change. Tool results are 53–75% of a session's characters, so `read` hides
them. A call and its result share one line: what the call did in up to 160 characters (a
brief, or a follow-up to a worker, in up to 1,500), then the result's size, or its text when it
is short, a subagent's report, the user's answer to a question, or both ends of a failure. An
error or hook message seen before points back at the first. The text is split into pages of
about 26,000 characters, preferring to break at a user turn. `expand` shows the hidden text behind one or more
messages on demand. A session longer than four
pages, and the session's subagent transcripts, are split across child agents. `read --index`
lists each worker a session dispatched, under the agent that really dispatched it, with its
role and how closely to read it: one that built, fixed or tested something is analyzed in
full, one that researched or reviewed is judged from its brief and report, and a repeated
routine is folded into one line. The analysis records each issue with a severity, each
optimization and each recommendation with where its fix goes. `record-analysis` refuses an
analysis unless the run logged a read of every page and every cited quote occurs in its
message; `findings.db` is the only output. A session that already has an analysis is not read
again unless `--re-analyze` is given: `analyzed` says when and in which run it was analyzed.
`render` prints one recorded analysis as a report, with a line for each of its subagent
transcripts, and `themes` groups a run's analyses by outcome, problem category and label, and
recommendation target, counting a subagent transcript toward its main session and a continued
session toward the one it continues; `labels` lists the recorded labels so a reader reuses
one. Its commands live in `transcript-review`'s script, which they share code with.

`corpus.py` finds where to start a read across sessions. `sizes` splits each session's
characters into human turns, assistant prose, system rows and tool traffic, `anchors` lists
the moments to start a deep read from (corrections, interrupts, "tests pass" claims, and
each push or merge with the human turn before it), `thread <PR|ticket|branch>` follows one
piece of work across sessions, and `review.py read --around <ord>` opens one moment in
context.

## The mining run

`transcript-mine` reads every main session of a window of history (the last 30 days by
default; `/transcript-mine 14`, or `all`) that no recorded analysis covers yet. Its `mine.py`
is one command: it refreshes the index, prints the amount, the cost and who pays, has
Sonnet read the sessions through `claude -p`, one call after another, up to a dollar limit,
and writes a report. For that, code counts each failed call and hook message that came back in
three sessions or more, one Opus call proposes changes from that table and the recorded
findings, and code keeps what cites an existing finding and takes the counts, sessions and
dates from the index. A list of known problems (`--known`) keeps what is already fixed out.
Neither model gets tools, MCP servers, plugins or settings, and neither leaves a session behind;
hooks that an administrator forces on the machine still load.
Each analysis stores the ids of the messages it covers (`session_analyses.read_after` and
`read_to`), so a stopped run goes on where it stopped, and a session that went on later gives
only its new messages; reports join the parts. The skill has the options and the stop rules.

Where there is no `claude` command, the skill dispatches one reader agent per session instead,
over the last seven days, up to `--fanout` (default 10) at once, each with up to
`--sub-fanout` (default 5) children. `corpus.py mine-plan` queues the run once in `findings.db` (sessions
with at least two human turns and one assistant message, none active in the last hour, and
none already analyzed in any run unless it was active again after its analysis or
`--re-analyze` is given; sessions the sweep or review flagged go first),
`mine-next --brief` claims the next sessions and prints each reader's filled brief (with
the session's flags and the ords to start from, and an outline reading mode for a session
too long to read whole), and `mine-status` counts what is done, where done means the run
recorded an analysis of the session, so a stopped run resumes where it left off. Readers
treat each worker as `read --index` marks it, and reply in one line.
There, at the end, `themes` rolls the run up and one synthesizer clusters the recorded
analyses into recurring problems with fixes, asking before `transcript-learn` lands
anything.

## The learning pass

`transcript-learn` closes the loop: the other passes say what went wrong, this one makes the
next session in that repo go right. It mines sessions that hold a lesson signal — a review
finding a repo could have prevented, a short user correction, an analysis's
recommendations — one at a time, and records each lesson with its repo, its home (`wiki`,
`skill`, `hook`, `rule` or `tool`, the narrowest that fits), a label and verbatim evidence.
`learn-queue` works out a session's repo from the paths it touched rather than its working
directory, which is often a parent directory, a scratch directory or a dev container path;
a worktree path counts for its main checkout and `--map` rewrites a container prefix.
`lessons` groups lessons by repo and label, so the number of sessions behind a lesson is
its evidence. Applying is one agent per repo: it re-checks each lesson against the default
branch, writes the ones that still hold, opens one pull request with lesson statements only
— never transcript text — and records the outcome with `lesson-status`, so a lesson is not
applied again unless it comes back: `lessons --repeated` lists those a later session still
showed, which need a stronger home. Its commands live in `transcript-review`'s script.

## The decision labels

`transcript-decide` is optional: it runs only when `DECISION_URL` points at a gateway serving
a decision model (`decision-default`), and nothing else here depends on it. `run` sends
excerpts of your sessions to that gateway, so without `--yes` it sends nothing and only says
how many would go to which host. It asks fixed
batteries of yes/no and choice questions — one state per human turn, one per session's
first request and final report — and stores the raw probabilities. States never include tool
results and are capped, so none comes near the model's token limit. `calibrate` scores a
battery's signals against the review's labels, because a decision model is only reliable on
questions the text answers outright; its answers rank and label sessions, never exclude them.

The sweep, the review, the analysis, the learning pass and the decision labels all write
`findings.db`, a small sqlite database beside the index in the cache root,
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
