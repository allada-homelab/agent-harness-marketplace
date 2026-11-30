---
type: Best-Practice Rule
title: Set `no-build = true` (`UV_NO_BUILD=1`) in hardened CI and production to forbid sdist execution
description: Set `no-build = true` (`UV_NO_BUILD=1`) in hardened CI and production to forbid third-party sdist `setup.py` execution.
tags: [supply-chain, ci]
x-bp-when: ci
---

**What.** When all third-party dependencies provide pre-built wheels for
your target platforms, forbid source-distribution builds in CI and
production with `UV_NO_BUILD=1` (`--no-build`) or `[tool.uv] no-build = true`.
First-party project and workspace packages are still built; only
third-party sdist builds are blocked.

**Why.** Building a third-party sdist executes arbitrary Python code
(`setup.py` or a PEP 517 build backend) on the build machine with full
access to CI environment variables and the filesystem:

1. **Supply-chain code execution.** Compromised packages frequently
   publish a wheel-less sdist (or omit wheels for one platform) so
   `setup.py` executes during `sync` or `install`. Blocking sdist builds
   eliminates install-time code execution from third-party packages.
2. **Hidden compiler and build-backend variance.** An unexpected sdist
   fallback (e.g. a new Python minor version before a dependency ships
   wheels) silently invokes `gcc`/`cargo` or fails unpredictably on
   minimal runners instead of failing fast with a clear "no wheel
   available" error.

Note from `uv sync --help`: when `--no-build` is enabled, uv still
builds first-party workspace/project packages and editable requirements
(so `--no-editable` per UVP-020 remains important in production), and
reuses any already-cached wheels from earlier builds.

**How.**

```yaml
# Hardened CI / production deploy — refuse third-party sdist builds
env:
  UV_NO_BUILD: "1"
steps:
  - run: uv sync --locked --no-dev --no-editable
```

Or enforce it across the project in `pyproject.toml`:

```toml
# pyproject.toml
[tool.uv]
no-build = true
```

If one third-party dependency genuinely ships no wheel for your platform,
apply `no-build-package` selectively or constrain build backends with
`build-constraint-dependencies` (UVP-097) instead of leaving sdist
builds open globally:

```toml
[tool.uv]
no-build-package = ["cryptography", "pydantic-core"]
```

**When NOT to apply.** Projects that intentionally compile third-party
dependencies from source (e.g. custom C/CUDA flags or a package that
only publishes sdists). In those environments, constrain build backends
with `build-constraint-dependencies` (UVP-097) and pre-build internal
wheels in an isolated stage.
