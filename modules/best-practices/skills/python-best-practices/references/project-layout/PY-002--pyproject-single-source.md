---
type: Best-Practice Rule
title: "`pyproject.toml` is the single source of truth"
description: "`pyproject.toml` is the single source of truth: all metadata goes in `[project]`, dev tools in `[dependency-groups]`, with no `setup.cfg` or `MANIFEST.in` for metadata; keep a `setup.py` only for programmatic C extensions."
tags: [configuration, packaging]
---

**What.** All project metadata and tool config lives in
`pyproject.toml`. No parallel `setup.py`, `setup.cfg`, or
`MANIFEST.in` for metadata. The `[project]` table (PEP 621) covers
distribution metadata; `[tool.<name>]` tables cover tool config.

**Why.** Split metadata means drift. The most common failure modes:

1. **Version skew.** A project with `version = "1.2.3"` in `pyproject.toml` and `version = "1.2.4"` in `setup.py` produces inconsistent metadata; whichever file the build backend reads first wins, but readers (humans, search results, IDE plugins) may consult the other.
2. **Classifier rot in `setup.cfg`.** Old `setup.cfg` files become invisible — nobody edits them when adding Python versions. PyPI then shows stale classifiers.
3. **Two readme files.** `setup.py: long_description=open("README.rst").read()` plus `pyproject.toml: readme = "README.md"` — only one ships, the other is broken.
4. **`setup.py` is executed at install time** — it's arbitrary Python code with side effects. Running `setup.py` directly (`python setup.py install` / `sdist`) is deprecated; modern installers (pip ≥21.3, uv) prefer pure-metadata builds.

Metadata goes in `[project]`. The PyPA guide
[keeps `setup.py` only for programmatic build configuration](https://packaging.python.org/en/latest/guides/writing-pyproject-toml/),
such as building C extensions under setuptools; such a `setup.py`
carries no metadata.

**How.**

```toml
# pyproject.toml — complete shape for a published package
[build-system]
requires = ["hatchling>=1.27"]
build-backend = "hatchling.build"

[project]
name = "my-package"
version = "1.0.0"
description = "Brief one-line summary"
readme = "README.md"
requires-python = ">=3.11"
license = "MIT"                       # PEP 639 SPDX string (PY-060)
license-files = ["LICENSE"]
authors = [{name = "Alice", email = "alice@example.com"}]
classifiers = [
  "Programming Language :: Python :: 3",
  "Operating System :: OS Independent",
]
dependencies = ["httpx>=0.27"]

[dependency-groups]                   # PEP 735 dev tools (PY-065)
dev = ["pytest", "basedpyright", "ruff"]

[project.urls]
Repository = "https://github.com/alice/my-package"

# Tool config — same file
[tool.ruff]
line-length = 88
target-version = "py311"

[tool.basedpyright]
typeCheckingMode = "recommended"

[tool.pytest]
testpaths = ["tests"]
strict_markers = true
```

Delete `setup.py` and `setup.cfg` unless they carry programmatic build
configuration, and `MANIFEST.in` unless you have a real reason to
specify file inclusion outside what your build backend supports.

**When NOT to apply.** A setuptools project that needs programmatic
build configuration (C extensions, generated sources) keeps a
`setup.py` for that code only, with all metadata still in
`[project]`. Legacy repos still on old setuptools (<61): migrate when
you have any reason to touch packaging config — don't maintain two
parallel sources for new features.
