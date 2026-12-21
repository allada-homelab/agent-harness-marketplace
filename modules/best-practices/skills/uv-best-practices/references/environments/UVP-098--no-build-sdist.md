---
type: Best-Practice Rule
title: Set `no-build = true` (`UV_NO_BUILD=1`) in hardened CI and production to forbid sdist execution
description: Set `no-build = true` (`UV_NO_BUILD=1`) in hardened CI and production to forbid third-party sdist `setup.py` execution; `uv pip` honors it only from uv 0.14.0.
tags: [supply-chain, ci]
x-bp-when: ci
generated: {by: "process:rules-sweep", at: "2026-12-21T11:32:14.563378Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T11:32:14.563378Z", x-bp-against: "uv 0.14.0 (5fa93ac02c84)"}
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

Before uv 0.14.0, `uv pip install`, `sync` and `compile` ignored
`UV_NO_BUILD`, `UV_NO_BINARY` and their `_PACKAGE` forms, so the env var
did nothing for a step (or a wrapping tool) that calls `uv pip`.

Source: https://github.com/astral-sh/uv/blob/5fa93ac02c84eea0a6dd6eb672562b94d79a75a6/CHANGELOG.md

> Previously, `uv pip install`, `uv pip sync`, and `uv pip compile` ignored `UV_NO_BUILD` and `UV_NO_BINARY` and their per-package counterparts, `UV_NO_BUILD_PACKAGE` and `UV_NO_BINARY_PACKAGE`. Now, these commands honor the same environment variables as `uv sync` and `uv run`.

Observed on uv 0.14.0: `UV_NO_BUILD=1 uv pip install docopt==0.6.2` (an
sdist-only package) fails with "Wheels are required for `docopt` because
building from source is disabled for all packages (i.e., with
`--no-build`)". On uv 0.13.8 the same command printed `Built
docopt==0.6.2` and installed it: the variable was ignored.

**How.**

```yaml
# Hardened CI / production deploy — refuse third-party sdist builds
env:
  UV_NO_BUILD: "1"
steps:
  - run: uv sync --locked --no-dev --no-editable
```

If CI also runs `uv pip` steps and may use uv older than 0.14.0, pin
uv to 0.14.0 or newer (UVP-080) or pass the flag explicitly, which every
uv version honors (observed on 0.13.8 and 0.14.0: `uv pip install
--only-binary :all:` refuses the same sdist):

```bash
uv pip install --only-binary :all: -r requirements.txt   # no source builds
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
