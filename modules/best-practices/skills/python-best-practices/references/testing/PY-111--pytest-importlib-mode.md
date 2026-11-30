---
type: Best-Practice Rule
title: Use `--import-mode=importlib` so tests import the installed package
description: Set `addopts = ["--import-mode=importlib"]` so tests import the installed package, not the checkout via `sys.path`, and test basenames need not be unique; shared helpers go in the package, fixtures in `conftest.py`.
tags: [testing, packaging]
x-bp-when: pytest
---

**What.** New projects set `addopts = ["--import-mode=importlib"]` in
pytest config. pytest recommends it "for new projects"
([good practices](https://docs.pytest.org/en/stable/explanation/goodpractices.html)).
The other half is a `src/` layout, which PY-110 in `project-layout.md` covers. Under
importlib, test modules cannot import each other. Shared test helpers
live in the package (`mypkg.testing`), and shared fixtures live in
`conftest.py`, not in an importable `tests/helpers.py`.

**Why.** The default `prepend` mode inserts the directory that holds
each test module (for a package, the directory above its top
`__init__.py`) at the start of `sys.path`
([import modes](https://docs.pytest.org/en/stable/explanation/pythonpath.html#import-modes)):

1. **Tests import the checkout instead of the installed package.** With `tests/__init__.py`, that directory is the repository root, so `import mypkg` finds the source directory. Packaging bugs, such as a file missing from the wheel or wrong package discovery, then pass the suite. On pytest 9.2.0 with a flat `mypkg/` next to `tests/__init__.py`, prepend imported `mypkg` with the repository root on `sys.path`. Importlib, with nothing installed, failed with `ModuleNotFoundError: No module named 'mypkg'`.
2. **Test basenames must be unique.** In a test tree without `__init__.py` files, `tests/a/test_x.py` and `tests/b/test_x.py` fail collection under prepend with `import file mismatch` and the hint `use a unique basename for your test file modules`. Under importlib, both pass.

**How.**

```toml
[tool.pytest.ini_options]
addopts = ["--import-mode=importlib"]
pythonpath = ["src"]   # only if tests run without installing the package
```

```
src/mypkg/__init__.py
src/mypkg/testing.py     # helpers that tests import: from mypkg.testing import ...
tests/conftest.py        # shared fixtures, discovered automatically
tests/test_api.py
```

**When NOT to apply.** An existing suite whose test modules import
each other (`from helpers import X`). Under importlib this fails
collection with `ModuleNotFoundError` (pytest 9.2.0). Move the helpers
into the package or into `conftest.py` first, then switch the mode.
