# dual-agent-pr-review

Review a GitHub PR with Claude Code and a second reviewer in parallel, then reconcile their findings
into one consensus set. Ships the `dual-agent-pr-review` skill (`/dual-agent-pr-review` on Claude Code):
runs two independent CLI reviewers over the same PR snapshot, builds a Venn of agreed / claude-only
/ peer-only findings, lets the two argue every finding one of them would fix before the merge, and verifies every
survivor against the code before reporting.

This module is claude-only.

## Your first review

1. **Install the tools.** `git`, `jq`, `python3` (3.9 or newer), the `claude` CLI and the `gh` CLI, on macOS or Linux.
2. **Sign in.** `claude` once, and `gh auth login` with an account that can read the PR.
3. **Install the plugin** in Claude Code: `/plugin marketplace add allada-homelab/agent-harness-marketplace`, then
   `/plugin install dual-agent-pr-review@agent-harness-marketplace`.
4. **Better, not needed: add Codex** as the second reviewer: `npm i -g @openai/codex`, then `codex login`. Without it, two
   different Claude models review. They share more blind spots than two model families do, so their agreement proves less;
   the report and the public note both say so.
5. **Review a PR** from a checkout of its repository: `/dual-agent-pr-review <PR url> no-post`. It takes a few minutes. The two
   reviewers use about $1 to $4 of Claude usage; the session that judges comes on top.

`no-post` shows the review and leaves nothing on GitHub. Without it, a review of someone else's PR ends as a **pending
draft** that only you can see, on the PR's **Files changed** tab under **Finish your review**. You send it there or with one
word in the chat, or you delete it; the plugin never sends it by itself. On your own PR you get a fix list instead.

## Who the second reviewer is

Codex for the first review of a PR of 300 or more changed lines, while the Codex account's limit has room (read live,
without a model call), and Claude Sonnet otherwise. `--peer codex|sonnet|agy` names one for a review and the `peer` setting
names one for all (`agy` is Antigravity). A Codex you named but that cannot run stops the review; one the plugin would only have
picked does not. A commit that already has a finished review is not reviewed again unless you force it.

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

## Settings

Nothing has to be set. To change something, write only that to `.claude/dual-review/settings.json` in your home folder:

```json
{"peer": "codex", "claude_effort": "high", "closing": "I will look at this again myself."}
```

| Name | What it is |
|---|---|
| `peer` | the second reviewer of every review: `codex`, `sonnet` or `agy`; empty picks one for each PR |
| `claude_model`, `claude_effort` | the first reviewer |
| `sonnet_model`, `sonnet_effort` | the second reviewer when that is a Claude model too; it has to be another model than the first |
| `codex_model`, `codex_effort`, `agy_model` | the other second reviewers |
| `label` | stands in front of every comment on a line |
| `closing` | the last sentence of a review that has comments |
| `runs`, `worktrees` | where the results are kept, and where PRs are checked out during a review |

`dual-review settings` prints what is in force. The environment variables `DUAL_REVIEW_PEER`, `DUAL_REVIEW_RUNS` and
`DUAL_REVIEW_WORKTREES` win over the file, and a flag wins over both.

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
| `dual-review settings` | prints the settings in force |
| `dual-review score`, `misses` | what became of the posted comments, and what others found that the reviewers had not |
| `dual-review lessons <owner/repo>` | what the reviewers are told about a repository |
| `dual-review replay claude\|codex` | tries another model or brief on old PRs with known answers |

The agent writes two small files into the run folder: `pairs.json` (which findings are the same)
and `decisions.json` (what becomes of each). A blocker the reviewers did not settle can only become
an open question, a "needs check" on an outside claim nobody confirmed, or one the author deferred:
`finish` refuses the rest. It posts nothing when the PR is closed, nor, unless you ask for the draft (`--post`),
when your latest approval is for the commit it reviewed; an approval of an earlier one does not stop it. It never
publishes a review.

GitHub keeps one draft per person and PR. `finish` replaces yours when it still has this tool's words,
after both texts are saved in the run folder; one you wrote or edited stays, and you are asked. Only
`submit` publishes: one draft and one word per call. It refuses when another draft has taken its place,
when the PR is over, and when its change is no longer the reviewed one. It prints what becomes public,
and records it in the run folder.

## Are the reviews any good?

The answers to its comments on GitHub say it. `dual-review score` counts, for the last 30 days (`--days N`), which comments were
fixed, agreed to, declined or left without an answer, by month, model and category, and lists the declined blockers.
Authors also fix small things to be polite, so it shows beside them what the reviewers missed: comments of other people
and bots on the same code that an answer confirmed. `dual-review misses` lists those.

**Lessons.** What authors declined twice, and what was missed twice, can become a line in a small file per repository. The
agent proposes it; the reviewers read it only after you approved it.

**Replay.** `dual-review replay claude --model <model>` gives old PRs with known answers to another model, or `--brief <file>`
to other instructions, and counts what it finds again. It prints the price and starts only with `--go`.
