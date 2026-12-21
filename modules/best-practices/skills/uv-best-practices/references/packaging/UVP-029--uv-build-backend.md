---
type: Best-Practice Rule
title: "`uv_build` backend for pure-Python packages"
description: Use `uv_build` for pure-Python packages, pinned `>=<current>,<next-minor>`, with a dotted `module-name` for namespace packages, never `namespace = true`.
tags: [packaging]
x-bp-when: packaged
generated: {by: "process:rules-sweep", at: "2026-12-21T11:25:37.156784Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T11:25:37.156784Z", x-bp-against: "uv 0.14.0 (5fa93ac02c84)"}
sources:
  - {id: "changelog", resource: "https://github.com/astral-sh/uv/blob/5fa93ac02c84eea0a6dd6eb672562b94d79a75a6/CHANGELOG.md"}
  - {id: "build-backend", resource: "https://github.com/astral-sh/uv/blob/5fa93ac02c84eea0a6dd6eb672562b94d79a75a6/docs/concepts/build-backend.md"}
---

**What.** uv ships a native PEP 517 build backend (`uv_build`). It has
been stable since uv 0.7.19 and the **default** backend for `uv init`
since uv 0.8.0. For pure-Python packages — no C extensions, no Cython,
no Rust — use it. New projects get it automatically; choosing a
*different* backend is the opt-out. To set it explicitly at `uv init`
time:

```bash
uv init --build-backend uv mylib
```

Or in an existing project, swap `[build-system]`:

```toml
# pyproject.toml
[build-system]
requires = ["uv_build>=0.14.0,<0.15"]
build-backend = "uv_build"
```

Always keep the upper bound at the next minor version. `uv_build`
follows uv's versioning policy, where a new minor version may change
build output; the upper bound keeps your package building the same
way as new versions are released. When you bump it, move both bounds
together (`uv init` writes the current pair).

See the [uv_build backend docs](https://docs.astral.sh/uv/concepts/build-backend/).

**Why.** Two concrete wins, two trade-offs:

1. **Fast, zero-config builds.** The docs describe the backend as "very fast", with defaults chosen so most projects need no configuration. It also validates project metadata and structure, catching common mistakes at build time.
2. **Small, self-contained build dependency.** `uv_build` is a separate package optimized for portability and small binary size. `uv build` uses the copy bundled in the uv binary when its version satisfies the `uv_build` requirement, and fetches a compatible `uv_build` otherwise. Other frontends (`python -m build`) always install the `uv_build` package. Since uv 0.14.0 a project that requires `uv_build<0.14` no longer gets the bundled backend: uv downloads an older `uv_build`, so offline builds fail. The changelog's fix is to allow the current minor, `uv_build>=0.14.0,<0.15`.

   Source: https://github.com/astral-sh/uv/blob/5fa93ac02c84eea0a6dd6eb672562b94d79a75a6/CHANGELOG.md
   > With the new script name checks, uv may need to download an older backend for projects that require `uv_build<0.14`, which can cause offline builds to fail.

   Observed on uv 0.14.0 (`uv init --lib`, which writes `uv_build>=0.14.0,<0.15.0`): `uv build --offline` succeeds. With the pin edited to `>=0.13.8,<0.14.0`, `uv build --offline --no-cache` fails with "uv-build was not found in the cache ... network was disabled"; online it builds by downloading. On uv 0.13.8 the old pin builds offline.

Trade-offs:

1. **Pure-Python only.** No support for C / Rust extensions, no
   custom build hooks, no plugin system. If you need maturin (Rust),
   scikit-build-core (C, C++, Cython) or a hatch plugin, stay with
   that backend. The uv docs are explicit about this scope.
2. **Non-default layouts need explicit configuration.** By default
   the backend expects one module at `src/<normalized_name>/__init__.py`
   (the package name lowercased, with dots and dashes replaced by
   underscores).
   - A different import name or location: set `module-name` and
     `module-root` in `[tool.uv.build-backend]`. A non-`src` layout
     uses `module-root = ""`.
   - A namespace package (`src/foo/bar/__init__.py` with no
     `foo/__init__.py`): set a **dotted** `module-name = "foo.bar"`.
   - Do not use `namespace = true` for new projects. The docs warn it
     "disables safety checks" and recommend explicit module names
     outside legacy projects. A list (`module-name = ["foo", "bar"]`)
     also works, but the docs recommend one module per package and a
     workspace for several.
   - PEP 794 `import-names` (a `[project]` key) only emits
     `Import-Name` metadata and does not change which module
     `uv_build` packages.

For most libraries — which are pure Python — `uv_build` is the right
default.

**How.**

```toml
# pyproject.toml — pure-Python library with uv_build
[project]
name = "mylib"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = ["httpx"]

[build-system]
requires = ["uv_build>=0.14.0,<0.15"]
build-backend = "uv_build"

# default layout: src/mylib/ — no extra config needed
```

```bash
# scaffold a new library with uv_build from the start
uv init --lib mylib

# build the sdist and wheel (uses uv_build per pyproject.toml)
uv build

# inspect what got built
ls dist/
# mylib-0.1.0-py3-none-any.whl
# mylib-0.1.0.tar.gz
```

For a workspace where every member is pure Python:

```toml
# each member's pyproject.toml
[build-system]
requires = ["uv_build>=0.14.0,<0.15"]
build-backend = "uv_build"
```

Namespace package (`src/foo/bar/__init__.py`, no `src/foo/__init__.py`):

```toml
[tool.uv.build-backend]
module-name = "foo.bar"           # dotted name marks foo as the shared namespace
```

**When NOT to apply.** Anything that's not a pure-Python wheel:

- **C / C++ / Cython extensions** → stick with `setuptools`, `meson-python`, or `scikit-build-core`.
- **Rust extensions** → `maturin`.
- **Projects relying on hatch plugins** (`hatch-vcs`, `hatch-fancy-pypi-readme`, `hatchling`'s file-include DSL) → stay on hatchling; the plugin ecosystem doesn't port.
- **Projects with custom build hooks** (generating Python from a `.proto` file at build time, embedding a JS bundle) → use a backend with a hooks API, such as hatchling, which the uv docs suggest when build scripts are required.

`uv_build` is the right default for *new* pure-Python projects and
for *existing* projects whose only build-backend usage is "produce a
wheel." It's not a forced migration.
