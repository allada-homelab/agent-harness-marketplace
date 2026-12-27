# check: what must be true before you hand it back

With the draft open, make each of these true. Each needs an answer in your last message: done, or skipped and why.

- [ ] **The pushed change had a review of its own,** where `review` above asks for one (`each`: whenever code that runs
  changed; `big`: only over 100 changed lines), once, while the checks run. You wrote the change, so an agent judges it,
  not you. As soon as the draft is up, start both in one message: an agent (`subagent_type: "general-purpose"`,
  `model: "opus"`) with "Run `/dual-agent-pr-review <PR url>` to its end in the foreground, change and push nothing, and
  return the folder of the run", and `pr-flow watch --draft <PR url>` in the background, which ends when the checks
  have, or some minutes after one is red. The review takes 5 to 20 minutes; push nothing before both are back. The watch
  also waits for a check that a person answers. So when it still runs after the review, look with
  `software-factory evidence <PR url>`: if no check is under "Still running", stop the watch by its id and go on. The
  change needs no review when every changed file is docs or tests; a changed comment in code that runs still gets it.
  One that this branch had before counts, also after a rebase that left the reviewed lines and those right around them
  as they were. After any other, as most conflicts are, a new one is due. If that answers ALREADY REVIEWED, have it run
  again with `force` behind the link. Its own page says to start it again after the fixes: here you don't, since the
  main session has them reviewed before the merge. No such skill on this computer: say in one sentence that the change
  had no review, and why, and go on. **When no review runs,** whatever the reason, don't wait for the checks either: do
  the rest of this list and come back.
- [ ] **Everything it found, each red check and each open review thread is fixed in one pass,** or declined with the
  proof. When the review and the checks are back, `software-factory evidence <PR url>`, run in the worktree, lists all
  of it, and the last words of the review bots, which you read too. Don't wait for a bot that is silent by then, nor for
  a check that still runs beside a red one: your push starts it again. A check that `person_checks` or `not_ci` above
  names is the user's: name it in your last message.
- [ ] **`.local-dev/ship/dispositions.md` answers each finding of that review** that `evidence` lists. Its first line
  names the folder of the run, such as `run: hello-pr7-20261224-100000`, since every run counts its findings from 1.
  Then a line for each (`A-1`, `B-2`, …, and `OLD-1` for one carried over from the review before it):
  `<id> | fixed <sha>` or `<id> | declined | <reason>`. The commit named is newer than the reviewed one; after a rebase,
  write the new ones in. One that the review itself dropped needs no line, and a review that found nothing no file.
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

First stop every server and watch that you started: while one runs, you count as at work and nobody hears that you are
done. A worker then clears its status and gives back the claim that its first prompt named, `ticket:…` or `pr:…`. As
long as you hold it, the user does not hear that the draft is finished. An agent has none.

```
switchboard doing ""
switchboard lease <your claim> release --result '<the state reached>' --state 'NOT checked'
```

Then **end your turn** with this as your last message, whatever your output style says. A question goes back the same
way, never through a question dialog.

1. The state: pushed (with its commit), question, or blocked; and the step it stopped at.
2. The PR's link, and the worktree's folder.
3. Each command you ran, with its exit code.
4. Each numbered line above: done, or skipped and why.
5. The question, if there is one: about the work, never whether to merge, deploy or take it out of draft. When the user
   typed a yes to one of those here, their words and the commit they were shown.
6. What was not done, and where a text you followed said something else than another one.
7. Gaps: each thing that goes wrong for a user in code outside this change, or `none`. For each: what somebody does and
   `file:line`; what goes wrong; `seen failing`, `path read` or `not confirmed`, and what would prove it; how big the
   fix is. Report it, don't fix it: the main session asks the user.
