---
type: gotcha
title: pr-flow merge closes PRs stacked on the merged branch
description: pr-flow teardown or watch --merge closed stacked PRs before 0.2.49; since 0.2.49 it keeps origin/<branch> while open PRs stack on it and prints the retarget and delete commands.
tags: [pr-flow, github, stacked-prs, teardown]
generated: {by: okf-wiki/unknown, at: 2026-12-21T14:44:57Z}
verified:
  - {by: okf-wiki/haiku, at: 2026-10-10T03:19:25Z, commit: 246b99c1bbb2}
  - {by: okf-wiki/deepseek, at: 2026-10-25T07:09:54Z, commit: 2596aa106bc7}
  - {by: okf-wiki/deepseek, at: 2026-11-22T08:04:01Z, commit: 2660987e2dbc}
  - {by: okf-wiki/deepseek, at: 2026-12-06T17:32:18Z, commit: 4b976bf801a0}
  - {by: okf-wiki/unknown, at: 2026-12-21T14:44:57Z, commit: 9aba8d896b5f}
sources:
  - {id: s1, resource: modules/pr-flow/skills/pr-flow/pr-flow.py, title: "teardown keeps origin/<branch> when open PRs are stacked on it, else runs git push origin --delete"}
  - {id: s2, resource: https://github.com/allada-homelab/python-template/pull/88, title: stacked PR closed when its base feat/sha-pin-actions was merged and deleted}
  - {id: s3, resource: https://github.com/allada-homelab/python-template/pull/91, title: the same change reopened against main}
  - {id: s4, resource: modules/pr-flow/test/test_teardown.py, title: test_teardown_keeps_the_remote_branch_that_open_prs_are_stacked_on}
---

# pr-flow merge closes PRs stacked on the merged branch

## Symptom

Before pr-flow 0.2.49, `pr-flow watch --merge` or `pr-flow teardown` on a PR that
other PRs were stacked on (`pr-flow start --base <that-branch>`) left those PRs
`CLOSED`, not retargeted to `main`. Nothing warned; you found out from `gh pr view`.[^s2]

## What fails (before 0.2.49)

Teardown ended with `git push origin --delete <branch>`.[^s1] GitHub closes every open
PR whose base is a branch deleted that way, and a closed PR cannot be reopened in place.
Seen 2026-09-23: python-template #88 (base `feat/sha-pin-actions`) closed when that base
merged, and came back as #91 on `main`.[^s2][^s3]

## What works (0.2.49+)

Teardown checks for open PRs based on the branch before the remote delete. When there
are any, it keeps `origin/<branch>`, warns `kept origin/<branch>: N open PR(s) are based
on it ...`, and prints the two finishing commands.[^s1][^s4] It deletes the branch as
before when gh cannot answer.

Finish the stack by hand:

1. For each stacked PR, `gh pr edit <n> --base <base>`, where `<base>` is the merged
   branch's own base (usually `main`). In the main checkout, also run
   `git config branch.<stacked-branch>.pr-flow-base <base>`, so pr-flow's recorded base
   follows.
2. `git push origin --delete <branch>`.

Already closed: in the stacked worktree `git merge origin/main`, push, then
`pr-flow open` to open a fresh PR.

Inferred: a raw `gh pr merge --delete-branch` or GitHub's delete-on-merge setting still
closes stacked PRs, because pr-flow's check does not run there; confirm by merging a
throwaway stacked PR with that flag.

## Why

pr-flow deletes the remote branch on purpose, so merged branches do not pile up. Since
0.2.49 it keeps the branch only while open PRs are based on it. The close-on-delete
effect is GitHub behaviour; the teardown check is the code-side guard.

## Verify

- `modules/pr-flow/skills/pr-flow/pr-flow.py` :: `above = stacked_on(root, branch)`
- `modules/pr-flow/skills/pr-flow/pr-flow.py` :: `"push", "-q", "origin", "--delete", branch`
- `modules/pr-flow/skills/pr-flow/pr-flow.py` :: `pr-flow-base`
- `modules/pr-flow/skills/pr-flow/SKILL.md` :: /[Ss]tacked/ => 2
