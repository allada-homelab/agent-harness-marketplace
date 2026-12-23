# mega-run

One command that turns a Claude Code session into the orchestrator of an unattended fan-out over the
repo it runs in: implementers, feature scouts, bug hunters, test writers and simplifiers work in parallel until a
time you name, then everything is stopped and reported.

```
/mega-run until 3am, merge when green
/mega-run for 2h, cap 80%, PRs only, focus on the CLI
/mega-run until Dec 24 3am ET, new features are the main goal
```

Only the user can start it. It asks at most one question, about merging, and only when the request does not settle it.

## What a run does

1. Resolves the stop time and prints it with its date.
2. Learns the repo: its rules, the gate, what a merge to the default branch does, the work already scoped.
3. Writes the brief every agent reads, and starts an alarm in the background.
4. Launches the streams, reviews every change with an agent that did not write it, and merges only as you allowed.
5. Winds down in stages: no new features, last merges, report, stop. Agents are stopped five minutes before the deadline.

"Two more hours", "raise the cap to 90" and "wrap up" work at any time during the run.

## When it stops

**A time alone means its next occurrence.** At 14:00, `3am` is tomorrow (13 hours) and `5pm` is today. The command refuses
what it would have to guess: `3:30` without am or pm, a time that passed within the last three hours, and a time without a
zone on a machine whose clock runs on UTC, such as a container.

**`cap N%` also stops the run at a weekly-usage percent.** The number is the "Current week (all models)" line of Claude Code's
`/usage`, read every five minutes through `claude -p "/usage"`. That call runs no model turn and uses no tokens. The percent is
the whole account's, so your other sessions count too. One point below the cap the run
winds down, so that agents can push; at the cap it stops. If usage cannot be read, a run with a cap does not start, and a running one starts no
new agents after 30 minutes without a reading. `claude -p "/usage"` is not documented as an interface (checked with 2.1.357), so a later version
may change its text.

## The command

| Command | What it does |
|---|---|
| `mega-run usage` | prints the weekly usage percent and when it resets |
| `mega-run start --until WHEN` or `--for LENGTH` `[--weekly-cap N]` | opens a run and prints its schedule |
| `mega-run status` | the time, the deadline, usage, and what the phase allows |
| `mega-run wait` | returns when the phase changes, or after 20 minutes; keeps a Mac awake meanwhile |
| `mega-run extend --for 2h`, `--until 5am`, `--weekly-cap 90` | changes a run in progress |
| `mega-run end` | marks the run as over |

A run's brief, ledger and reports are in `$XDG_STATE_HOME/mega-run/<checkout>/<start>/` (default `$HOME/.local/state`), outside the
repo. Every worktree of the checkout finds the same run.

## Why not `/goal`

A skill cannot set a goal, and Claude Code skips the goal check while anything runs in the background, which in a fan-out is always. A
clock written into the goal's text also cannot be moved: after an early "wrap up" it keeps asking for the original time. Here the deadline is state
that `extend` and `end` change, and the alarm wakes the session.

## Install

Claude Code only: it needs background agents that can be messaged and stopped, and Claude Code's own usage report.

```
/plugin marketplace add allada-homelab/agent-harness-marketplace
/plugin install mega-run@agent-harness-marketplace
```

It works best beside `pr-flow`, which gives every agent its own worktree.

## Test

`bin/check.sh` runs `test/test_mega_run.py`.
