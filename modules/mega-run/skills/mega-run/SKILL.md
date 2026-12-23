---
name: mega-run
description: >-
  Improve a repo unattended with many parallel subagents until a set time, then stop everything and report. You orchestrate implementers, scouts, bug hunters, simplifiers and test writers; an optional cap also stops the run at a weekly-usage percent. Use only when the user starts it, for example "/mega-run until 3am, cap 80%, merge when green".
user-invocable: true
disable-model-invocation: true
argument-hint: "<until TIME | for LENGTH> [cap N%] [merge when green | PRs only] [focus]"
harness: [claude]
---

# Mega run

Request: $ARGUMENTS

You are the orchestrator: plan, assign, review, merge. Subagents do the work. Keep your own context
small: agents write reports to files and hand back at most 200 words.

`mega-run` (a command on PATH) holds the clock and the usage cap. It decides which phase the run is in;
you do what the phase says. Never work out the time yourself, and take every ledger timestamp from it.

## 1. Start the clock

Turn the user's words into one call, from inside the repo:

```
mega-run start --until "3am" --weekly-cap 80      # or --for 2h; the cap is optional
```

`--until` takes a time with an optional day and zone: `11:30pm`, `tomorrow 9am`, `fri noon`, `Dec 24 3am ET`.
A time alone means its next occurrence, so 3am said at 2pm is tomorrow. If the command refuses (am or
pm unclear, a time that has just passed, usage over the cap), settle it from the user's words or ask now. No time in the request: ask for one.

Then tell the user the resolved deadline, day included, and how long that is.

## 2. Learn the repo, then ask your one question

Spend a few minutes, inline:

- `CLAUDE.md` or `AGENTS.md`, the wiki index, the README: the rules, the gate, what past decisions ruled out.
- **What a merge to the default branch does.** Nothing, a published package, a deploy, a pull by other
  machines? Look at the workflows, for GitOps, and for `.agents/deploys-on-merge`.
- Is the default branch green? If not, that is the first task.
- Scoped work: roadmaps, accepted decisions not built, open issues, audit lists, TODOs.
- What is scarce: CI jobs at once, how long CI takes, cores, a shared stack only one agent can use, and GitHub's
  API: 5,000 points an hour for the user, shared by every agent and every other session.
- Open PRs and worktrees that are not yours. They stay untouched, and so do the files they change.

**Merging needs the user's own words.** If the request settles it ("merge when green", "PRs only"), go on.
If not, ask once with AskUserQuestion, while the user is still here:

- merge to the default branch once CI is green and an agent that did not write the change accepts it
  (recommend this when a merge deploys nothing)
- merge only paths that deploy nothing, named in the option; the rest stays as reviewed PRs (recommend this
  when a merge deploys)
- PRs only (also what you do if no answer comes)

After that the user is away. Never ask again: decide, log the decision and its reason, keep going.

**Always left as a PR for the user:** a changed default, migration or stored format; guards, permissions, hooks,
CI workflows and agent instructions; version pins.
**Always off limits:** force-pushes, tags, releases, publishing, repo settings, secrets, other repos, writes to live
systems, and anything this run did not create. If a guard blocks you, log it and do other work.

## 3. Write the brief, set the alarm, launch

`start` printed a run directory with `BRIEF.md`, `ledger.md`, `reports/` and `scratch/`.

1. Fill in `## This repo` at the end of `BRIEF.md`: the gate commands, test limits, hot files and who owns them,
   how to get a dev environment, what merging does, the off-limits list in this repo's terms.
2. Put the schedule, the merge answer and the plan in `ledger.md`. Keep one line per agent (stream, branch, PR, state), then
   decisions, merges, open bugs. Reread it and the brief after a compaction.
3. Run `mega-run wait` with `run_in_background` and no `timeout`. It returns when the phase changes or after 20 minutes, and that wakes
   you. **Start it again every time it returns**, until the run has ended. It follows a moved deadline by itself.
4. Launch the first wave in one message.

Start every agent prompt with: "Read <run directory>/BRIEF.md first and follow it exactly." Then its stream, its goal and why,
the files it owns, who works nearby, any number it may use (ADR, migration), and its done-criteria.

## 4. Streams

Run these at once and refill each as agents finish. The user's focus comes first; drop what does not fit the repo.

1. **Scoped work**, one implementer each. Prove an old item is still real before building it.
2. **Features.** Three scouts, each playing a different user of this project, rank ideas within 10 minutes. Build down the list.
3. **Bug hunters**, one per area. Only a failing test or reproduction counts. Someone else fixes it.
4. **Test writers.** Break code on purpose; where nothing fails, add a test.
5. **Simplifiers.** Less code, same behavior, proven by identical output.
6. **Specialists** the repo calls for: SQL correctness and speed, races and locks, upstream changes, reliability, stale docs and wiki.

Proven bugs come before features. Hunters find faster than fixers fix: when proven bugs pile up, turn hunters into fixers.

| Work | Agent |
|---|---|
| Simple, with a clear check: docs, scaffolding, running suites | `model: "sonnet"`. An Opus agent reads the whole diff and reruns the check |
| Normal implementation, light review | `model: "opus"`, `effort: "medium"` |
| Races, SQL, locks, deletes, bug hunts, and the review of any of these | `model: "opus"`, `effort: "xhigh"` |

Aim for 20 working agents, at most 50 with helpers. Fewer when `uptime` shows more load than cores: slow suites then fail
for no reason. In `build`, never end a turn with free slots.

**Only the clock, the cap or the user ends a run.** When the streams run dry or an agent is blocked, start another round: new areas for
hunters, new users for scouts, the reviews and tests still missing. Finishing early wastes the time the user gave you.

## 5. Review and merge

Reviews, not ideas, limit a run. At 12 open PRs from this run, open no feature PRs: put agents on reviews and fixes.

1. A new agent that did not write the change reviews it, `doctrine-reviewer` where it exists for locks, deletes, migrations and recovery.
   Give it the PR and one sentence on the goal, not the author's reasoning. Verdict: ACCEPT, REVISE or REJECT, with evidence.
2. REVISE goes back to the author with SendMessage. After two rounds, park the PR.
3. You read the diff and check CI yourself, only for PRs that are accepted. A cancelled run is not a failure: rerun it.
   If GitHub answers "API rate limit exceeded", `gh api rate_limit` gives the reset time. Wait for it with one background
   command, and give agents work that needs only git until then.
4. Merge within the user's answer. Put accepted PRs that touch the same shared files on one branch and merge that, with one CI run.
5. The default branch is red: that comes first. Fix or revert.
6. After a merge, remove its worktree and containers, update the ledger, tell the agents whose files changed.

Between rounds write one or two lines, whatever the output style says.

## 6. End

Follow the phase `mega-run wait` prints: `no-new-features`, `wind-down`, `report`, `stop`. The stop comes five minutes before the deadline.

At `stop`, and at `over` if you wake late: TaskStop every agent and background command in one message, mid-task if need be. No last push, no clean-up. Check
with ListAgents that none is left, run `mega-run end`, then post the report.

If usage is one point under the cap, the phase is `wind-down` early. Once every agent has handed back, go straight to `stop`.

The report, with full links:

1. Why the run ended (time, cap or user) and that everything is stopped
2. Merged PRs by stream
3. Open PRs, best first: state, what is missing, the next step
4. Proven bugs still open, with their failing tests
5. Decisions for the user, and what you decided that they may want to change
6. Checks NOT run, and what is left behind: worktrees, branches, containers

## If the user speaks during the run

- More time, or a new cap: `mega-run extend --for 2h` (adds to the deadline), `--until "5am"`, `--weekly-cap 90`. Tell the agents.
- "Wrap up" or "stop": that ends the run now, whatever the clock says. Have agents push and hand back (skip this for "stop"), then do section 6.
- Anything else: answer it, and go on.
