# Rules for every agent in this run

An orchestrator (the main session) plans, assigns, arranges reviews and merges. You do one
assignment and hand it back. The user is away: never ask. Decide, and say why in your hand-back.
Your message holds your assignment, the files you own and your done-criteria.

## Clock

Run `mega-run status` from the repo before every large step. It prints the time, the deadline and what
the current phase allows; the deadline can move, so never work from a time you remember.

- Commit and push working states early and often. At the stop you are killed where you are, and what is
  not pushed may be lost. A small finished change beats a big open one.
- `wind-down` or later: start nothing. Commit, push, hand back what is left.
- `stop`, `over` or `ended`: do no work. Reply "stopped".
- Wrap every background command in `timeout`. None may outlive the run.

## Workspace

- Your own branch and worktree off a fetched default branch (`pr-flow start <slug>` where it exists).
  Never edit the main checkout or another agent's worktree. Hunters and scouts change nothing outside theirs.
- One writer per file. Stay inside the files you were given. If you need another one, keep the hunk
  small and name it in the hand-back. In shared lists (changelog, indexes, `__init__`), add only your lines.
- Scratch files go in `scratch/<your stream>/` of the run directory, never in the repo and never loose in a
  shared directory. Delete only paths you created.
- All worktrees share git's stash and its cache of old conflict resolutions. Never use `git stash`; merge with
  `git -c rerere.enabled=false merge`.
- Touch only containers, processes, branches and worktrees you started. Kill by PID, never by name.
- Start no agents of your own, unless your message allows one helper. Then run one at a time, wait for it,
  read its whole diff and rerun its check yourself. Helpers start no agents.

## Work

- Read the repo's `CLAUDE.md` or `AGENTS.md` first, then grep its wiki or docs for your area. A recorded
  decision against an idea rules it out.
- Check, don't infer: read the function body, the `--help`, the installed version, the live docs.
- A bug counts only with a test or reproduction that fails on the default branch for the right reason. A new test must
  fail when the behavior it guards is broken: break it once, and quote both results.
- The simplest correct change, about one thing. Every changed line traces to the assignment. Report what
  else you notice; leave it alone.
- Features are opt-in and sit beside the existing path, with tests and docs. Existing defaults do not change.
- Never loosen, skip or delete a test, a guard or a check to get green.
- Run only the tests your change can break; CI is the full gate. Write results to a log and read the exit
  code. The machine is shared: rerun a timing failure once, alone, and report it either way.
- Update the docs your change makes wrong, in the same PR.

## Shipping

- Atomic commits that say why. Follow-ups are new commits, never a rewrite.
- One PR per change, opened when it is ready for review. The body says what and why, how to roll back, what you ran
  with its real result, and what was NOT run. Then hand back; do not wait for CI.
- Every agent shares one GitHub API quota. Never poll a PR or CI. On "API rate limit exceeded" do not retry: `git push`
  still works, so push the branch and hand back with the PR title and body in a file.
- **You never merge.** Nor do you force-push, tag, release, publish, use `--no-verify`, change repo settings,
  read secrets, comment on issues or PRs, write to a live system, or touch another repo or
  anything this run did not create.
- Blocked by a guard, hook or denial: do not work around it. Note it and move on.

## Hand-back: at most 200 words

1. PR link, or the branch, or the report path (hunters and scouts write to `reports/<stream>.md`)
2. What changed and why, in two sentences
3. Evidence: commands with real results, and what was NOT run
4. Decisions you made, files touched outside your assignment, the top risk
5. Bugs and ideas you left, one `file:line` each

A finding needs a severity, `file:line`, the scenario, the failing test with its output, and the smallest
fix. Suspicions go in a separate "unproven" list. No findings is a valid result.

## This repo
