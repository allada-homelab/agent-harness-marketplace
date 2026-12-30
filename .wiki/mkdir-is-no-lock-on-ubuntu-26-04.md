---
type: gotcha
title: mkdir is no lock on Ubuntu 26.04
description: "mkdir as a lock lets two processes in on Ubuntu 26.04 (GitHub's ubuntu-latest), because uutils coreutils 0.10.0 hides the lost race; use `(set -C; : > \"$lock\")` instead."
tags: [ci, github-actions, testing]
generated: {by: okf-wiki/unknown, at: 2026-12-26T17:59:53Z}
verified:
  - {by: okf-wiki/unknown, at: 2026-12-26T17:59:53Z, commit: 6fd5db001820}
sources:
  - {id: s1, resource: https://github.com/allada-homelab/agent-harness-marketplace/actions/runs/51984596080/job/160728659171, title: "CI job on image ubuntu-26.04, version 20261214.36.1, with the two failed lines"}
  - {id: s2, resource: "mkdir (uutils coreutils) 0.10.0 in ubuntu:26.04 and GNU coreutils 9.4 in ubuntu:24.04, observed 2026-12-26 (maintainer session; no link)", title: "races of two processes for one lock, and the repeated part of the test"}
  - {id: s3, resource: https://github.com/uutils/coreutils/blob/0.10.0/src/uu/mkdir/src/mkdir.rs, title: "mkdir in 0.10.0: create_dir and line 342"}
  - {id: s4, resource: https://github.com/uutils/coreutils/blob/0.11.0/src/uu/mkdir/src/mkdir.rs, title: "the same match arm in 0.11.0, line 356"}
  - {id: s5, resource: https://github.com/uutils/coreutils/issues/13970, title: exits 0 despite EEXIST from the kernel under concurrent invocation (breaks mkdir-as-mutex)}
---

# mkdir is no lock on Ubuntu 26.04

## Symptom

A test with two parallel processes fails now and then on CI. `run_round.sh` failed "both sides keep --permission-mode dontAsk" and "both sides keep --tools Read,Grep,Glob,Bash": two stand-in processes wrote their arguments into one file, and their lines were mixed.[^s1]

A green rerun proves nothing: three runs of the whole suite did not show it. The affected part, repeated 120 times on ubuntu:26.04, failed 4 and 5 times per line.[^s2]

## What fails

`until mkdir "$f.lock"` around a write. Two processes that tried the same `mkdir` at once both succeeded in 519 of 600 tries on ubuntu:26.04 (uutils coreutils 0.10.0), and in 0 of 600 on ubuntu:24.04 (GNU coreutils 9.4).[^s2]

## What works

Create a file under noclobber, and remove it with `rm`:

```bash
until (set -C; : > "$lock") 2>/dev/null; do sleep 0.1; done
```

Both processes won it in 0 of 600 tries on either image, and the repeated test failed 0 times with it.[^s2]

Inferred: `flock` works too; racing two processes for it on ubuntu:26.04 would confirm it.

## Why

`mkdir` first looks whether the path exists, and fails if so. When another process creates the folder just after that look, the kernel refuses with EEXIST, but the arm `Err(_) if path.is_dir()` returns success.[^s3] So a single `mkdir` on an existing folder still fails as expected; only the race is wrong. It is reported upstream and closed.[^s5]

In 0.11.0 the arm reads `Err(_) if config.recursive && path.is_dir()`, so only `mkdir -p` takes it.[^s4]

Inferred: 0.11.0, the `mkdir` of macOS and Python's `os.mkdir` (which calls the kernel itself) are not affected; the same race run on each would confirm it.

## Verify

- `modules/dual-agent-pr-review/test/run_round.sh` :: `CLAUDE_ARGS_OUT.lock`
