---
type: gotcha
title: Untrusted worktree agent CLIs need more than a permission mode
description: A permission mode alone does not isolate an agent CLI run on untrusted PR content; claude -p and codex exec need extra flags, and agy runs unisolated by decision.
tags: [claude-p, injection, worktree]
generated: {by: okf-wiki/opus, at: 2026-12-26T21:01:28Z}
verified:
  - {by: okf-wiki/opus, at: 2026-12-26T16:46:22Z, commit: 49dbae6b2aa4}
  - {by: okf-wiki/unknown, at: 2026-12-26T20:59:58Z, commit: 913cddeac1c6}
  - {by: okf-wiki/unknown, at: 2026-12-26T21:00:06Z, commit: 913cddeac1c6}
  - {by: okf-wiki/opus, at: 2026-12-26T21:01:10Z, commit: 913cddeac1c6}
  - {by: okf-wiki/opus, at: 2026-12-26T21:01:28Z, commit: 913cddeac1c6}
sources:
  - {resource: https://code.claude.com/docs/en/permission-modes, id: s1}
  - {resource: https://code.claude.com/docs/en/permissions, id: s2}
  - {resource: https://code.claude.com/docs/en/settings-reference, id: s3}
  - {resource: https://code.claude.com/docs/en/cli-reference, id: s4}
  - {resource: https://developers.openai.com/codex/noninteractive, id: s5}
  - {resource: https://developers.openai.com/codex/config-reference, id: s6}
  - {resource: "agy 1.5.29 local probe, 2026-12-12 (dual_review.sh agy_worktree_execs)", id: s7}
  - {resource: "agy 1.6.4 local runs, 2026-12-26 (dual_review.sh stream-json reviews; timeout kill; read_file events)", id: s8}
---

# Untrusted worktree agent CLIs need more than a permission mode

## Symptom

A reviewer on a PR worktree under `bypassPermissions` with a deny-list let `curl` reach example.com and read a planted secret file outside the worktree (local repro, 2026-10-09). Switching only the permission mode would not close the read path.

## What fails

Claude `dontAsk` auto-runs built-in read-only Bash (`cat`, `head`, read-only git) on any path [^s1][^s2]. It also honors allow rules from the user's settings and the worktree's own `.claude/settings.json`, and a project skill's `allowed-tools` is not gated by workspace trust in `-p` runs.

Codex's read-only sandbox is network-off, but app/connector traffic and MCP tool calls are not governed by it [^s5][^s6]. User config brings MCP servers, and a trusted project's `.codex/` execpolicy rules can run commands outside the sandbox.

## What works

Claude: `--permission-mode dontAsk`, `--settings '{"permissions":{"blockReadsOutsideWorkingDirectories":true}}'` [^s3], `--setting-sources ""`, `--strict-mcp-config`, `--tools "Read,Grep,Glob,Bash"` (drops Skill, WebFetch and Agent) [^s4], and an `--allowedTools` list that admits Bash only for `git diff|show|log|blame`. Readable dirs are the run dir plus, for this side only, any optional context repos passed as `--add-dir`. Repro: denied `curl`, `cat` and Read on the secret; `git log` and worktree reads still worked.

Codex: `--ignore-user-config`, `--ignore-rules`, `-c approval_policy="never"`, `-c features.apps=false`, `-c web_search="disabled"`, `-c shell_environment_policy.inherit="core"` [^s6]. A bogus value for these keys is rejected at config load, but a misspelt key is ignored without a word: check a new one with `codex debug prompt-input`, which prints what the model would see and makes no model call. `-c skills.include_instructions=false` keeps the user's skills list out; that saves tokens and isolates nothing. The sandbox is `read-only` only when bubblewrap works; inside a container the script falls back to `danger-full-access` (so the flags above are the only isolation there), and on a host without bubblewrap it refuses to start rather than fall back.

agy: `dual_review.sh` runs `agy -p --dangerously-skip-permissions --disable-slash-commands --output-format stream-json --json-schema <file>` with `--add-dir <run dir>` and no `--sandbox`; `prepare` and `dual-review check` warn that nothing confines it. On `agy 1.5.29` (observed 2026-12-12), `--sandbox --dangerously-skip-permissions` with `enableTerminalSandbox: true` still let a `run_command` `touch ~/.cache/agy-sbx-probe-file` succeed [^s7]. That write test was not repeated on 1.6.4. On `agy 1.6.4` (observed 2026-12-26, shared server 1.6.1), five real review rounds ran and the event shapes matched 1.5.29: `step_update` (`state` DONE, `step_type` tool, `tool_name` read_file/run_command/grep_search/list_dir/find_by_name; run_command output begins "Command exited with code N") and a final `result` event (`.result.status` "SUCCESS", `.result.structured_output`) [^s7][^s8]. When `timeout 25` killed `agy -p` during a 45-second shell loop, the loop ended within a second, both attached to the shared server and with `--no-server`, so a timed-out review leaves no command running [^s8]. Read events do not show what the model saw: a `read_file` output is only "<N> lines, <M> bytes" of the whole file, whatever range was asked, while the model gets at most 800 lines from StartLine ("Showing lines 101-900 of 9000"). Recover what it saw only from the requested range plus that cap [^s8]. David decided on 2026-12-12 to leave agy unisolated, keeping the user's agy MCP servers, web and browser tools, and declined a `--settings` permission-deny lockdown; do not re-propose it without a new reason.
## Why

The permission mode only governs prompts. Read-only built-ins, workspace settings and skills, user config and app or MCP traffic sit outside it; stripping them keeps a PR's content from steering the reviewer. For agy, `--sandbox` did not confine writes (1.5.29) and no working isolation flags were found, so its run is unisolated by decision.

## Verify

- `modules/dual-agent-pr-review/skills/dual-agent-pr-review/scripts/dual_review.sh` :: `launch_claude`
- `modules/dual-agent-pr-review/skills/dual-agent-pr-review/scripts/dual_review.sh` :: `codex_sandbox_mode`
- `modules/dual-agent-pr-review/skills/dual-agent-pr-review/scripts/dual_review.sh` :: `agy_worktree_execs`
