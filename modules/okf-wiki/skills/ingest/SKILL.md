---
name: ingest
description: Bootstrap or grow .wiki/ from fix commits, PRs, docs and OKF or llm-wiki bundles via explorer agents. Use when the wiki is empty, the digest says "run ingest", or asked to "seed", "bootstrap", "ingest" or "migrate" one.
user-invocable: true
argument-hint: "[--fanout N] [--max N] [--since <date>] [<existing bundle dir to migrate>]"
---

# ingest

Arguments, if any: $ARGUMENTS (on some harnesses they arrive as text after this skill
instead). Read `../wiki/SKILL.md` and `../capture/SKILL.md` first. Let `<okf>` be the absolute path of `../wiki/okf.py`.

First run `git status --short` in the repository and keep its output. In your final report,
call a change "pre-existing" only if it appears in that output; anything else your run made.

## 1. Migrate existing bundles first

If the arguments name a directory, or the repo has an `llm-wiki/` or other OKF bundle:

1. `python3 <okf> migrate <dir> --dry-run` and show the user the summary line.
2. On a yes, run it without `--dry-run`. Report every `NEEDS REVIEW` and `SKIPPED` line: a
   NEEDS REVIEW concept has a type the closed set lacks, so pick one of the six and edit it;
   a SKIPPED one has frontmatter outside the supported YAML subset, so fix the source file
   and migrate again.

## 2. Slice the history

Build independent slices, each small enough for one explorer:

- fix, revert and hotfix commits: `git log --format='%h %ad %s' --date=short -i
  --grep='fix\|revert\|hotfix\|workaround'` (plus `--since` if given), split into date
  windows of about 40 commits;
- merged PR descriptions, when `gh` works: `gh pr list --state merged --limit 200 --json
  number,title,body,url`, split by 40;
- `docs/` and runbook files that hold warnings or gotchas, split by directory. Skip
  `CLAUDE.md`, `AGENTS.md` and other always-loaded files: capture bar rule 4. A doc already
  states what it says, so from docs propose only a cross-cutting fact the doc's own reader
  would miss, never a restatement (capture bar rule 1).

## 3. Fan out

`python3 <okf> fanout [--fanout N]` gives the width. Dispatch one `okf-wiki:explorer` per
slice, at most that many in flight, each with: `okf: <okf>`, a time budget under the harness's
per-agent limit (pi kills a child at 10 minutes), the slice (the exact command or file list),
and the current concept ids from `.wiki/index.md` so it proposes updates instead of duplicates.

Follow the stall rule in `../wiki/SKILL.md` for explorers and scribes alike.

## 4. Land

Explorers return proposed briefs. Discard every brief without a `dupcheck:` line, or whose
`dupcheck:` names a file that states the claim, or whose dupcheck is not an `okf.py dupcheck --anchor`
run. Merge duplicates across explorers: two briefs that cite the same commit for the same fact
become one concept, never two that restate each other, apply the capture bar
yourself, and drop anything weak; fewer strong concepts beat many thin ones. Keep at most
`--max N` (default 15), strongest first: a flood of thin concepts crowds useful concepts out
of the session digest's budget. Show the user the list (type, id, one-line claim) and land it on a
yes, dropping any they strike. Hand the survivors to scribes exactly as the capture skill does (one concept per scribe, at most the
fan-out width in flight), adding the `root:` line to each scribe brief, and follow its
commit rules: commit in `<root>` only after every receipt, and never
create stubs yourself or delete a concept file in a shared checkout.

Before that commit, have the written concepts verified by fresh agents that did not draft
them, about ten concepts each. Dispatch them as `okf-wiki:explorer`: it is read-only but has
Bash for `git show` and `gh pr view`, which `okf-wiki:auditor` lacks. Each one opens every cited source and the files named in the
concept, checks each claim against them, and checks `docs/`, skills and comments for a
duplicate. It returns KEEP, FIX or DROP per concept with evidence. Not running as Claude?
Give each verifier the absolute path of `../wiki/open-models.md` and tell it to apply its Rule 7. Apply the fixes and drops,
then commit. Title the PR like the repo's recent merged PRs (`gh pr list --state merged --limit 5
--json title`), as an imperative lowercase subject such as `docs(wiki): add 3 concepts from
history`: many repos lint PR titles, and a lint failure blocks the merge. `validate` and passing anchors do not show that a claim is true.

Finish with one summary
receipt, `wiki: +<n> concepts (ingest)`, followed by the per-concept receipt lines.
