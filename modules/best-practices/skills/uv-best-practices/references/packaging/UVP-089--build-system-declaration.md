---
type: Best-Practice Rule
title: Declare a `[build-system]` when the project has entry points, is published, or sets `tool.uv.package = true`
description: Declare a `[build-system]` when the project has entry points, is built or published, or sets `tool.uv.package = true`.
tags: [packaging]
generated: {by: "process:rules-sweep", at: "2026-12-21T11:26:18.285544Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T11:26:18.285544Z", x-bp-against: "uv 0.14.0 (5fa93ac02c84)"}
---

**What.** If any of these hold, the project's `pyproject.toml` needs a
`[build-system]` table (normally `uv_build`, UVP-029):

- it defines entry points (`[project.scripts]`, `[project.gui-scripts]`, `[project.entry-points]`);
- it is built or published with `uv build` / `uv publish`;
- it sets `tool.uv.package = true`.

```toml
[project.scripts]
demo = "demo:main"

[build-system]
requires = ["uv_build>=0.14.0,<0.15"]  # see UVP-029: an older pin loses the bundled backend
build-backend = "uv_build"
```

**Why.** uv decides whether to build and install the project from the
`[build-system]` declaration. Without one:

1. **Entry points are not installed.** The uv docs: "Using the entry point tables requires a build system to be defined." With uv 0.13.7, `uv sync` warns "Skipping installation of entry points (`project.scripts`) for package `demo` because this project is not packaged", and `uv run demo` then fails with "Failed to spawn: demo".
2. **`uv build` and `tool.uv.package = true` fall back silently to the legacy setuptools backend.** The docs: uv "will fall back to the legacy setuptools build system during `uv build`", and with `tool.uv.package = true` and no build system "uv will use the setuptools legacy backend". uv 0.13.7 built such a project with exit 0 and no warning. The resulting distribution comes from whatever setuptools discovers, not from a backend you chose.

The uv package guide: "We strongly recommend configuring a build
system." See
[Build systems](https://docs.astral.sh/uv/concepts/projects/config/#build-systems)
and [Preparing your project](https://docs.astral.sh/uv/guides/package/#preparing-your-project).

**How.**

- Check `pyproject.toml`: entry-point tables, `tool.uv.package = true`, or a `uv build` / `uv publish` step in CI, with no `[build-system]` → add one.
- Pure Python: the `uv_build` table above. Extensions: the backend from UVP-029's When NOT to apply.
- `uv init` (and `--lib` / `--package`) writes a `[build-system]` by default; only `uv init --no-package` omits it (UVP-005).

**When NOT to apply.** A virtual project that is never installed or
built — a script collection run with `uv run python main.py`, a
workspace root that only aggregates members. It has no entry points
and needs no build system.
