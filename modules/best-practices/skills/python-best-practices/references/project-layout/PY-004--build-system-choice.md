---
type: Best-Practice Rule
title: Pick `[build-system]` deliberately
description: "Always declare `[build-system]` so tools don't fall back to legacy setuptools. Pick deliberately: `hatchling>=1.27` or bounded `uv_build` (see `UVP-029`) for pure Python, `maturin` / `scikit-build-core` for native extensions, `setuptools>=77.0.3` if needed."
tags: [packaging]
---

**What.** The `[build-system]` table is always present, whichever
backend you use: it *defines* the build tool. Choose the backend
based on what your package contains, and take the exact `requires` /
`build-backend` values from that backend's own docs:

| Scenario | Backend | Build-system declaration |
|---|---|---|
| Pure Python, new project | `hatchling` (one reasonable choice) | `requires = ["hatchling>=1.27"]`, `build-backend = "hatchling.build"` |
| uv-managed, pure Python | `uv_build` (Astral's backend, zero-config; see [UVP-029](../../../uv-best-practices/references/packaging/UVP-029--uv-build-backend.md)) | `requires = ["uv_build>=0.13.8,<0.14.0"]`, `build-backend = "uv_build"` |
| Needs C/C++ extensions | `scikit-build-core` | `requires = ["scikit-build-core"]`, `build-backend = "scikit_build_core.build"` |
| Needs Rust extensions | `maturin` | `requires = ["maturin>=1.7,<2.0"]`, `build-backend = "maturin"` |
| Team standardized on Poetry | `poetry-core` | `requires = ["poetry-core>=2.2"]`, `build-backend = "poetry.core.masonry.api"` |
| Legacy migration | `setuptools` | `requires = ["setuptools>=77.0.3"]`, `build-backend = "setuptools.build_meta"` |

**Why.** Three failure modes from getting this wrong:

1. **No `[build-system]` table.** Build tools [silently apply the default](https://packaging.python.org/en/latest/specifications/pyproject-toml/) `requires = ["setuptools"]` with setuptools' legacy backend, so the build tool is whatever that default resolves to, not one you chose. pip 26.3 builds such a project with no warning at all: it installs the current setuptools (84.2.1 when checked) and produces the wheel.
2. **`setuptools` without configuration.** Auto-discovery includes the wrong files in the wheel — often `tests/` and `docs/` end up shipped to PyPI. Or, conversely, sub-packages are missed because `find_packages()` doesn't see them.
3. **`maturin` chosen for pure-Python projects.** Adds a Rust build dep nobody needs; build times balloon for no reason.

`hatchling` is the PyPA tutorial default and one reasonable choice
for pure-Python projects. It auto-discovers source layout, supports `dynamic =
["version"]` via the `hatch-vcs` plugin (PY-061), and has minimal
configuration burden.

**How.**

```toml
# Pure Python with hatchling
[build-system]
requires = ["hatchling>=1.27"]
build-backend = "hatchling.build"

# With VCS-derived version (PY-061)
[build-system]
requires = ["hatchling>=1.27", "hatch-vcs"]
build-backend = "hatchling.build"

[project]
dynamic = ["version"]

[tool.hatch.version]
source = "vcs"
```

```toml
# Rust extension (e.g. Astral's own tooling)
[build-system]
requires = ["maturin>=1.7,<2.0"]
build-backend = "maturin"

[tool.maturin]
features = ["pyo3/extension-module"]
```

**When NOT to apply.** Don't switch backends on a working established
project unless you have a concrete reason (need a feature the current
backend doesn't have, or your build is consistently broken). The
migration cost is real and rarely worth it for "hatchling is newer."
