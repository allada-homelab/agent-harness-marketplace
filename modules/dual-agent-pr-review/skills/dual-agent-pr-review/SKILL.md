---
name: dual-agent-pr-review
description: Review a GitHub PR with two independent CLI reviewers (Claude Code and Codex, Claude Sonnet or Antigravity) in parallel, then reconcile their findings into one evidence-backed consensus set.
argument-hint: "<PR url or number> [— review instructions] [claude:<model>/<effort>] [codex:<model>/<effort> | sonnet | agy:<model>] [force] [no-post]"
allowed-tools: Read, Grep, Glob, Bash, Write, Edit, WebFetch
user-invocable: true
harness: [claude]
---

# /dual-agent-pr-review

Run the dual-agent review over `$ARGUMENTS`.

Two reviewers with different blind spots read the same diff independently, then argue
what should be fixed before the merge to a verdict. What survives is the deliverable. The value is in
the **disagreements**, not the overlap: findings both agents report are usually the
obvious ones, while findings only one reports are half the best catches of the run and
half confident nonsense. The rounds, and your own read of the code, tell you which.

## Read the workflow first

The full procedure — every step, the exact commands, the docket rules for each
reconciliation round, and the failure modes — lives in:

**`${CLAUDE_SKILL_DIR}/WORKFLOW.md`**

Read that file now and follow it. Do not work from memory of it; it is the
authority on the run, and its brief templates and schemas sit beside it under
`${CLAUDE_SKILL_DIR}/`.

## Parsing `$ARGUMENTS`

- The PR is a full URL or a bare number. If no PR is given, ask for one — everything
  else has a defensible default, this does not.
- Everything after an em/en dash or `--` is the user's review instruction. Pass it
  through **verbatim** as `--task`; it shapes both reviews identically.
- `prepare` picks the second reviewer (the peer): Codex for the first review of a PR of 300
  or more changed lines while the account's live limit has room, else Claude Sonnet.
  `$DUAL_REVIEW_PEER`, or the user's own `codex:…`, `sonnet` or `agy:…`, wins over that
  rule (`--peer`). To spare its limit, Codex runs only round 1 and, in round 3, the defence
  of its own blocking findings; Sonnet takes its other rounds, and round 1 when the account
  turns out to be empty. `prepare` and `status` print who ran and why: say it in the
  report. Sonnet is a second Claude model, not a second model family, so agreement with it
  is weaker evidence: say that too.
- `claude:<model>/<effort>`, `codex:<model>/<effort>` and `agy:<model>` set each reviewer
  independently, e.g. `claude:opus/high codex:gpt-6.2-sol/high`. Either half may be omitted
  (`codex:/high`). Defaults: `claude-opus-5-6`/`medium`, codex `gpt-6.2-sol`/`medium`,
  sonnet `claude-sonnet-5-6`/`high`, agy `gemini-4-neon-medium`.
- If no models or effort are named, use the defaults and say which you used — do not
  ask.
- "Re-review" needs no flag: `prepare` finds the PR's newest finished run by itself, and
  both reviewers run again. For a commit that already has a finished review it exits 3 and
  prints the old ledger: show that and say so. If its draft was never posted, offer to post it
  from that run folder (Step 8), and if only one reviewer ran, offer `--force`; else stop.
  `--force` reviews it again, when the user asks for that ("force", "review it anyway").
- A path to a sibling repository the PR depends on goes to `--context-repo`.
- `no-post` (or "don't post", "just show me") posts nothing to GitHub at all; the run
  then ends with the draft shown here. Only the user's own words turn posting off: a
  caller running this skill on the user's behalf, such as an orchestrator or a batch of
  reviews, never adds `no-post` itself. Posting the pending review needs no
  confirmation, because publishing it stays the user's.

## Non-negotiables

- **You are the judge, not a third reviewer.** Orchestrate, pair, and verify. Adding
  your own findings to the pool corrupts the comparison. If you spot something both
  reviewers missed, keep it out of the Venn and report it separately, labelled as
  yours.
- **Do not favor the Claude reviewer.** When the two disagree, open the code and
  decide from the code.
- **An external-behaviour claim blocks only when CONFIRMED.** Reviewers tag every
  claim about a library, framework, API, CLI or another module
  `CONFIRMED (<cite>)` or `INFERRED`; a finding resting on an INFERRED or
  untagged claim is listed as non-blocking "needs check", never as blocking.
- **No finding reaches the user unverified.** Open the cited `file:line` for every
  survivor yourself. A reviewer's CONFIRM is a hypothesis, not proof.
- **A reviewer that opened no file read no code.** The script rejects those rounds, on
  either side. Never use the output anyway because it looks plausible, and never
  hand-write or edit a `.status` file.
- **Both reviews run in the background** (`run_in_background: true`) — a round usually
  takes 1–6 minutes, and a large PR longer than a foreground timeout.
- **No verdict before both sides have spoken.** Never present "the PR is clean" or "safe
  to merge" from one reviewer while the other is pending or failed.
- **Severity disputes are not yours to settle alone.** A split the rounds did not
  resolve is presented as Unresolved, never quietly downgraded to non-blocking: every
  real blocker this workflow lost was lost that way.
- **Stay independent of the code under review.** If you wrote commits on this PR in this
  session, say so up front. Apply no fix until reconciliation has finished, and then only
  findings whose outcome is decided.
- **Never relabel a finding as "intended" or "a design choice"** unless the user said so.
  Carry it forward as open.
- **Broken is blocking, wherever it breaks.** If merging leaves something a user or
  caller will hit that does not work — the PR's own feature or anything else it
  touches — it is blocking, whatever both reviewers labelled it. Use common sense
  about what a user sees, not which line would change. Judge it with the PRs it
  depends on already merged and deployed: ordering is the author's.
- **Finish the dual review.** When the peer fails, give the fix and re-run that side
  with `run --only <peer>`; never recommend dropping the peer first, never adjudicate its
  side yourself, never hand-edit run files. A single-reviewer result happens only
  when the user chooses it, and is labelled so.
- **Someone else's PR always gets a pending (draft) review** (Step 8), published
  only when the user submits it; nothing is posted with `no-post`. A clean run still
  posts one: no inline comments, a body that starts `LGTM. Dual review found no
  issues.` The user's own PR gets a fix list, and a clean run there posts nothing. Every Blocking, Non-blocking and Unresolved finding is its own
  inline comment starting `[AI-Review]`, then a severity · category label (e.g.
  `[AI-Review] **[Non-blocking · documentation]**`). Nits, not-worth-raising and author-deferred findings, and ones
  an existing thread already covers are not posted — the user sees them, and
  `final.md` records why.
- **True is not enough.** A finding must also be worth the author's time: nothing
  that exists today triggering it, unmeasured performance (a full scan inside a loop is
  not that), and comment or layout trivia are not worth raising (Step 6, Step 7). This never lowers a blocking
  finding — that stays a severity dispute.
