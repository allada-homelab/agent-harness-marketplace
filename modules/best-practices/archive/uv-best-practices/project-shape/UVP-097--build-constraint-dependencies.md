---
type: Best-Practice Rule
title: Constrain isolated PEP 517 build backends with `[tool.uv] build-constraint-dependencies`
description: Constrain isolated PEP 517 build backends (`setuptools`, `cython`, `wheel`) with `[tool.uv] build-constraint-dependencies`.
tags: [supply-chain, pinning]
---

**What.** When dependencies must be compiled from source distributions
(sdists), pin or bound the build-backend packages (`setuptools`,
`cython`, `wheel`, `hatchling`, `scikit-build-core`) using
`[tool.uv] build-constraint-dependencies` (in the `uv pip` interface:
`--build-constraints` / `UV_BUILD_CONSTRAINT`; `uv sync` has no such flag).

**Why.** `uv.lock` pins your project's runtime and dev dependencies,
not the ephemeral isolated build environments uv creates when building
a third-party sdist from source. Without build constraints:

1. **Unannounced build breakage on a frozen lockfile.** Even with
   `uv sync --locked`, a new major release of `setuptools` or `cython`
   uploaded to PyPI is pulled into the isolated PEP 517 build
   environment and can break an older sdist's `setup.py` overnight.
2. **Unconstrained supply-chain surface.** Build-time backends run
   arbitrary Python code during install. Constraining versions (and
   optionally requiring hashes via `require-build-hashes`) bounds what
   can execute during sdist builds.

Per UVP-092, `build-constraint-dependencies` is read **only** from the
workspace root's `pyproject.toml`, never from `uv.toml` or workspace
members.

**How.**

```toml
# root pyproject.toml
[tool.uv]
build-constraint-dependencies = [
  "setuptools>=77,<82",
  "cython>=3.0,<3.2",
  "wheel>=0.45,<1",
]
```

For stricter supply-chain verification (e.g. air-gapped or regulated
builds that cannot forbid sdists via UVP-098), install from an exported
requirements file through the `uv pip` interface, which takes a hashed
build constraints file and enforces hashes on build requirements
(`--require-build-hashes` is experimental; uv 0.13.8 warns on it):

```bash
uv export --locked --no-emit-project -o requirements.txt
uv pip sync --require-hashes --build-constraints build-constraints.txt \
  --require-build-hashes requirements.txt
```

**When NOT to apply.** Projects that install pre-built wheels only and
forbid sdist builds altogether (`no-build = true`, see UVP-098), or
pure-Python projects whose lockfile resolves exclusively to wheels with
no sdist compilation in any environment.
