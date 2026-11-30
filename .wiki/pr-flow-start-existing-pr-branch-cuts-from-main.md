---
type: gotcha
title: pr-flow start on an existing PR branch cuts from main
description: pr-flow start <existing PR branch> never checks out the PR head; it cuts a new branch from origin/main, so reset to origin/<branch> before committing or the PR's commits drop.
tags: [pr-flow, worktree]
generated: {by: okf-wiki/unknown, at: 2026-11-30T14:49:16Z}
verified:
  - {by: okf-wiki/unknown, at: 2026-11-30T14:49:16Z, commit: bd72e0dd9505}
sources:
  - {id: pr-217-review, resource: "local work 2026-11-30 fixing PR #217 review findings: pr-flow start feat/best-practices-full-audit-remediation"}
  - {id: cmd-start, resource: "modules/pr-flow/skills/pr-flow/pr-flow.py :: cmd_start"}
---

# pr-flow start on an existing PR branch cuts from main

## Symptom

`pr-flow start <branch>` for a branch that already has an open PR exits 2 with "already exists locally but has no worktree; delete it or pick another slug". After the stale local branch is deleted, the same command succeeds, but the worktree sits at `origin/main`, not the PR head. [^pr-217-review]

## What fails

Committing in that worktree pushes a branch based on main. The PR's existing commits are not in it, so the push drops them. [^pr-217-review]

## What works

In the fresh worktree, run `git reset --hard origin/<branch>` and `git branch --set-upstream-to=origin/<branch>`. Check that `git rev-parse HEAD` equals `gh pr view <n> --json headRefOid`. After that, `pr-flow open` reuses the existing PR.

## Why

`cmd_start` refuses when a local branch of that name exists without a worktree, then always runs `git worktree add -b <branch> <wt> origin/<base>`, so the new branch starts at the base, not the PR head. [^cmd-start]

## Verify

- `modules/pr-flow/skills/pr-flow/pr-flow.py` :: `def cmd_start`
