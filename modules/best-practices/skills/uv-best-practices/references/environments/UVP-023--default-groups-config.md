---
type: Best-Practice Rule
title: Configure `default-groups` deliberately
description: Configure `default-groups` deliberately; bare `uv sync` installs `dev` unless you pass `--no-dev` or `--no-default-groups`.
tags: [dependencies, configuration]
---

**What.** `[tool.uv] default-groups` controls which `[dependency-groups]`
get installed when you run `uv sync` (or `uv run`) without explicit
`--group` / `--no-group` flags. The default is `["dev"]` — meaning
bare `uv sync` installs the `dev` group.

**Why.** Two failure modes from leaving it unconsidered:

1. **Production accidentally installs dev deps.** A deploy script that runs `uv sync --locked` (without `--no-dev` or `--no-default-groups`) installs the `dev` group. This is a quiet bug — the deploy "works," but the image is bloated by pytest + ruff + mypy and any of their transitives. The fix is *either* `--no-dev` at the call site (UVP-020) *or* a deliberate `default-groups` config.
2. **New contributors don't get expected groups.** If you have a `test` group that you expect everyone to install, but `default-groups = ["dev"]` doesn't include it, a fresh `uv sync` leaves `test` uninstalled. Newcomers fail to run tests and don't know why.

The right shape depends on your project:

```toml
# Default — dev group only
[tool.uv]
default-groups = ["dev"]

# Multi-group expectation — every contributor needs both
[tool.uv]
default-groups = ["dev", "test"]

# All groups by default — heavy but simplest mental model
[tool.uv]
default-groups = "all"

# Nothing by default — production-first, opt-in dev
[tool.uv]
default-groups = []
```

**How.** Decide based on your team's expected developer workflow:

- **Hobby project / small team**: `default-groups = ["dev"]` (default) is fine. Bare `uv sync` gives you what you need.
- **Multi-group, team workflow**: `default-groups = ["dev", "test"]` or similar. Document in CONTRIBUTING.md that bare `uv sync` is the right starting point.
- **Deploy-first**: `default-groups = []`. Bare `uv sync` installs only project deps. Developers opt in: `uv sync --group dev`. Forces explicit deploy steps.

To override the configured default groups for a single command without
editing `pyproject.toml` — e.g. a production-image build in CI — set
`UV_NO_DEFAULT_GROUPS=1` in the environment (equivalent to
`--no-default-groups`).

The flag mapping:

- `--no-dev` = `--no-group dev`. Targets one group.
- `--no-default-groups` = excludes everything in `default-groups`.
- `--all-groups` = includes every group regardless of config.
- `--group <name>` = adds a group not in `default-groups`.

**When NOT to apply.** Solo single-person projects with one group
(`dev`) — the default works fine; don't over-configure. The rule
applies once you have multiple groups or multiple contributors with
different expected setups.
