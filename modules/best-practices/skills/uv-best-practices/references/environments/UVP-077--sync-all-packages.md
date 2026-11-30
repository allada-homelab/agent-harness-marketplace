---
type: Best-Practice Rule
title: In a workspace, `uv sync --all-packages` installs every member; bare `uv sync` does not
description: In a workspace, bare `uv sync`/`uv run` act on the root only; use `--all-packages` or `--package`.
tags: [workspaces, monorepo]
x-bp-when: workspace
---

**What.** At a workspace root, `uv sync` installs the root package and
its dependencies only. A member the root doesn't depend on is left out,
and because sync is exact by default, a later bare `uv sync` removes a
member installed earlier. Use `uv sync --all-packages` to install every
member into the shared `.venv`, or `--package <name>` for one; `uv run`
and `uv export` take the same flags.

**Why.** The lockfile covers the whole workspace (`uv lock` "operates on
the entire workspace at once"), so it is easy to assume sync does too. In
uv 0.13.5, with a root and an independent member `memb`, `uv sync
--locked` installed only `ws`; `uv sync --locked --all-packages`
installed `ws` and `memb`; a following bare `uv sync --locked` uninstalled
`memb` again. Tests that import a member then fail with
`ModuleNotFoundError` in CI but pass on a machine that last ran
`--all-packages`.
Source: https://docs.astral.sh/uv/concepts/projects/workspaces/

> `uv lock` operates on the entire workspace at once, while `uv run` and `uv sync` operate on the workspace root by default, though both accept a `--package` argument

**How.**

```bash
uv sync --locked --all-packages          # CI: every member, from the lockfile
uv run --all-packages pytest             # keeps the members installed while running
```

**When NOT to apply.** Workspaces whose root depends on every member
already get them all from bare `uv sync`. Per-member CI jobs use
`--package` instead (UVP-069).
