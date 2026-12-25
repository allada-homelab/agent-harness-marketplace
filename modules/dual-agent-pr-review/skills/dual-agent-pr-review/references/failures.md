# When a reviewer has no result, or an odd one

**Finish the dual review.** Never offer "just Claude" first.

1. The status names the cause; when another session is running the round, wait for it. Give the user the one-line fix (`codex login`, `agy login`), then `dual-review next <run>`: it runs only the
   side that is missing. An empty Codex or agy account needs nothing: Sonnet takes that slot in the same round, and the status says so.
   A run keeps its models, so when the peer's model is refused, `next` fails again: start anew with `--peer sonnet`, or with `--peer-model` and its `--peer`.
2. Never work around a denied launch: no hand-built `codex exec` or `agy -p`, no patched script, no `danger-full-access` you chose. If a permission
   check denies the command, tell the user what to allow. Never rename or write a run file for a reviewer.
3. Only when the user chooses to go on without the peer: `dual-review next <run> --single-reviewer`. Label the report **SINGLE-REVIEWER**. What
   it said before still counts, and what it never answered stays open: you do not answer in its place. A review the user pastes from elsewhere goes to
   `<round>/external.md`, never into a reviewer's file.

What the reviewers can get wrong:

- **It read nothing.** The script voids such a round on either side. A status with **low evidence** means few reads: open those citations yourself.
- **No findings at all.** Rarely a clean PR. Look at its `.log` for a cut-off answer, or for few reads on a big diff.
- **Both are wrong.** Two models share blind spots. Your own read is not optional because they agree.
- **A finding in foreign code.** On a stacked PR, check a line the diff does not touch against `git diff <merge base> <head>`. `related_prs.md` lists parents
  that were squash-merged, whose commits are still in the diff.
- **A huge diff.** The command splits it, and names the files nobody opened. When one of them matters, open it yourself, or review again with `--force`
  and that part named in `--task`. A part of round 1 that failed (`round1-2`, `round1-borders`) runs again alone with `next`.

What confines them: Claude runs on an allow-list and Codex in its own read-only sandbox. Inside a container where that sandbox cannot start, Codex runs with
`danger-full-access`, so the container is the only boundary; `start` says so, pass it on. agy has no sandbox and keeps the user's own tools.

`COMMENTS NOT READ`: GitHub refused the PR's comments. The review goes on; `next` asks again, and `finish` posts nothing before it has them.
A failed fetch prints git's own error; for `bad object refs/prefetch/…` it names the command that removes the stale refs.
