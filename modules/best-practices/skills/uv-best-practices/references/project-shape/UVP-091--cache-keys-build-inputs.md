---
type: Best-Practice Rule
title: Declare `[tool.uv] cache-keys` for build inputs outside `pyproject.toml`, and keep `pyproject.toml` in the list
description: Declare `[tool.uv] cache-keys` for build inputs outside `pyproject.toml`, and keep `pyproject.toml` in the list.
tags: [caching, build-performance]
x-bp-when: packaged
---

**What.** When a packaged project's metadata or build output depends
on inputs other than `pyproject.toml`, `setup.py` and `setup.cfg` — a
`dynamic` version from git (setuptools-scm, hatch-vcs), dependencies
read from a requirements file, or compiled sources — list those inputs
in `[tool.uv] cache-keys`. Setting `cache-keys` replaces the defaults,
so keep `{ file = "pyproject.toml" }` in the list.

**Why.** By default uv rebuilds and reinstalls a local project (e.g.
an editable install) only when `pyproject.toml`, `setup.py` or
`setup.cfg` changes, or when a `src` directory is added or removed
([uv docs — dynamic metadata](https://docs.astral.sh/uv/concepts/cache/#dynamic-metadata)).
Anything else goes stale silently. With setuptools reading
dependencies from `requirements.txt`, adding `anyio` to that file and
running `uv sync` printed `Requirement already installed` and never
installed `anyio`; after adding the file to `cache-keys`, the next
`uv sync` rebuilt the metadata and installed it. The workaround
people reach for, `--reinstall`, has to be remembered on every change.

**How.**

```toml
[tool.uv]
# version from setuptools-scm / hatch-vcs: rebuild on every commit (add tags = true if tags feed the version)
cache-keys = [{ file = "pyproject.toml" }, { git = { commit = true } }]

# dependencies read from a requirements file
# cache-keys = [{ file = "pyproject.toml" }, { file = "requirements.txt" }]
```

`uv init --build-backend maturin` or `scikit-build-core` already
writes `cache-keys` for common source file types
([uv docs — creating a project](https://docs.astral.sh/uv/concepts/projects/init/));
extend that list rather than replacing it. `cache-keys` affects only
the project whose `pyproject.toml` declares it, so in a workspace set
it in each member that needs it.

**When NOT to apply.** A project with static metadata and no compiled
code: an editable install already sees source edits, and the defaults
cover the files that change its metadata. A project with no build
system is never built, so there is nothing to cache.
