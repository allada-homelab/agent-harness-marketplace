---
type: gotcha
title: Python CLI signal handler must end the process, not raise
description: A Python CLI that raises in its SIGTERM/SIGINT handler can stay alive (exception lost in __del__, subprocess lock held); let the default signal end it from the handler, as pr-flow watch does.
tags: [pr-flow, watch, signals, exit-code]
generated: {by: okf-wiki/unknown, at: 2026-12-25T19:55:07Z}
verified:
  - {by: okf-wiki/unknown, at: 2026-12-25T19:55:07Z, commit: 8771a2895519}
sources:
  - {id: s1, resource: "pr-flow watch stops, CPython 3.10 to 3.14 (lock) and 3.10 to 3.15 (dropped exception), observed in maintainer sessions (no link)", title: stuck watch process after Ctrl-C then SIGTERM; stand-in gh stop test on macOS Python 3.12 and 3.14}
  - {id: s2, resource: https://github.com/allada-homelab/agent-harness-marketplace/pull/399, title: "pr-flow 0.8.3 fix; over 7,000 stops on macOS and Linux, none stuck (observed)"}
  - {id: s3, resource: modules/pr-flow/skills/pr-flow/pr-flow.py, title: "class method end: kill child, SIG_DFL, raise_signal, os._exit(128 + signum)"}
---

# Python CLI signal handler must end the process, not raise

## Symptom

A `pr-flow watch` that got Ctrl-C, then a SIGTERM from `software-factory land`, was still alive 16 minutes later, blocked in `lock_PyThread_acquire_lock` with a zombie child.[^s1] With a stand-in `gh` and nothing injected, about 1 in 1,000 stops got stuck on macOS Python 3.12 and 3.14. A stuck `watch --merge` could still merge.[^s1]

## What fails

A handler that raises (`sys.exit`, `KeyboardInterrupt`) can be lost. The handler ran inside `Popen.__del__`, where Python prints "Exception ignored" and goes on.[^s1] Or the signal landed while `Popen._wait` held `_waitpid_lock`, between `acquire(False)` and its `try`, and the watch waited on that lock for ever.[^s1] Ignoring further signals after the first (SIG_IGN) made it worse: only SIGKILL ended the process.[^s1]

## What works

In the handler, kill the child, set the signal back to `SIG_DFL`, call `signal.raise_signal(signum)`, then `os._exit(128 + signum)`.[^s3] Linux does not end process 1 of a container by a default signal, so the `_exit` stays.[^s2] Over 7,000 stops on macOS and Linux, none stuck.[^s2]

Cost: output still in stdout's buffer is lost on that exit. Lines that report an outside change need `flush=True`. A Python caller sees -15 instead of 143.[^s1]

## Why

The process ends inside the handler, so nothing returns into the frame that was interrupted. `test_a_signal_ends_the_watch_also_where_python_drops_an_exception` in `modules/pr-flow/test/test_watch_events.py` sends each of the three signals inside a `__del__`; it fails on a handler that raises.[^s2]

## Verify

- `modules/pr-flow/skills/pr-flow/pr-flow.py` :: `os._exit(128 + signum)`
