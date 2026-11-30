---
type: Best-Practice Rule
title: Make the interpreter source explicit with `python-preference` in CI and images
description: Make the interpreter source explicit with `python-preference` (`only-managed` / `only-system`) in CI and images.
tags: [reproducibility, configuration]
x-bp-when: ci
---

**What.** In CI and container builds, set `python-preference`
(`UV_PYTHON_PREFERENCE`, or `[tool.uv] python-preference` in
`pyproject.toml` / `uv.toml`) to say where the interpreter comes from:
`only-managed` to always use a uv-managed build, or `only-system`
(`--no-managed-python`) for an image that ships its own Python.

**Why.** The default, `managed`, prefers managed installs over system
ones, "However, system Python installations are still preferred over
downloading a managed Python version"
([docs](https://docs.astral.sh/uv/concepts/python-versions/#adjusting-python-version-preferences)).
For system Pythons, uv takes "the first compatible version — not the
newest version"
([docs](https://docs.astral.sh/uv/concepts/python-versions/#discovery-of-python-versions)).
So with no setting, the interpreter's build and patch depend on what
each machine happens to have on `PATH`. With uv 0.13.7 and no managed
3.12 installed, `uv venv -p 3.12` used an existing
non-managed `python3.12` found on `PATH`; the same command under
`UV_PYTHON_PREFERENCE=only-managed` downloaded and used a managed
`cpython-3.12.16`.

**How.**

```yaml
# GitHub Actions: always the uv-managed build of the pinned version
env:
  UV_PYTHON_PREFERENCE: only-managed
```

For container images that deliberately use the base image's system
Python (`UV_PYTHON_PREFERENCE=only-system` / `UV_PYTHON_DOWNLOADS=never`),
see [UV-007](../../../containers-best-practices/references/uv-python/UV-007--uv-python-downloads.md)
in `containers-best-practices`.

`--managed-python` and `--no-managed-python` are the per-command
equivalents of `only-managed` and `only-system`.

**When NOT to apply.** Developer machines, where using whatever
compatible interpreter is already installed is the convenience the
default exists for. Also a runner or image with exactly one
interpreter and `UV_PYTHON_DOWNLOADS=never` (UVP-052): there is no
second source for uv to choose.
