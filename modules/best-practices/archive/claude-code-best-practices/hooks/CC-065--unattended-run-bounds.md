---
type: Best-Practice Rule
title: Unattended `claude -p` runs bound permissions, turns, budget, and output
description: Unattended `claude -p` runs use `--bare`, `--permission-mode dontAsk`, explicit `--allowedTools`, `--max-turns`, `--max-budget-usd`, and `--output-format json --json-schema`.
tags: [permissions, resource-limits, ci]
x-bp-when: headless
generated: {by: "agent:claude-code", at: "2026-12-21T11:41:31.045569Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T11:40:24.827140Z", x-bp-against: "claude-code 2.1.353 (fbe9d926ef10)"}
  - {by: "agent:claude-code", at: "2026-12-21T11:41:31.045569Z", x-bp-against: "claude-code 2.1.353 (fbe9d926ef10)"}
---

**What.** Run unattended / CI `claude -p` jobs with
`--permission-mode dontAsk`, an explicit `--allowedTools` list (one comma-separated value of complete rules), hard caps
(`--max-turns` and `--max-budget-usd`), `--bare` (to skip personal user
settings, plugins, and auto memory for reproducibility), and
`--output-format json --json-schema` when downstream scripts parse the
output.

**Why.** `dontAsk` auto-denies anything that would prompt (outside reads
and approved tools) so CI never hangs waiting for a human. Without
`--max-turns` and `--max-budget-usd`, a stuck agentic loop can burn tokens
until the job times out. Without `--bare`, developer machine configs and
auto memory leak into automation and break determinism. `--allowedTools` is
variadic: a prompt written after it is read as another tool name, so put the
prompt first and give the list as one value. Several values stopped the
launch in 2.1.333, partly reverted in 2.1.337:

Source: https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md
> Changed `--allowedTools` and `--tools` to stop the launch on some lists given as several values; put the list in one value, such as `--allowedTools "Read,Edit,Write"`

Observed on Claude Code 2.1.353: `claude -p --allowedTools "Bash(npm test)" "Read" "hi there"` and the
comma form with the prompt last both stop with `"hi there" was read as a value of --allowedTools, not as a prompt`;
with the prompt before the flag, both forms start normally.

**How.**

```bash
claude -p "Run the tests and summarize failures" \
  --bare \
  --permission-mode dontAsk \
  --allowedTools "Bash(npm test),Read" \
  --max-turns 10 \
  --max-budget-usd 1.00 \
  --output-format json \
  --json-schema '{"type":"object","properties":{"passed":{"type":"boolean"},"failures":{"type":"array","items":{"type":"string"}}},"required":["passed","failures"]}'
```

**When NOT to apply.** Interactive terminal sessions where a human approves
prompts and watches progress; omit `--bare` only if the headless job
intentionally relies on project `.claude/` hooks or skills.
