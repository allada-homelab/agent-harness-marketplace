# check: what must be true before you hand it back

With the draft open, make each of these true. Each needs an answer in your last message: done, or skipped and why.

- [ ] **The pushed change had a review of its own,** where `review` above asks for one (`each`: whenever code that runs
  changed; `big`: only over 100 changed lines): run `/dual-agent-pr-review <PR url>` once, while the checks run; a round
  takes 5 to 20 minutes. Not when every changed file is docs or tests; a changed comment in code that runs still gets
  it. One that this branch had before counts, also after a rebase that left the reviewed lines and those right around
  them as they were. After any other, as most conflicts are, it needs a new one. If it then answers
  ALREADY REVIEWED, run `/dual-agent-pr-review <PR url> force`. Its own page says to start it again after the fixes: here
  you don't, since the main session has them reviewed before the merge.
- [ ] **Everything it found, each red check and each open review thread is fixed in one pass,** or declined with the
  proof. A check that `person_checks` or `not_ci` above names is the user's: name it in your last message.
- [ ] **`.local-dev/ship/dispositions.md` answers each finding of that review.** First line: `run: <folder of the run>`,
  since every run counts its findings from 1. Then a line for each finding (`CC-1`, `CX-2`, …, and `OLD-1` for one
  carried over from the review before it): `<id> | fixed <sha>` or `<id> | declined | <reason>`. The commit named is
  newer than the reviewed one; after a rebase, write the new ones in.
  One that the two reviewers took back still gets its line: `declined | withdrawn in reconciliation`.
- [ ] **Each review thread has its answer,** and so does each comment or review text that a person wrote on the PR. It
  starts with `Fixed in <sha>` or `Not acting: <reason, with the commit or PR it points to>`; a person gets it as a
  comment on the PR that names them with `@`. A thread that GitHub calls outdated, or whose last comment is by the PR's
  author or an account under `no_reply`, needs none.
- [ ] **You tried the change as the person who uses it does,** once, after what the review found is fixed and pushed, if
  it changes code that runs. Do what they do, and the case it fixes, on the surface it ships on. Write it to
  `.local-dev/pr-<number>-e2e/results.md` in the repo's main checkout: the PR as `hello#7`, the full sha of its newest
  commit, and a row for each case with `PASS`, `FAIL` or `NOT RUN: <why>`. A `FAIL` that the change causes is a finding:
  fix it, push, do that case again. It never holds the PR up: when it can't run, because another session has what it
  needs or it takes somebody else's account, come back without it and say why. Trying it more often is up to you.
- [ ] **The PR's newest commit is the one you pushed last** (`gh pr view <url> --json headRefOid`).

<!-- last -->

## Your last message

A build worker first clears its status and gives back the claim that its first prompt named, `ticket:…` or `pr:…`. As
long as you hold it, the user does not hear that the draft is finished. An agent has none.

```
switchboard doing ""
switchboard lease <your claim> release --result "<the state reached>" --state "NOT checked"
```

Then **end your turn** with this as your last message, whatever your output style says. A question goes back the same
way, never through a question dialog.

1. The state: pushed (with its commit), question, or blocked; and the step it stopped at.
2. The PR's link, and the worktree's folder.
3. Each command you ran, with its exit code.
4. Each numbered line above: done, or skipped and why.
5. The question, if there is one.
6. What was not done, and where a text you followed said something else than another one.
7. Gaps: each thing that goes wrong for a user in code outside this change, or `none`. For each: what somebody does and
   `file:line`; what goes wrong; `seen failing`, `path read` or `not confirmed`, and what would prove it; how big the
   fix is. Report it, don't fix it: the main session asks the user.
