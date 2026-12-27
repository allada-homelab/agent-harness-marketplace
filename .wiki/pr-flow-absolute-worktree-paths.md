---
type: decision
title: pr-flow keeps absolute git worktree paths
description: Setting worktree.useRelativePaths or --relative-paths enables extensions.relativeWorktrees, which the dev container's git 2.39.5 cannot read; pr-flow keeps absolute worktree paths.
tags: [pr-flow, worktree, git]
triggers:
  commands: [git config worktree.useRelativePaths, git worktree add --relative-paths]
generated: {by: okf-wiki/unknown, at: 2026-12-27T13:48:01Z}
verified:
  - {by: okf-wiki/unknown, at: 2026-12-27T13:48:01Z, commit: 5516e3525313}
sources:
  - {id: s1, resource: "git 2.56.1 `git help config`, entry worktree.useRelativePaths", title: "relative worktree paths imply extensions.relativeWorktrees, incompatible with older git"}
  - {id: s2, resource: https://github.com/allada-homelab/agent-harness-marketplace/pull/440, title: pr-flow other_side recognizes a worktree made on the other side; lists relative paths as ruled out}
  - {id: s3, resource: "observed in the homelab dev container, 2026-12-27: git --version", title: container git 2.39.5; host git 2.56.1, version: git 2.39.5}
---

# pr-flow keeps absolute git worktree paths

## Decision

pr-flow keeps the absolute worktree paths that git writes. It does not set `worktree.useRelativePaths` or pass `--relative-paths`.

## Why

- observed: `git help config` (git 2.56.1) says `worktree.useRelativePaths = true` "implies enabling the extensions.relativeWorktrees config ... thus making it incompatible with older versions of Git" [^s1].
- observed: the homelab dev container runs git 2.39.5, and its host runs 2.56.1 [^s3].
- observed: a dev container and its host share one clone at different paths. Git records the absolute path of the side that made a worktree, so the other side sees it as prunable. pr-flow's `other_side` in `modules/pr-flow/skills/pr-flow/pr-flow.py` finds such a worktree by its folder and does not treat it as deleted [^s2].
- observed: git 2.39.5 refuses a clone that has the extension: `git status` there ends with `fatal: unknown repository extension found: relativeworktrees`, exit 128 [^s3].

## Rejected alternatives

- Relative worktree paths (`worktree.useRelativePaths`, `git worktree add --relative-paths`). They work on both sides, but they need a git that knows the extension, and the container's git does not [^s1][^s2].

## Revisit when

Every dev container that shares a clone with its host has a git that knows `extensions.relativeWorktrees`.

## Verify

- `modules/pr-flow/skills/pr-flow/pr-flow.py` :: `def other_side`
