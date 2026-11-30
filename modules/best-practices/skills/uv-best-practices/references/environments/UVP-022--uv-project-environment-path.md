---
type: Best-Practice Rule
title: Set `UV_PROJECT_ENVIRONMENT` to an absolute path scoped to one project
description: Set `UV_PROJECT_ENVIRONMENT` to an absolute path for one project only, never a system prefix.
tags: [dev-environment, configuration]
x-bp-when: env-overrides
---

**What.** `UV_PROJECT_ENVIRONMENT` redirects where uv creates and
syncs the project venv. When you need this — Docker, custom CI
layouts, anything that doesn't want `.venv/` at the project root —
use an **absolute** path.

```bash
# good — absolute path, unambiguous
export UV_PROJECT_ENVIRONMENT=/app/.venv

# bad — relative path
export UV_PROJECT_ENVIRONMENT=.venv-special
```

**Why.** A relative path resolves against the *workspace root* uv
discovers, not the current directory. So where the venv lands depends
on which `pyproject.toml` uv finds, which is easy to misread in a
nested repo or a Docker build with a moving `WORKDIR`. An absolute path
is unambiguous. The opposite trap: one absolute path shared across
several projects is overwritten by each project's `uv sync` (the docs
recommend the setting only for a single project in CI or Docker).
Worse, if the path points at a *system* prefix (`/usr/local`), uv's
"remove extraneous packages by default" behavior will start deleting
from the system Python. The docs explicitly warn: "Using `uv sync` on system environments is risky,
as it removes extraneous packages by default and may leave the
system broken." ([config docs](https://docs.astral.sh/uv/concepts/projects/config/#project-environment-path))

**How.**

```bash
# CI step that runs across multiple projects
for proj in packages/*; do
  pushd "$proj"
  UV_PROJECT_ENVIRONMENT="$(pwd)/.venv" uv sync --locked
  popd
done
```

For setting `UV_PROJECT_ENVIRONMENT` inside container builds (including
the system-Python caveats), see
[UV-007](../../../containers-best-practices/references/uv-python/UV-007--uv-python-downloads.md)
in `containers-best-practices`.

**When NOT to apply.** Don't set `UV_PROJECT_ENVIRONMENT` at all if
you're happy with the default `.venv/` next to `pyproject.toml`.
The variable exists for non-default layouts; setting it
unnecessarily is just one more thing that can go wrong. To make uv
respect an already-activated `VIRTUAL_ENV` instead of pinning a fixed
path, use `--active` (see UVP-068).
