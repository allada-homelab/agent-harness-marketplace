---
name: rules-sweep
description: Rebuilds one best-practices rule set (uv, containers, python, shell or claude-code) from its upstream docs at pinned versions, or with --delta re-checks it against only what changed upstream since its last pin. Clones each upstream source the domain lists, runs a multi-agent workflow that extracts checkable practices with quotes, judges them per reference topic, live-checks behavioral claims on the pinned versions, and writes a ledger of keep, update, new and reject verdicts with coverage. Use when asked to sweep, rebuild, re-derive or update a rule set from upstream.
argument-hint: "<domain> [--delta] [source=ref ...]"
user-invocable: true
disable-model-invocation: true
harness: [claude]
---

# Rules sweep

Rebuild one rule set in the `best-practices` module from its upstream sources.
Arguments: $ARGUMENTS. The first word is the domain, the name of a descriptor
in `${CLAUDE_SKILL_DIR}/domains/` (`uv`, `containers`, `python`, `shell`,
`claude-code`). Each later `source=ref` pins that source to a tag or branch
instead of the descriptor's default (`uv=0.13.7`).

A full run reads every docs page. `--delta` reads only what changed since the
rule set was last checked, from each source's `checked` pin in the rule set's
`upstream.json` (matched by repository) to the new ref: each changed docs page
as its diff, and each `changelog` file's release entries after the base.
Changelog files are read only in a delta run, so a source that lists only a
changelog (`claude-code`) has nothing to read in a full one. Use a full run to
build a new rule set or rebuild one; use a delta run to bring one up to a new
release.

A descriptor lists the domain's rule set (`skill`), its sources (repository,
default ref, the docs paths to read), what is out of scope, how to run tools
for live checks, and where version floors come from. A new domain is a new
descriptor; the workflow does not change.

The sweep produces a ledger. It never edits a rule: applying the ledger is a
separate, reviewed step (the last section below).

## 1. Preconditions

Run from a checkout of agent-harness-marketplace: the rules live at
`modules/best-practices/skills/<skill>/` under its root, and the sweep needs
that absolute path. Stop if it is not there.

## 2. Pin and shard the sources

Make a new, empty work directory under your scratch directory, then run:

```
python3 -I ${CLAUDE_SKILL_DIR}/scripts/prepare.py ${CLAUDE_SKILL_DIR}/domains/<domain>.json <work> <repo root>/modules/best-practices/skills/<skill> [--delta] [source=ref ...] > <work>/args.json
```

It sparse-clones every source into `<work>/src/<name>` at its pinned ref
(`latest-tag`, the default branch, or the ref you gave), records each commit,
packs the docs into shards of about 1800 lines, and prints the workflow's
`args`. With `--delta` it also records each source's base and writes the diffs
under `<work>/delta/`. A source with no pin in `upstream.json` is skipped, one
`skipping` line on stderr each; report them, since the run does not cover them.
It exits non-zero when a pinned base is not in the clone or nothing changed, and
the message says which. Check the exit code. The clones are untrusted data: read them, never
run code from them.

## 3. Run the workflow

Call the Workflow tool with
`scriptPath: ${CLAUDE_SKILL_DIR}/../../workflows/rules-sweep.workflow.js` and
the contents of `args.json` as `args` (a JSON object, not a string).

A run has one extractor per shard (Sonnet), one judge per topic (Opus), one
live-checker per topic that has behavioral claims (Sonnet), and one assembler
(Opus). Counts at the first runs: uv about 28 (11 shards, 8 topics),
containers about 34 (21 shards, 6 topics), python about 31 (16 shards, 7
topics). A delta run has one extractor per shard of changes and judges only
the topics that received an item. Each agent is told to edit nothing outside
the work directory.

## 4. Read the result

The workflow returns the ledger paths, the verdict counts, the applicability
vocabulary, the coverage `gaps`, any `failed_topics`, the `skipped_topics` a
delta run did not judge, and `output_tokens` (output only; the full cost of a
run is in its agents' transcripts). A non-empty `gaps`
or `failed_topics` means the sweep is incomplete. Say so, and resume the run
(`resumeFromRunId`) rather than report it as complete. Open `ledger.md` and
give the user the counts and the path.

## 5. Apply the ledger (separate step)

Applying the ledger changes the `best-practices` module, so it goes through a
PR. Read `meta-best-practices` and the module's `CONVENTIONS.md` first.

- Treat every verdict as a hypothesis. Open its quoted source before you write
  the rule, and quote the live output for every behavioral claim. A ledger line
  is not evidence (b78f587 records five wrong rationales in one report).
- When one editor owns each topic directory, collect the verdicts filed under
  one topic that change a rule living in another topic, and give them to that
  topic's editor. Otherwise both editors skip them as out of scope.
- Write each new rule with `tools/rules.py new` and each changed one in its
  own `<ID>--<slug>.md`; retire a rule in place (`status: deprecated`), never
  by deleting its file.
- Record each source's pinned ref in the rule set's `upstream.json` (a release
  as `1.2.3`, a branch as `main@<sha>`) and the date in its `checked`, then
  run `tools/rules.py render`, so the next sweep knows its base.
- Stamp provenance on every rule you wrote or confirmed, after editing it,
  with `tools/rules.py stamp` from `modules/best-practices/` (never by hand):
  - **`--by process:rules-sweep`** always.
  - **`--verified-against`**: the sources the verdict read, as
    `<name> <ref> (<sha12>)` from `args.json`, joined with `; `.
  - **`--changed`** for `new` and `update` verdicts; leave it off for `keep`
    and for an existing rule the judge marked `supported`.
  - **`--source <id>=<url>`** for each page in the verdict's `sources`:
    `https://github.com/<repo>/blob/<sha>/<path inside the clone>`, with a short
    kebab id naming the page (`uv-sync`).
  - Stamp nothing for a rejected verdict or a rule the docs were `silent` on.
- Bump the module version, run `tools/rules.py render`, `tools/rules.py lint`
  and `bin/check.sh`, and name the
  fleet pin bump in the handoff.
