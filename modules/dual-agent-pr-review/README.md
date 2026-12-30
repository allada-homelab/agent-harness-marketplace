# dual-agent-pr-review

Review a GitHub PR with two AI reviewers in parallel, then reconcile their findings into one consensus set. You say
which models may review and in what order; the first two that can work on your computer do. Ships the `dual-agent-pr-review`
skill (`/dual-agent-pr-review` on Claude Code): it runs both over the same PR snapshot, builds a Venn of what both found and what
only one did, lets the two argue every finding one of them would fix before the merge, and verifies every survivor
against the code before reporting.

This module is claude-only.

## Your first review

1. **Install the tools.** `git`, `jq`, `python3` (3.11 or newer), the `claude` CLI and the `gh` CLI, on macOS or Linux.
2. **Sign in.** `claude` once, and `gh auth login` with an account that can read the PR.
3. **Install the plugin** in Claude Code: `/plugin marketplace add allada-homelab/agent-harness-marketplace`, then
   `/plugin install dual-agent-pr-review@agent-harness-marketplace`.
4. **Better, not needed: add Codex:** `npm i -g @openai/codex`, then `codex login`. Without it, two different Claude models
   review. They share more blind spots than two model families do, so their agreement proves less; the public note says so.
5. **Say who may review,** once per computer: the first review looks at what is ready there, suggests a list and asks for your yes. You can also type
   `/dual-agent-pr-review:settings` and what you want.
6. **Review a PR** from a checkout of its repository: `/dual-agent-pr-review <PR url> no-post`. It takes a few minutes. The two
   reviewers use about $1 to $4 of Claude usage; the session that judges comes on top.

`no-post` shows the review and leaves nothing on GitHub. Without it, a review of someone else's PR ends as a **pending
draft** that only you can see, on the PR's **Files changed** tab under **Finish your review**. You send it there or with one
word in the chat, or you delete it; the plugin never sends it by itself. On your own PR you get a fix list instead.

## Who reviews

The first two on your list that can work on this computer now. `dual-review check` asks each: is it installed, signed in,
and is there room in its account? It calls no model for that, except one short question through Antigravity and pi, which have no other way.

- **The next one is the reserve.** It takes over when one of the two runs out of quota halfway.
- **Only one can work:** it reviews alone, and the report and the public note say so. Nobody argues with its findings, so the judge checks
  each in the code, and asks you about a blocker it cannot settle there.
- **None can:** nothing starts, and you get the way to mend each. Nobody else ever sees your code: only those on the list, and whom you name for one review.
- **You name reviewers in the request** ("with opus and codex"): they come first, for that review.

Without a list of yours a review stops and asks. An agent that has nobody to ask passes `--defaults` and takes the built-in one: Claude Opus, Codex, Claude Sonnet. To spare its limit, Codex reads only PRs of 300 or more changed
lines and only the first review of each; the reserve takes its later rounds. Both rules are settings. A commit
that already has a finished review is not reviewed again unless you force it.

Beside the diff, the reviewers get what they cannot look up without a network: the PR's failing
checks with the end of their logs, the installed version of each library beside the one the PR
locks, and a few questions picked from the diff (a removed test, a changed query, a new route or
tool, a new code file).

A PR of more than 1,500 changed lines that a person wrote (lock files and generated code do not count)
is too big for one reading. The reviewers share it by area, up to four, and read the borders between
the areas once more; the review names every file nobody opened. Codex takes part only when its limit has room for
all of that.

`start --stack` reviews the PRs that one is stacked on too, from the bottom up. The reviewers of a PR see the
open PRs above it, so a defect that one of them repairs is marked as such. Up to three PRs of the owner's
other repositories that the text names are checked out at their own commits, except for a PR from a fork.

## Settings

**Say it in your own words** with `/dual-agent-pr-review:settings`: "put Codex first at home", "our work repos only get Claude", "who reviews this repo?", "undo
that". It sets you up the first time, changes the file for you and checks it.

The lines are in two files in `~/.config/dual-review/`: `user.toml` holds on all of your computers, if you copy
it there, and `account.toml` on this one, where it wins line by line. Nothing is ever read from the repository under review.

```toml
version = 1
order = ["opus", "agy", "sonnet"]        # the first two that can work review; the third is the reserve
closing = "I will look at this again myself."

[reviewer.opus]                          # a name of yours, for a tool with a model and an effort
tool = "claude"
model = "claude-opus-5-6"
effort = "high"

[repo."acme/*"]                          # these repositories have their own list
order = ["opus", "codex"]
```

| Line | What it is |
|---|---|
| `order` | who reviews, the best first; two entries can be the same tool with different models |
| `[reviewer.<name>]` | `tool` (`claude`, `codex`, `agy`, which is Antigravity, or `pi`), `model`, and `effort`. `opus`, `sonnet`, `codex` and `agy` are there already, so for those write only what differs |
| `min_lines`, `first_review_only` | in a reviewer: it reads only PRs from that many changed lines, and only the first review of a PR, whose later rounds go to the reserve |
| `[repo."<owner>/<name>"]` | another `order` for a repository, or for all of an owner's with `*` |
| `label` | stands in front of every comment on a line |
| `closing` | the last sentence of a review that has comments |
| `runs`, `worktrees` | where the results are kept, and where PRs are checked out during a review |

`dual-review settings` prints what is in force, and a mistake in a file is named with its place. `DUAL_REVIEW_RUNS` and `DUAL_REVIEW_WORKTREES` win
over the files, and `DUAL_REVIEW_CONFIG` names another folder for them. The settings from before version 0.13 (`~/.claude/dual-review/settings.json`,
`DUAL_REVIEW_PEER`) hold until one of the two files exists; the skill moves them over.

**What each tool can do on your computer.** Claude runs on an allow-list and can only read. Codex runs in its own read-only sandbox. Antigravity has
none: it runs with your own rights on code that somebody else wrote. Put it on the list only where that is fine. pi gets four tools, to
read and to search, and no shell; it can read every file that you can.

**A model on your own server** reviews through the [pi](https://github.com/earendil-works/pi) CLI. Once `pi --list-models` shows the model, add:

```toml
[reviewer.local]
tool = "pi"
model = "my-server/my-model"             # pi's provider/model
effort = "high"                          # pi's thinking level
```

Such a server may not hold its model to the form of an answer. One that does not fit goes back once, with what is wrong; if the second is wrong too,
the reviewer has no result. A server that is off counts as a reviewer that cannot work.

## The `dual-review` command

The module puts one command on `PATH`. It runs everything that needs no judgment and stops where the
judging agent has to decide; what is open is read from the run folder, so another session can go on
with a review.

| Command | What it does |
|---|---|
| `dual-review start <PR> [--stack]` | snapshots the PR, runs the reviewers, prints what to judge |
| `dual-review next <run>` | goes on up to the next judgment: later rounds, a side that failed |
| `dual-review finish <run>` | checks the decisions, writes the ledger, leaves a pending draft on someone else's PR |
| `dual-review drafts` | lists every draft you have not sent yet: age, what it recommends, whether the author pushed since or the PR is over |
| `dual-review submit <link> approve\|comment\|changes` | sends one draft, on your word for that PR; the link is the draft's own |
| `dual-review show <run> [id]` | prints the findings, what was argued, and the open step |
| `dual-review runs [--open]` | lists the runs, or the unfinished ones of the last 14 days |
| `dual-review check [<owner/repo>]` | who can review on this computer now, in the order of your list |
| `dual-review settings` | prints the settings in force |
| `dual-review score`, `misses` | what became of the posted comments, and what others found that the reviewers had not |
| `dual-review lessons <owner/repo>` | what the reviewers are told about a repository |
| `dual-review replay <reviewer>` | tries another model or brief on old PRs with known answers |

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

**Replay.** `dual-review replay opus --model <model>` gives old PRs with known answers to another model, or `--brief <file>`
to other instructions, and counts what it finds again. It prints the price and starts only with `--go`.
