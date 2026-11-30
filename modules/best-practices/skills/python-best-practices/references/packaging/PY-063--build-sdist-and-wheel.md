---
type: Best-Practice Rule
title: Build with `uv build` or `python -m build`; produce sdist + wheel
description: Build with `uv build` or `python -m build` — both produce sdist + wheel together. Verify with `twine check dist/*` before upload; a `.md`/`.rst` readme sets its content type, other suffixes need `content-type`.
tags: [packaging, publishing]
x-bp-when: packaged
---

**What.** Every PyPI release should include both a source
distribution (`.tar.gz`) and at least one wheel (`.whl`).
`uv build` (uv projects) or `python -m build` (tool-agnostic) are
the current standard frontends. Verify with `twine check dist/*`
before publishing.

```bash
# uv projects — uv build produces both
uv build
# → dist/my_package-1.2.3-py3-none-any.whl
# → dist/my_package-1.2.3.tar.gz

# Tool-agnostic frontend (any pyproject.toml backend)
python -m build

# Verify
twine check dist/*
```

**Why.** Two failure modes from getting this wrong:

1. **sdist-only.** Every install requires building from source. Slow (compilation, dependency resolution); requires build toolchain on the user's machine; doesn't work in environments without compilers (Alpine in slim Docker, Lambda layers). Wheels are pre-built — `pip install` becomes a download + unpack, no build step.
2. **Wheel-only.** Users can't inspect the source, can't patch locally, can't build alternate variants (Alpine musl wheels, ARM wheels for unusual platforms). conda-forge, Nix, and Alpine Linux's build systems all consume sdists. Skipping sdist means your package can't be packaged into those ecosystems.

For pure-Python packages, both sdist and wheel are cheap. For
packages with native extensions, wheel + sdist is still the right
shape — publish pre-built wheels for the platforms you support,
and the sdist as a fallback.

`python setup.py bdist_wheel` should never be used in new code.
Python 3.12 removed `distutils` (PEP 632) and stopped pre-installing
setuptools in new venvs, so it fails in a fresh 3.12+ venv unless
setuptools is installed. Use `python -m build` or `uv build`.

**How.**

```bash
# Clean previous builds
rm -rf dist/

# Build
uv build               # or: python -m build

# Result
ls dist/
# my_package-1.2.3-py3-none-any.whl
# my_package-1.2.3.tar.gz

# Verify metadata
twine check dist/*
# Checking dist/my_package-1.2.3-py3-none-any.whl: PASSED
# Checking dist/my_package-1.2.3.tar.gz: PASSED
```

Common `twine check` failures:

- Wrong `Description-Content-Type`. A `.md` or `.rst` readme path
  already sets it (`text/markdown`, `text/x-rst`; the
  [spec](https://packaging.python.org/en/latest/specifications/pyproject-toml/#pyproject-toml-readme)
  makes that inference a MUST), so `readme = "README.md"` needs no
  table. Any other suffix needs the table:
  ```toml
  readme = {file = "README.txt", content-type = "text/markdown"}
  ```
  The spec says the build must error on an unrecognized suffix with no
  content type, but hatchling 1.33 builds `readme = "README.txt"` with
  `Description-Content-Type: text/plain` and no error, so Markdown in
  that file shows as plain text on PyPI. Do not rely on the backend to
  catch it.
- Deprecated license format (PY-060).
- Long description fails to render as Markdown (PyPI parses it server-side).

**When NOT to apply.** Single-file scripts and internal tooling
that don't ship anywhere — no need to build at all. The rule
applies to packages destined for PyPI or an internal index.
