# Dual-agent PR review — workflow

`dual-review` does everything that needs no judgment and stops where yours is needed. It ends each step by
printing the next one, with the findings to judge and the file to write; another session can go on
with `dual-review next <run>`. The rules for your judgment are in `SKILL.md`. Read when it applies:

- `references/own-pr.md`: the PR's author is the user.
- `references/re-review.md`: this PR was reviewed before, or `start` says ALREADY REVIEWED.
- `references/failures.md`: a reviewer has no result, or its answer looks odd.
- `references/score.md`: the user asks how good the reviews are, wants them better, or thinks of another model.

Run `start` and `next` in the background (`run_in_background: true`): a round takes 1 to 6 minutes. Open their output file with the Read
tool, since it can be longer than a shell result may be.

## 1. Start

First skim `gh pr diff <n> --name-only`. When the PR makes a deployed service need something new (a bucket, a
secret, a permission, a route of another service), pass the checkout that grants it as `--context-repo`; with none
at hand, report the grant as an unchecked precondition. Then, from a checkout of the PR's repository:

```bash
dual-review start <url-or-number> [--task "<the user's instruction, verbatim>"] [--no-post] [flags]
```

| Flag | Default |
|---|---|
| `--reviewers <name>[:<model>/<effort>],…`: whom the user named (`SKILL.md`) | the user's list: `dual-review check` prints it, with who can work here now |
| `--context-repo <path>`, repeatable | none |
| `--timeout <seconds>`, per reviewer and round | `2400` |
| `--defaults`: the user has no list yet, and nobody is there to ask | it stops, for the skill `dual-agent-pr-review:settings` |
| `--stack`: the PRs that this one is stacked on too, lowest first, one a call | |
| `--force`: review a finished commit again · `--since <run>`: name the earlier run | |

Tell the user who reviews, who does not and why, whether the PR is stacked, and every WARNING it prints. On a stacked PR, or with commits of other PRs in the diff, a finding in the parent's code is out of scope.

- **Stack:** with `--stack`, `finish` prints the call for the next PR; run it, up to the top. Every PR has its own diff, so a finding goes to the PR
  that brought it in. The reviewers also see the open PRs above. When a claim ends with "Fixed in #N, above", check that with
  `git show <commit>:<path>` and say it in the comment.
- **Big PR:** above 1,500 changed lines that a person wrote, the reviewers share the PR by area, up to four, and each reads the borders
  between them once more. Tell the user how many run in all: each area costs about what a normal review does.
- **Other repositories:** up to three PRs of the same owner that the PR's text names are checked out at their own commits, and the reviewers read them
  there. A PR from a fork gets none, since a stranger wrote its text.

## 2. Pair

Only when two reviewers found something, or on a re-review. Two findings are the same when one edit would fix both, whatever the
wording, the line or the rating. Write `pairs.json`, run `dual-review next <run>`, and tell the user in one line each what was found.

The command then argues only what someone would fix before the merge: a finding rated blocking, or one whose `action` is
`fix-before-merge`. Round 2 asks the side that did not report it, or that rated it lower. Round 3 goes back to the owner of a
blocker the other side did not hold, and of a minor finding the other side called blocking. A reserve in somebody's
place cannot give up what that one raised. The PR's existing comments are judged beside round 2. With one reviewer there is nothing to argue: its
findings go straight to you.

## 3. Decide

Do not read the whole diff. Open the cited code for every finding, and the mechanism behind it: when a claim rests on a default, a
flag, a version or a config value, run the command or read the file that settles it. Check the recommended fix the same way.
Write one entry per finding in `decisions.json`; the command prints the words each one may get:

- **blocking**: something a user or a caller will hit does not work, or an authorization gap nobody cited a guard for.
- **unresolved**: the reviewers did not settle a blocker, or both called it minor and you find it blocking. Give both positions in the comment. With one
  reviewer: a blocker that the code neither proves nor refutes for you.
- **needs-check**: it rests on a claim about external behaviour that is tagged `INFERRED`, or not tagged `CONFIRMED (<cite>)`. Say what
  would confirm it. If you read the source and cite it, it may block. When only a part is unproven, judge by the proven part and name the rest.
- **non-blocking**: real, with a trigger that exists today (a caller, an input, a stored row). Say when it can wait.
- **nit**, **not-worth-raising** (true, but nothing triggers it; say what showed that), **author-deferred** (a ticket, a follow-up),
  **rejected**, **dropped-by-judge** (your own read refutes it; cite the line): these stay off the PR and in the ledger.

`comment` is what the author reads: who hits it, how often, what they see, and one fix. No model names, round counts or word
on what died. When a live thread already says it, give its URL as `thread`, unless you add a higher severity, another failure or the
trigger it lacked; then name the thread in the comment. Put a valid comment that neither reviewer found into `notes`.

## 4. Finish and report

```bash
dual-review finish <run>                 # a pending draft on someone else's PR; nothing on the user's own
dual-review finish <run> --post [ID…]    # only when the user asks, after no-post or their own review: all of it, or these
```

It refuses decisions that do not fit how a finding ended, checks each line, and says why when it posts nothing. It replaces an unsent
draft of the user's that still has this tool's words, and says so. One that they wrote or edited stays: ask them to send or delete it. When the
user's answer to a no-post review is not clearly all, some ids or nothing, ask. Then report, with the full PR URL:

1. What only came out of the argument: findings one side missed, confident findings that died. Who reviewed and who did not; that it was
   one reviewer, or two models of one family, which agree more easily, when it was, also when the reserve made it so. For a big PR, the line that starts with
   "Read in", with the files nobody opened: what those hold is not reviewed, so do not call the PR clean.
2. **Blocking**, then **Unresolved** with both positions and your read as yours, then **Non-blocking**: `file:line`, the claim, who hits it and how
   often, one fix, and who found it (`both`, or one only: confirmed or not cross-checked).
3. One line each: nits, not worth raising, withdrawn, rejected or dropped (say which), existing comments that are still right or are wrong,
   and what you saw yourself, labelled as yours.
4. On the user's own PR, the fix list `finish` printed; with no-post, the draft it printed. Otherwise, last, the line `finish` ends with: the
   draft's link and the word it recommends. The user can answer with that one word.

With several PRs, report each one when it is ready, with its line. Do not wait for the slowest.

## 5. Send

```bash
dual-review drafts                                  # every unsent draft: age, what it recommends, whether the author pushed or the PR is over
dual-review submit <link> approve|comment|changes   # makes one draft public; <link> is the draft's own, from its line
```

`approve` sends the comments along: the author takes them or not before the merge. The line recommends `comment` when files of a big PR were
not opened. Run `submit` only on the user's own word for that PR, one PR
and one word per call. When it is not clear which PR or which word they mean ("send them all"), or they have not seen the line of that draft, ask. As an agent that works for another one, hand the
line up and stop. `submit` refuses when the PR is over or the author changed it since the review, and says what to do: pass that on, and do not send
the draft another way.
