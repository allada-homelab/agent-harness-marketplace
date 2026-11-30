---
type: Best-Practice Rule
title: Use `uv lock --upgrade-group <group>` to refresh one group in isolation
description: "`uv lock --upgrade-group <group>` refreshes one dependency group without touching others."
tags: [lockfile, dependencies]
x-bp-requires: uv>=0.11.4
---

**What.** `uv lock --upgrade-group <group>` (added in uv 0.11.4) upgrades
every package in one dependency group to its latest compatible version
without touching packages in other groups — more targeted than
`--upgrade` (everything) and less tedious than chaining
`--upgrade-package` per tool.

**Why.** "Refresh just the linting/test tools" previously meant either
`uv lock --upgrade` (too broad — it bumps production deps in the same
sweep, mixing risk levels in one diff) or a string of
`--upgrade-package ruff --upgrade-package mypy ...`. `--upgrade-group dev`
is the right surgical scope: dev-tooling churn stays out of the
production-dependency diff.

**How.**

```bash
uv lock --upgrade-group dev      # bump all dev deps, leave prod alone
uv lock --upgrade-group test
```

**When NOT to apply.** Production dependency bumps — use targeted
`uv lock --upgrade-package <name>` (UVP-012) for an explicit, reviewable
change, or a full `uv lock --upgrade` in a scheduled, reviewed PR.
`--upgrade-group` is primarily for dev/test maintenance.
