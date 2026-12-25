---
type: gotcha
title: Asking a partial clone which commits it has downloads them one by one
description: git cat-file --batch-check in a partial clone runs one git fetch per missing commit instead of answering missing; set GIT_NO_LAZY_FETCH=1.
tags: [git, cost]
triggers:
  commands: [git cat-file --batch-check]
  paths: [modules/pr-flow/skills/pr-flow/pr-flow.py]
generated: {by: okf-wiki/unknown, at: 2026-12-25T12:47:09Z}
verified:
  - {by: okf-wiki/unknown, at: 2026-12-25T12:47:09Z, commit: 882b4cd4665a}
sources:
  - {id: s1, resource: "git 2.98.0 on macOS, two throwaway repos with GIT_TRACE=1, observed 2026-12-25 (maintainer session; no link)", title: number of fetches for five commits with and without the variable}
---

# Asking a partial clone which commits it has downloads them one by one

## Symptom

A script that asks git about a list of commits is quick in a full clone and slow in a clone made with `--filter=blob:none`. With `GIT_TRACE=1` the call shows `git fetch origin … --stdin` again and again.[^s1]

## What fails

`git cat-file --batch-check` with the heads of merged pull requests on stdin, to learn which of them are here. In a partial clone the answer for a commit that is not here is not `missing`: git fetches it first. Five heads of separate pull requests made five fetches, and all five came back as `commit` (git 2.98.0).[^s1] In a full clone the same call fetches nothing and says `missing`.[^s1]

## What works

`GIT_NO_LAZY_FETCH=1 git cat-file --batch-check`: no fetch, and `missing` for each commit that is not here.[^s1]

## Why

A partial clone has a promisor remote, and git asks it for every object that a command needs and doesn't find. Commits on one line of history come along with the first fetch; heads of separate pull requests do not, so each one costs a fetch.[^s1]

## Verify

- `modules/pr-flow/skills/pr-flow/pr-flow.py` :: `GIT_NO_LAZY_FETCH`
