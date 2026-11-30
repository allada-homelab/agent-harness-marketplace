---
type: Best-Practice Rule
title: Share fixtures via `conftest.py` or `pytest_plugins`, never by importing them
description: Share fixtures via `conftest.py` or `pytest_plugins` in the top-level `conftest.py`; never import a fixture into a test module (unsupported, and ruff's F401 fix deletes the import).
tags: [testing]
x-bp-when: pytest
---

**What.** Shared fixtures live in a `conftest.py`, which pytest
discovers for every test at or below its directory. Fixtures from
another module go through a `pytest_plugins` list in the top-level
`conftest.py`. Test modules never `from x import <fixture>`.

**Why.**

1. **pytest does not support importing fixtures.** "Importing fixtures into a module will register them in pytest as *defined* in that module", and pytest warns that this "behavior might change/stop working in future versions" ([fixtures — using fixtures from other projects](https://docs.pytest.org/en/stable/how-to/fixtures.html#using-fixtures-from-other-projects)).
2. **The linter deletes the import.** The import is used only as a test parameter name, so ruff 0.17.3 reports `F401 [*] ... imported but unused` and `F811 Redefinition of unused`. F401 is marked fixable, so `ruff check --fix` removes the import, and the fixture with it.

**How.**

```python
# tests/conftest.py
import pytest

pytest_plugins = ["mypkg.testing.fixtures"]   # fixtures shipped with the package

@pytest.fixture
def db():
    ...
```

```python
# tests/test_users.py — no import; pytest supplies db by name
def test_create(db):
    ...
```

**When NOT to apply.** Never for fixtures. Plain helper functions and
classes are ordinary imports. Under `--import-mode=importlib` (PY-111),
they live in the package, not in `tests/`.
