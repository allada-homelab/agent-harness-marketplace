---
type: Best-Practice Rule
title: Per-file ignores for tests and `__init__.py`
description: Per-file ignores for tests (`S101` asserts OK, `S607` programs from `PATH` OK) and `__init__.py` (`F401` re-exports OK) via `[tool.ruff.lint.per-file-ignores]`; never ignore `F401`/`F811` in `conftest.py` (use `pytest_plugins` per PY-116).
tags: [linting, testing]
x-bp-when: ruff
---

**What.** Some rules are universally right *except* in specific
file patterns. Handle that with `per-file-ignores`, not global
`ignore`.

```toml
[tool.ruff.lint.per-file-ignores]
"tests/**/*.py" = [
  "S101",     # asserts are pytest's primary mechanism
  "S105",     # hardcoded "password" in test fixtures is OK
  "S106",     # same — test passwords
  "S311",     # `random` for test data is not cryptography
  "S607",     # tests may start `git` or `uv` from PATH
  "ARG",      # fixtures and fakes take arguments they don't use
  "B011",     # `assert False`: `PT015` already reports it
  "SLF001",   # a test may look at a private member
]
"__init__.py" = [
  "F401",     # re-exports look unused to Pyflakes
  "F403",     # `from .submodule import *` — sometimes needed
]
"src/legacy/**/*.py" = [
  "ALL",      # extreme: ignore everything in legacy modules
]
```

**Why.** The alternative — global `ignore = ["S101"]` — silences
the rule *everywhere*, including production code. A `assert
user.is_admin` in a request handler is a real security issue
because Python's `-O` flag strips asserts; you want that flagged
in production code, just not in tests.

Per-file ignores let you keep the rule strict where it matters and
relax it where it doesn't. Three common patterns:

1. **Tests use asserts as the test mechanism** → relax `S101` in `tests/`.
2. **`__init__.py` re-exports look unused** → relax `F401` only there.
3. **Legacy modules migrating in** → relax aggressively until they're cleaned up.

**How.** Use glob patterns matching ruff's path resolution
(relative to `pyproject.toml`):

```toml
[tool.ruff.lint.per-file-ignores]
"tests/**/*.py" = ["S101", "S105", "S106", "S311", "S607", "ARG", "B011", "SLF001"]
"__init__.py" = ["F401", "F403"]
"src/mypackage/_generated.py" = ["E", "F"]       # ignore most of generated code
"scripts/**/*.py" = ["T201"]                      # print() is OK in scripts
"src/mypackage/app.py" = ["TC"]                   # FastAPI reads these annotations at run time
"docs/**/*.py" = ["ALL"]                          # doc snippets shouldn't lint
```

Do **not** add `"conftest.py" = ["F401", "F811"]` to work around imported
fixtures — share fixtures via `conftest.py` discovery or `pytest_plugins`
instead of importing them (PY-116).

**When NOT to apply.** Don't reach for per-file ignores to hide
genuine issues — if every file in `src/mypackage/handlers/` needs
`S105` ignored, you have a real problem (hardcoded passwords in
production), not a per-file-ignore problem. Don't ignore `PLW1510` for a
whole folder such as `scripts/` either: that also hides the commands whose
failure nobody notices. Give each call its `check=` (PY-131).
