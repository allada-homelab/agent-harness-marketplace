# dual-agent-pr-review

Review a GitHub PR with Claude Code and a second reviewer in parallel, then reconcile their findings
into one consensus set. Ships the `dual-agent-pr-review` skill (`/dual-agent-pr-review` on Claude Code):
runs two independent CLI reviewers over the same PR snapshot, builds a Venn of agreed / claude-only
/ peer-only findings, lets the two argue every finding one of them would fix before the merge, and verifies every
survivor against the code before reporting.

The second reviewer is Codex for the first review of a PR of 300 or more changed lines, while the
Codex account's limit has room (read live, without a model call), and Claude Sonnet otherwise.
`--peer codex|sonnet|agy` or `DUAL_REVIEW_PEER` names one instead (`agy` is Antigravity). A commit
that already has a finished review is not reviewed again unless you force it.

Beside the diff, the reviewers get what they cannot look up without a network: the PR's failing
checks with the end of their logs, the installed version of each library beside the one the PR
locks, and a few questions picked from the diff (a removed test, a changed query, a new route or
tool, a new code file).

A PR of more than 1,500 changed lines that a person wrote (lock files and generated code do not count)
is too big for one reading. Up to four pairs of reviewers share it by area, one more pair reads only the
borders between the areas, and the review names every file nobody opened. Codex takes part only when its
limit has room for all of them.

`start --stack` reviews the PRs that one is stacked on too, from the bottom up. The reviewers of a PR see the
open PRs above it, so a defect that one of them repairs is marked as such. Up to three PRs of the owner's
other repositories that the text names are checked out at their own commits, except for a PR from a fork.

## The `dual-review` command

The module puts one command on `PATH`. It runs everything that needs no judgment and stops where the
judging agent has to decide; what is open is read from the run folder, so another session can go on
with a review.

| Command | What it does |
|---|---|
| `dual-review start <PR> [--stack]` | snapshots the PR, runs both reviewers, prints what to judge |
| `dual-review next <run>` | goes on up to the next judgment: later rounds, a side that failed |
| `dual-review finish <run>` | checks the decisions, writes the ledger, leaves a pending draft on someone else's PR |
| `dual-review drafts` | lists every draft you have not sent yet: age, what it recommends, whether the author pushed since or the PR is over |
| `dual-review submit <link> approve\|comment\|changes` | sends one draft, on your word for that PR; the link is the draft's own |
| `dual-review show <run> [id]` | prints the findings, what was argued, and the open step |
| `dual-review runs [--open]` | lists the runs, or the unfinished ones of the last 14 days |

The agent writes two small files into the run folder: `pairs.json` (which findings are the same)
and `decisions.json` (what becomes of each). A blocker the reviewers did not settle can only become
an open question, a "needs check" on an outside claim nobody confirmed, or one the author deferred:
`finish` refuses the rest. It posts nothing when the PR is closed or already approved by the user, and
it never publishes a review.

GitHub keeps one draft per person and PR. `finish` replaces yours when it still has this tool's words,
after both texts are saved in the run folder; one you wrote or edited stays, and you are asked. Only
`submit` publishes: one draft and one word per call. It refuses when another draft has taken its place,
when the PR is over, and when its change is no longer the reviewed one. It prints what becomes public,
and records it in the run folder.

Requires the `claude`, `gh`, `jq` and `python3` CLIs on `PATH`, plus `codex` or `agy` when that is the second reviewer.

This module is claude-only.

## Install

- Claude Code: `/plugin marketplace add allada-homelab/agent-harness-marketplace` then
  `/plugin install dual-agent-pr-review@agent-harness-marketplace`
