---
type: gotcha
title: Bulk claude -p calls pay for unused cache writes and can slip onto paid credits
description: "claude -p over many large one-shot prompts: set DISABLE_PROMPT_CACHING=1 (41% cheaper) and read stream-json events, because an API key, paid credits or a usage limit do not fail loudly."
tags: [claude-p, cost]
generated: {by: okf-wiki/opus, at: 2026-12-24T00:13:30Z}
verified:
  - {by: okf-wiki/opus, at: 2026-12-24T00:13:30Z, commit: d9e64aa9e38c}
sources:
  - {id: s1, resource: modules/agent-transcripts/skills/transcript-mine/mine.py, title: the reader that makes these calls}
---

# Bulk claude -p calls pay for unused cache writes and can slip onto paid credits

## Symptom

A script sends many large, unrelated prompts through `claude -p`. It costs more than the
token count explains, or it is paid by something other than the user's plan, and no exit
code says so.

## What fails

- The default prompt cache: Claude Code writes each prompt to the 1-hour cache at twice the
  input price, and a one-shot call never reads it back.
- Trusting `subtype`: a usage limit comes back with `subtype: "success"`. Only `is_error`
  and `api_error_status` tell, and the text is in `result`.
- `ANTHROPIC_API_KEY` in the environment: `-p` always uses it before the plan, without a word.
- `CLAUDE_CODE_RETRY_WATCHDOG` in the environment: the call waits for the limit to reset
  instead of returning.
- `--safe-mode` and `--setting-sources ""` against an administrator's plugin: it still loads
  and its SessionStart hook still runs.

## What works

- `DISABLE_PROMPT_CACHING=1`: 0 cache tokens, input at the plain price. For 1.64M characters
  on Sonnet, computed from the calls' token counts: $1.97 instead of $3.38.[^s1]
- Before the first call, `claude auth status` (JSON). The plan pays only when `authMethod` is
  `claude.ai` and `subscriptionType` is set; a key gives `api_key`, a token `oauth_token`, a
  cloud provider `third_party`.
- `--output-format stream-json --verbose`: a `rate_limit_event` carries
  `rate_limit_info.isUsingOverage`, true once paid credits are used. The field is not in the
  docs. It comes with the call, so that call is already charged: run calls one at a time.
- A usage limit differs from any other failed call by `rate_limit_info.status`: `rejected`.
  The credits flag can be set on such a call too, so test for the limit first.
- Keep an extraction prompt near 100K tokens. Six Sonnet calls each returned 51 to 56
  findings, whether they held 465K or 684K characters; the same text in two halves gave 68.

## Why

Interactive sessions re-read their prefix every turn, so the cache default pays there. The
flags for a clean, tool-less call are in
[the controlled-run recipe](./claude-p-controlled-skill-runs.md). Measured 2026-12-23 on Claude
Code 2.1.357. `isUsingOverage: true` and `status: rejected` were not observed: they are read
from the field notes inside the CLI.

## Verify

- `modules/agent-transcripts/skills/transcript-mine/mine.py` :: `DISABLE_PROMPT_CACHING`
- `modules/agent-transcripts/skills/transcript-mine/mine.py` :: `isUsingOverage`
- `modules/agent-transcripts/skills/transcript-mine/mine.py` :: `"rejected"`
