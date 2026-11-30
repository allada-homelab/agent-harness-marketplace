---
type: Best-Practice Rule
title: Audit global tools with `uv tool list --outdated` / `--show-python`
description: Audit global tools with `uv tool list --outdated` / `--show-python`.
tags: [dependencies, supply-chain]
x-bp-when: tools
x-bp-requires: uv>=0.10.10
---

**What.** Two flags make `uv tool list` useful for maintenance:
`--outdated` (uv 0.10.10) shows which globally-installed tools have newer
releases on PyPI, and `--show-python` (uv 0.9.2) shows which interpreter
each tool's environment was built with.

**Why.** Without `--outdated`, the only way to learn a tool is stale is
to run `uv tool upgrade` and see if anything moves. Without
`--show-python`, tools installed before a Python minor upgrade keep
silently running on the old interpreter — `--show-python` reveals which
ones need `uv tool install --reinstall` to rebuild against the new
Python.

**How.**

```bash
uv tool list --outdated       # which global tools have updates?
uv tool list --show-python    # which interpreter does each use?
uv tool install --reinstall pre-commit   # rebuild against current Python
```

**When NOT to apply.** CI environments that install tools per-run (via
`uv tool install` in a step or `uvx`) — this is a local-developer
maintenance rule, not a CI one.
