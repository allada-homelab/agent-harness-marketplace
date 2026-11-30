---
type: Best-Practice Rule
title: One ruff config per scope; a nested config must `extend` the root
description: "One ruff config per scope: ruff never merges configs (closest wins), so every nested `[tool.ruff]` / `ruff.toml` / `.ruff.toml` sets `extend` to the root config."
tags: [linting, configuration]
x-bp-when: ruff
---

**What.** Keep one ruff config at the repository root. Every nested
config — a sub-package `pyproject.toml` with a `[tool.ruff]` table, a
`ruff.toml`, or a `.ruff.toml` — sets `extend` to the root config, so
it inherits the root's settings and overrides only what differs.

**Why.** Ruff does not merge configs. For each file, the closest config
wins and every parent config is ignored
([Config file discovery](https://docs.astral.sh/ruff/configuration/#config-file-discovery)).
In one directory, `.ruff.toml` beats `ruff.toml`, which beats
`pyproject.toml`. A sub-package `pyproject.toml` that adds a
`[tool.ruff]` table for one setting, or a stale `ruff.toml`, silently
drops the root's `select`, `ignore` and `target-version` for that
whole subtree. A `pyproject.toml` with no `[tool.ruff]` table is
skipped, so it does not cause this. On ruff 0.17.3, with a root
`select = ["S101"]`, a `sub/pyproject.toml` holding only
`[tool.ruff] line-length = 100` made `sub/` report the default set
(`F401`, `I001`) instead of `S101`. Adding `extend` restored `S101`.

**How.**

```toml
# packages/api/pyproject.toml
[tool.ruff]
extend = "../../pyproject.toml"   # inherit the root config
line-length = 100                 # override only what differs
```

Find configs that can shadow the root:

```bash
git ls-files '*ruff.toml'
git grep -l '^\[tool\.ruff' -- '*pyproject.toml'
```

**When NOT to apply.** A sub-tree that must not follow the root's
policy, such as vendored code with its own upstream config. There, a
standalone config is the intent; add a comment saying so.
