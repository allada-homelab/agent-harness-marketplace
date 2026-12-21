---
type: Best-Practice Rule
title: Injected commands are deterministic, fast and pre-approved
description: Injected commands are deterministic, fast and pre-approved; a failure aborts the invocation.
tags: [performance, permissions]
x-bp-when: skills
generated: {by: "agent:claude-code", at: "2026-12-21T11:41:31.045569Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T11:39:17.220436Z", x-bp-against: "claude-code 2.1.353 (fbe9d926ef10)"}
  - {by: "process:rules-sweep", at: "2026-12-21T11:39:28.226880Z", x-bp-against: "claude-code 2.1.353 (fbe9d926ef10)"}
  - {by: "agent:claude-code", at: "2026-12-21T11:41:31.045569Z", x-bp-against: "claude-code 2.1.353 (fbe9d926ef10)"}
---

**What.** Dynamic context injection (an exclamation mark immediately
followed by a backticked command, which runs before Claude sees the
skill) uses only commands that are deterministic, finish well within the
Bash tool's 2-minute timeout, and are pre-approved — `allowed-tools` is
the recommended way. Append `|| true` to a check that is expected to fail
with exit code 2 or higher. Don't interpolate arguments into an injected
command: in `claude -p` and piped runs, an injected line that uses
arguments beyond one plain word is not run but left for Claude to run;
pass trusted values in the prompt instead.

**Why.** Outside auto mode, a command whose permission check isn't
"allow" aborts the whole invocation; in auto mode it does too inside a
forked skill that sets `agent`. With the default `bash` shell any
non-zero exit fails the invocation — except exit 1 from search and
comparison commands, which counts as a normal result. A command killed at
the timeout also aborts it. In `claude -p` with text or JSON output, an
invocation that can't build its prompt (for example, its injected command
fails) exits with status 1, so CI can gate on it; gate on the exit status,
not on the JSON `is_error`, which stays false.

**How.** Inject `git status --short` and similar fast, read-only
commands, each matched by an `allowed-tools` pattern.

Source: https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md
> Changed `claude -p` with text or JSON output to exit with status 1, not 0, when a skill or custom command can't build its prompt, such as when its shell command fails

The argument-bearing behavior is from the 2.1.348 changelog entry (line 432;
not quoted here because its text contains the injection sequence).

Observed on Claude Code 2.1.353: `claude -p '/failinj'` on a skill whose
injected command is `false` printed "Shell command failed for pattern" and
exited 1, while the JSON reported `is_error` false and subtype
`success`. The argument-bearing case needs a model turn and was not run
live.

**When NOT to apply.** Skills with no injected commands, or portable skills
that must run on harnesses without Claude Code's dynamic command injection.
