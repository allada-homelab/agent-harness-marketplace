---
type: Best-Practice Rule
title: "`uv sync --locked` in CI; bare `uv sync` silently re-resolves"
description: "`uv sync --locked` in CI; bare `uv sync` silently re-resolves."
tags: [lockfile, ci, reproducibility]
x-bp-when: ci
---

**What.** In CI, every `uv sync` invocation gets the `--locked` flag:

```yaml
- run: uv sync --locked              # good — fails loudly if lockfile is stale
- run: uv sync --locked --all-extras --dev  # also good — explicit groups
- run: uv sync                       # BAD — silently re-resolves if pyproject drifted
```

**Why.** This is the most common CI footgun in uv projects (open
issue [uv#12372](https://github.com/astral-sh/uv/issues/12372)
requests `--locked` become the default for exactly this reason).

The failure mode is sneaky:

1. A developer adds a dependency to `pyproject.toml`.
2. They forget to run `uv lock` (or run `uv add` but the lockfile update doesn't make it into the commit).
3. CI runs `uv sync` (no `--locked` flag).
4. uv sees `pyproject.toml` has changed, **silently regenerates the lockfile in CI**, installs whatever the resolver picked, and runs tests against that.
5. Tests pass. The PR merges. The committed `uv.lock` is stale.
6. The next developer's `uv sync --locked` locally fails with "lockfile is out of date." Production deploys, depending on the deploy pipeline's flags, may install yet a third version.

`--locked` catches the missing-lock-update at step 4 by failing the
CI job. Loudly. Which is what you want.

**How.**

```yaml
# every CI step that touches the environment
- run: uv sync --locked --dev
- run: uv run pytest

# verify the lockfile is current as a separate explicit step (optional, extra-strict)
- name: Verify lockfile is current
  run: uv lock --check
```

`uv lock --check` does the validation without syncing — useful when
you want to gate "is the lockfile current" as a pre-step before
spending time on the rest of the install.

For multi-stage workflows (lint job + test job + build job, each
syncing), use `--locked` on every sync. The validation is cheap.

**When NOT to apply.** Local dev shells where you genuinely want
auto-relock when iterating on pyproject.toml. CI is *never* one of
those cases.
