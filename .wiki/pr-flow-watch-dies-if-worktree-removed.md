---
type: gotcha
title: pr-flow watch crashes when its worktree is removed mid-poll
description: pr-flow watch FileNotFoundError traceback after its worktree is removed mid-poll; since 0.2.48 it carries on by PR URL from the main checkout (earlier versions died, hidden by pipes).
tags: [pr-flow, watch, worktree, exit-code]
generated: {by: okf-wiki/unknown, at: 2026-12-21T14:44:49Z}
verified:
  - {by: okf-wiki/opus, at: 2026-09-26T14:22:38Z, commit: 6ac844bcd7e8}
  - {by: okf-wiki/haiku, at: 2026-10-10T03:34:47Z, commit: 41c5f19df087}
  - {by: okf-wiki/deepseek, at: 2026-10-25T07:09:54Z, commit: 2596aa106bc7}
  - {by: okf-wiki/deepseek, at: 2026-12-20T17:04:39Z, commit: 17309c094cf7}
  - {by: okf-wiki/unknown, at: 2026-12-21T14:44:49Z, commit: 9aba8d896b5f}
sources:
  - {id: s1, resource: modules/pr-flow/skills/pr-flow/pr-flow.py, title: sh() raises _Gone when its cwd vanished; cmd_watch carries on by PR URL; main() exits 2 when no URL is known}
  - {id: s2, resource: "session report 2026-09-16, BetterPostgresCheckpointer #135 during the python-template v0.25.0 rollout", title: watch died silently after a manual worktree remove}
  - {id: s3, resource: "commit:f4de61d", title: "PR 304, pr-flow 0.2.48: survive a removed worktree"}
---

# pr-flow watch crashes when its worktree is removed mid-poll

## Symptom (before 0.2.48)

A background `pr-flow watch ... | tail` ended with exit 0 but never printed its
`pr-flow: watch <verdict> <url>` line. The real output was a Python traceback ending in
`FileNotFoundError` for the worktree path.[^s2]

## What fails (before 0.2.48)

`cmd_watch` took `Path.cwd()` (the PR worktree) and every poll ran `gh` and `git`
through `sh()` with that path as cwd. Once the directory was gone, `subprocess.run`
raised `FileNotFoundError`; the poll loop caught only `Fail` and `TimeoutExpired`, so the
process exited 1. Piped through `tail`/`head`, the status was the last command's 0, so
a red CI went unreported.[^s1][^s2]

## What works (0.2.48+)

PR 304 fixed this.[^s3] `sh()` raises `_Gone` when its cwd has vanished. `cmd_watch`
catches `_Gone` in the poll loop: once the PR URL is known it warns `<cwd> was removed;
watching <url> from <main checkout>`, switches to the main checkout and carries on by
URL.[^s1] If no URL is known yet, `main()` exits 2 with `<path> was removed while
pr-flow ran in it; run it again from the main checkout`.

Still true: judge a watch by its `pr-flow: watch <verdict>` line, never by an exit code
that came through a pipe; if unsure, re-check with `gh pr checks <n>`.

Inferred: teardown run from a watch whose worktree was removed mid-poll still needs
the verdict line first; confirm by running `pr-flow teardown` from such a watch.

## Why

Polling from the worktree is how watch resolves the branch, the repo and the pushed
head (`repo_ctx(cwd)`, `pushed_head(cwd, branch)`). 0.2.48 re-points the watch at the
main checkout and the PR URL once the worktree disappears, instead of failing.

## Verify

- `modules/pr-flow/skills/pr-flow/pr-flow.py` :: /subprocess\.run\(\[str\(a\) for a in args\], cwd=cwd, text=True, capture_output=True, timeout=timeout,/ => 1
- `modules/pr-flow/skills/pr-flow/pr-flow.py` :: `except (Fail, subprocess.TimeoutExpired) as e:`
- `modules/pr-flow/skills/pr-flow/pr-flow.py` :: `os.chdir(ctx.main_root)  # never end as a process whose cwd was just removed`
- `modules/pr-flow/skills/pr-flow/pr-flow.py` :: `except _Gone:`
- `modules/pr-flow/skills/pr-flow/pr-flow.py` :: /except \(Fail, subprocess\.TimeoutExpired, OSError\)/ => 0
