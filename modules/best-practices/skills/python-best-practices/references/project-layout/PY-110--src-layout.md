---
type: Best-Practice Rule
title: Use a `src/` layout with tests in a top-level `tests/`
description: Use a `src/` layout with tests in a top-level `tests/`, so tests import the installed package rather than the unbuilt checkout on `sys.path`.
tags: [packaging, testing]
x-bp-when: packaged
---

**What.** Put the importable package under `src/<pkg>/` and the tests
in a top-level `tests/` directory, so the package is importable only
once the project is installed (normally as an editable install).

**Why.** With a flat layout (`<pkg>/` at the repo root), the repo root
lands on `sys.path` and tests import the unbuilt checkout instead of
the installed package. That hides packaging bugs — files missing from
the wheel, sub-packages the backend does not discover — until a user
installs the release. The root gets there in several ordinary ways:

1. **The interpreter.** `python` puts the current directory first on
   the import path ([PyPA: src layout vs flat layout](https://packaging.python.org/en/latest/discussions/src-layout-vs-flat-layout/)).
   On Python 3.15.2, `python -c 'import sys, mypkg'` in a flat repo
   with nothing installed prints `sys.path[0] == ''` and imports the
   checkout's `mypkg/__init__.py`.
2. **`python -m pytest`** adds the current directory to `sys.path`
   ([pytest: `pytest` vs `python -m pytest`](https://docs.pytest.org/en/stable/explanation/pythonpath.html#invoking-pytest-versus-python-m-pytest)).
3. **pytest's default `prepend` import mode** inserts the first
   directory above each test file that has no `__init__.py`. With a
   `tests/__init__.py`, that is the repo root. (On pytest 9.2.0, a
   flat repo whose `tests/` has no `__init__.py` fails collection with
   `ModuleNotFoundError: No module named 'mypkg'` under bare `pytest`,
   and passes once `tests/__init__.py` is added or it runs as
   `python -m pytest`.)

pytest's own guide: "Generally, but especially if you use the default
import mode `prepend`, it is **strongly** suggested to use a `src`
layout" ([pytest good practices](https://docs.pytest.org/en/stable/explanation/goodpractices.html#src-layout)).

**How.**

```
my-package/
├── pyproject.toml
├── src/
│   └── my_package/
│       ├── __init__.py
│       └── client.py
└── tests/
    └── test_client.py
```

Install the project in editable mode for development (`uv sync`, or
`pip install -e .`), then run `pytest`. hatchling, `uv_build` and
setuptools all discover a package under `src/` without extra
configuration. pytest's import mode is covered with the other testing
rules.

**When NOT to apply.** Single-module scripts and applications that are
never installed or packaged — there is no wheel whose contents the
tests could misrepresent.
