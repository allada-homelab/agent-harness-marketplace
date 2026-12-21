---
name: capture
description: Save a durable, non-obvious finding to this repo's .wiki/ — or re-verify a stale concept — by briefing the cheap okf-wiki scribe agent in the background and printing a one-line receipt. Use unprompted before finishing any task that taught something grepping the code would not reveal, when a ⚠ concept your task relies on needs re-verifying, or when the user says "capture this", "remember this in the wiki" or "add to the wiki".
user-invocable: true
argument-hint: "[finding to capture, or: re-verify <id>]"
---

# capture

Arguments, if any: $ARGUMENTS (on some harnesses they arrive as text after this skill
instead). Read `../wiki/SKILL.md` first if you have not this session.
Let `<okf>` be the absolute path of `../wiki/okf.py`.

## 1. Decide (you, not the scribe)

You hold the context; the scribe does not. For each candidate finding apply the capture bar
from the wiki contract. Drop anything a grep would find. Several findings are several
concepts; one finding is one concept even if it touched many files.

Check whether an existing concept already covers it: grep `.wiki/index.md` for the
finding's key terms (the digest lists only some concepts), then run
`python3 <okf> new <type> <slug> --check`, which exits 3 with the near-duplicates and writes
nothing; never probe with plain `new`, which creates the file. Updating beats creating.

## 2. Brief

One block per concept, three to seven lines:

```
okf: <absolute path of ../wiki/okf.py>
root: <absolute path of the checkout the change lives in — your task's worktree or repo root>
mode: create | update <id> | re-verify <id>
type: gotcha
claim: <one sentence, the description to write>
why: <the evidence you saw, each claim tagged "observed:" (a command, log, commit or file you read this session) or "inferred:" (a guess at a cause)>
version: <for a third-party tool's gotcha: the version you observed it on>
anchor: <path> :: <symbol>   (or: none: <reason>)
triggers: {commands: [<command text>], paths: [<glob>]}   (optional: the call that should surface it)
```

One scribe brief may carry several concepts in sequence: `okf:` and `root:` once, then a
`mode`/`type`/`claim`/`why`/`anchor` block per concept, each written before the next.

Add `triggers:` when the next agent would hit this at a specific command or path and pay
for missing it there (the wiki contract's `triggers` rule).

Tag honestly: the scribe keeps an inferred cause out of a gotcha, so write one only after
you confirmed it (reproduce it, read the source), or leave the cause out. A number from one
sample or a short window, and a detail copied from another agent's brief or report, are
`inferred:` too. When a confirming measurement is already planned, capture after it.

`root` is not optional when you work in a worktree: without it the scribe writes into the
`.wiki/` of whatever checkout its own working directory is in, which can be the shared main
checkout another session is using. When linked worktrees are active (`git worktree list
--porcelain` shows more than one worktree), the scribe refuses a `root` that is the main
checkout (`git-dir` equals `git-common-dir`); in a normal single-checkout clone, passing the
repo root works directly.

## 3. Dispatch

Send each brief to `okf-wiki:scribe` in the background (see "Dispatching" in the wiki
contract). For several briefs run `python3 <okf> fanout` and keep at most that many scribes
in flight; give each a different concept so no two write the same file. Pass `--fanout N`
from the arguments through to `fanout` if the user gave one.

Follow the stall rule in `../wiki/SKILL.md` before interrupting or redoing any scribe.

## 4. Receipt

When a scribe returns, print its receipt line (`wiki: +gotcha/<id>`, `wiki: ~healed/<id>`,
`wiki: ✗ <id> — <reason>`). Never drop a failure silently. If you could not dispatch, do the
scribe's steps yourself and mark the receipt ` (inline)`.

## 5. Commit it with the work

Scribes write after you dispatch them, so a commit made before their receipts misses the
concept, and a `.wiki/` file mid-write is not yet valid. Never commit, revert or delete a
`.wiki/*` file while its scribe's receipt is outstanding — `python3 <okf> --root <root>
validate <id>` must pass first. Once every receipt is in, commit `.wiki/` in `<root>`, in the
commit that carries the change that taught it or on this branch right after, so the knowledge
ships in the same PR. A capture with no work branch to ride on (the work already merged)
goes up as its own PR, one per session rather than one per concept. Title it like the repo's
recent merged PRs (`gh pr list --state merged --limit 5 --json title`), as an imperative
lowercase subject such as `docs(wiki): add 3 concepts`: many repos lint PR titles, and a lint
failure blocks the merge. `pr-flow open` needs `Verified by:` and `Live:` lines in its body:
such as `Verified by: okf.py validate (ok)` and `Live: n/a — wiki only`. Either way, stage the
`.wiki/index.md` that `stamp` (or `index`) regenerates, or the index
drifts from the concept. When the user's instructions standing-approve wiki-only PRs, do not
watch it yourself or wait for a per-PR yes: once `pr-flow open` prints the URL, hand it to
`okf-wiki:lander` in the background (see "Dispatching" in the wiki contract) and go on with
your work. Its brief is three lines:

```
root: <absolute path of the PR's worktree>
pr: <full PR URL>
watch: pr-flow -C <root> watch --merge-if-only .wiki/
```

Claude Code, pi and dsh all put enabled module `bin/` commands on `PATH`; fall back to running
the pr-flow skill's `pr-flow.py` with `python3` only if `pr-flow` is not on `PATH`. On `pi`
(where background subagents run synchronously with a timeout), avoid dispatching a 1-hour
blocking `lander` child — run the `pr-flow` watch command directly or skip background `lander`.
One lander per PR. Until it returns, do not push to that
branch or remove its worktree. Print its receipt (`wiki-pr: merged <url>`); on any other
verdict, fix or report it as pr-flow says, and dispatch a new lander after each push.
Never `rm` or otherwise delete a concept file in a shared checkout (the
main checkout while you work in a worktree): another session's scribe may be writing it. To
drop a concept of your own, remove it on your branch after its receipt.
