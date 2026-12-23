---
type: gotcha
title: pr-flow start on an existing PR branch cuts from main
description: pr-flow start <branch> still cuts a new branch from the base even when an open PR has that name; work on the PR with pr-flow start --pr <number>, which starts at its head.
tags: [pr-flow, worktree]
generated: {by: okf-wiki/unknown, at: 2026-12-23T22:43:39Z}
verified:
  - {by: okf-wiki/unknown, at: 2026-11-30T14:49:16Z, commit: bd72e0dd9505}
  - {by: okf-wiki/unknown, at: 2026-12-23T22:43:39Z, commit: 20e74afc6076}
sources:
  - {id: pr-217-review, resource: "local work 2026-11-30 fixing PR #217 review findings: pr-flow start feat/best-practices-full-audit-remediation"}
  - {id: cmd-start, resource: "modules/pr-flow/skills/pr-flow/pr-flow.py :: cmd_start (origin/main, 2026-12-23)"}
  - {id: tests-start-pr, resource: "modules/pr-flow/test/test_start.py :: test_start_pr_adopts_an_open_prs_branch_at_its_head, test_start_pr_refuses_a_fork_pr"}
---

# pr-flow start on an existing PR branch cuts from main

## Symptom

`pr-flow start <branch>` for a branch that already has an open PR refuses with "already exists locally but has no worktree; delete it or pick another slug" while a stale local branch of that name exists. After that branch is deleted, the same command succeeds, but the worktree sits at `origin/main`, not the PR head. [^pr-217-review]

## What fails

Committing in a worktree cut from the base pushes a branch based on main. The PR's existing commits are not in it, so the push drops them. [^pr-217-review]

## What works

Run `pr-flow start --pr <number>`. It reads the PR's head and base branches, fetches both, and starts the worktree at the head. It refuses a PR that is not open or comes from a fork. [^cmd-start] [^tests-start-pr] Check that `git rev-parse HEAD` equals `gh pr view <n> --json headRefOid`. `pr-flow open` then reuses the existing PR.

For a pr-flow without `--pr`, reset the fresh worktree with `git reset --hard origin/<branch>` and `git branch --set-upstream-to=origin/<branch>`.

## Why

`cmd_start` without `--pr` always runs `git worktree add -b <branch> <wt> origin/<base>`, so the new branch starts at the base, not the PR head. It still refuses a branch that exists locally without a worktree. [^cmd-start]

## Verify

- `modules/pr-flow/skills/pr-flow/pr-flow.py` :: `def cmd_start`
