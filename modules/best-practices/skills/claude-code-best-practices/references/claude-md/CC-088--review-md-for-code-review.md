---
type: Best-Practice Rule
title: Put /code-review criteria in REVIEW.md, scoped by folder
description: Put review-only criteria in a root `REVIEW.md`, or one in the folder they cover, and keep them out of `CLAUDE.md`.
tags: [code-review, context-budget]
x-bp-when: claude-md
x-bp-requires: claude-code>=2.1.334
generated: {by: "process:rules-sweep", at: "2026-12-21T11:39:41.703209Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T11:39:36.130313Z", x-bp-against: "claude-code 2.1.353 (fbe9d926ef10)"}
  - {by: "process:rules-sweep", at: "2026-12-21T11:39:41.703209Z", x-bp-against: "claude-code 2.1.353 (fbe9d926ef10)"}
sources:
  - {id: "changelog-1790", resource: "https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md#L1790"}
  - {id: "changelog-1510", resource: "https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md#L1510"}
---

**What.** In a repo that uses `/code-review`, put criteria that only matter
when reviewing in `REVIEW.md`, not in `CLAUDE.md`. Repo-wide criteria go in a
root `REVIEW.md`, which local reviews read from the repository's default
branch. Criteria for one subtree go in a `REVIEW.md` in that folder; it
applies to committed changes under it.

**Why.** `CLAUDE.md` loads on every turn of every session, so a review
checklist there costs context in all of them and dilutes the rest
([CC-001](../instructions/CC-001--every-line-earns-place.md)). `REVIEW.md`
is read only when `/code-review` runs. Root support arrived in 2.1.333,
folder-level support in 2.1.334.

Source: https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md#L1790
> Added REVIEW.md support to `/code-review`: local reviews now follow the root REVIEW.md on your repository's default branch

Source: https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md#L1510
> Added folder-level REVIEW.md support to `/code-review`: local reviews also follow REVIEW.md files in folders above a committed change

**How.** Move review criteria out of `CLAUDE.md` into the `REVIEW.md` for the
scope they cover. A root `REVIEW.md` change on a feature branch does not
affect that branch's review before it merges, because the root file is read
from the default branch. Not run live: `/code-review` needs a model call.

**When NOT to apply.** A repo that does not use `/code-review`. Before 2.1.337,
rules past 150,000 bytes and folders with brackets or parentheses in their
names could be skipped, and before 2.1.341 cloud sessions did not follow
`REVIEW.md` at all.

Source: https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md#L1105
> Fixed `/code-review` skipping some REVIEW.md rules: past 150,000 bytes, in folders with brackets or parentheses in their name, and sometimes in every folder of a large repository

Source: https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md#L799
> Fixed `/code-review` not following a repository's REVIEW.md in cloud sessions
