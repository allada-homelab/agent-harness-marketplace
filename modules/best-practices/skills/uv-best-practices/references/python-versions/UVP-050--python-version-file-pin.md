---
type: Best-Practice Rule
title: "`.python-version` pins the runtime; `requires-python` declares the compat floor"
description: "`.python-version` pins the runtime minor (avoiding uv's moving default — 3.15 since 0.13.0); `requires-python` declares the compat floor; matrix via setup-uv `python-version` or `UV_PYTHON`, setup-python via `python-version-file: .python-version`."
tags: [versioning, reproducibility]
---

**What.** Two superficially-similar configuration points that mean
different things:

| File / field | Scope | Purpose |
|---|---|---|
| `.python-version` (file in repo) | Local + CI runtime selection | Pins which interpreter uv runs against |
| `[project] requires-python` (pyproject.toml) | Project metadata | Declares which Python versions the project *supports* |

`.python-version` says "use this Python for development."
`requires-python` says "this package is compatible with this Python."
They look similar; they aren't.

**Why.** Conflating them causes loud and quiet failures:

1. **Setting only `requires-python = ">=3.12"` doesn't pin a minor version — and uv's default moves.** uv never runs a 3.10 interpreter against that floor, but it does use "the first Python version that is compatible with the requirement ... unless a version is otherwise requested, e.g., via a `.python-version` file or the `--python` flag" ([docs](https://docs.astral.sh/uv/concepts/python-versions/#project-python-versions)). When no compatible interpreter is installed locally, uv downloads its current default stable Python — **3.15** since uv 0.13.0 (3.14 from uv 0.9.0, 3.13 before that; free-threaded `3.14t`+ can also be selected without opt-in since uv 0.9.0). Two machines with no `.python-version` pin silently pick different minors (e.g. 3.12 locally vs freshly downloaded 3.15 in CI), causing "works locally, fails in CI" or surprise 3.15 deprecation/syntax breaks after a uv upgrade. Even projects that *want* 3.15 should pin it explicitly.
2. **Setting only `.python-version = "3.12"` doesn't tell downstream consumers anything.** A library published to PyPI without `requires-python` is offered to users on every Python version. Users on 3.9 install it, hit syntax errors at import time, and file confusing bug reports.
3. **The "pin everywhere" mental model is wrong.** Locking `requires-python` to a single version (`==3.12`) blocks consumers on newer Pythons (see UVP-003). The right shape is: floor in `requires-python`, exact pin in `.python-version`.

**How.**

```
.python-version       # pin for local + CI
3.12
```

```toml
# pyproject.toml — floor for consumers
[project]
name = "myapp"
requires-python = ">=3.12"
```

```bash
# refresh .python-version via uv (validates the version exists)
uv python pin 3.12
# this writes "3.12" to .python-version
```

In CI, uv commands read `.python-version` themselves (`uv python
install` with no argument installs the pinned version), or you specify
explicitly:

```yaml
- uses: astral-sh/setup-uv@c771a70e6277c0a99b617c7a806ffedaca235ff9 # v9.0.0
  with:
    version: "0.13.7"
    python-version: "3.12"        # overrides .python-version if needed
    enable-cache: true
```

For a matrix across multiple Python versions, the matrix var
overrides `.python-version`. Pass it to `setup-uv`'s `python-version`
input, or, without `setup-uv`, set `UV_PYTHON`
([GitHub integration guide](https://docs.astral.sh/uv/guides/integration/github/#multiple-python-versions)):

```yaml
strategy:
  matrix:
    python-version: ["3.12", "3.13", "3.14"]
env:
  UV_PYTHON: ${{ matrix.python-version }}
```

If CI provisions Python with `actions/setup-python` instead, point it
at the pin with `python-version-file: ".python-version"`. Pointing it
at `pyproject.toml` ignores the pin and uses the latest version
compatible with `requires-python`.

**When NOT to apply.** Single-file scripts using PEP 723 inline
metadata — those don't have a `.python-version` and instead declare
`# /// script\n# requires-python = ">=3.12"\n# ///` in the file
itself. Different mechanism, same idea.
