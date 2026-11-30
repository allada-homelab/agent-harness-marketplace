---
type: Best-Practice Rule
title: Unattended `claude -p` runs bound permissions, turns, budget, and output
description: Unattended `claude -p` runs use `--bare`, `--permission-mode dontAsk`, explicit `--allowedTools`, `--max-turns`, `--max-budget-usd`, and `--output-format json --json-schema`.
tags: [permissions, resource-limits, ci]
x-bp-when: hooks
---

**What.** Run unattended / CI `claude -p` jobs with
`--permission-mode dontAsk`, an explicit `--allowedTools` list, hard caps
(`--max-turns` and `--max-budget-usd`), `--bare` (to skip personal user
settings, plugins, and auto memory for reproducibility), and
`--output-format json --json-schema` when downstream scripts parse the
output.

**Why.** `dontAsk` auto-denies anything that would prompt (outside reads
and approved tools) so CI never hangs waiting for a human. Without
`--max-turns` and `--max-budget-usd`, a stuck agentic loop can burn tokens
until the job times out. Without `--bare`, developer machine configs and
auto memory leak into automation and break determinism.

**How.**

```bash
claude -p "Run the tests and summarize failures" \
  --bare \
  --permission-mode dontAsk \
  --allowedTools "Bash(npm test)" "Read" \
  --max-turns 10 \
  --max-budget-usd 1.00 \
  --output-format json \
  --json-schema '{"type":"object","properties":{"passed":{"type":"boolean"},"failures":{"type":"array","items":{"type":"string"}}},"required":["passed","failures"]}'
```

**When NOT to apply.** Interactive terminal sessions where a human approves
prompts and watches progress; omit `--bare` only if the headless job
intentionally relies on project `.claude/` hooks or skills.
