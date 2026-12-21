---
type: Best-Practice Rule
title: The package stays importable and usable without its optional extras
description: Import extra-only dependencies inside the feature that needs them, or guard the import and raise an error naming the extra to install; keep one CI job that imports the package without extras.
tags: [packaging, dependencies]
x-bp-when: packaged
generated: {by: "process:rules-sweep", at: "2026-12-21T11:31:36.624766Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T11:31:36.624766Z", x-bp-against: "packaging-guide main (f4cfd2a4dabe)"}
---

**What.** A dependency listed only under `[project.optional-dependencies]`
is not installed by a plain `pip install pkg`. Import it inside the
function or class that needs it, or guard the import and raise an error
that names the extra (`pip install pkg[gui]`). Never import it at the top
of a module that `__init__.py` or the core API reaches.

Source: https://github.com/pypa/packaging.python.org/blob/f4cfd2a4dabecadc445504a37c2a9c40b619be7a/source/guides/writing-pyproject-toml.rst
> Your package should remain usable without
> these optional dependencies installed.

```python
def launch_gui():
    try:
        from PyQt5 import QtWidgets
    except ImportError as exc:
        raise ImportError(
            "the gui feature needs PyQt5: pip install 'pkg[gui]'"
        ) from exc
    ...
```

**Why.** A top-level import of an extra-only dependency makes `import pkg`
raise `ModuleNotFoundError` for every user who did not ask for the extra,
including users of the core features. The failure shows up only in a
clean environment, since developers usually have every extra installed.
PY-109 covers where extras are declared; PY-095 covers lazy imports for
start-up cost, not for correctness.

**How.**

- Review: compare `[project.optional-dependencies]` against top-level
  imports in every module that `__init__.py` or the core API imports.
- Add one CI job that installs the package with no extras and runs
  `python -c "import pkg"` (plus the core test subset).

**When NOT to apply.** Projects with no `[project.optional-dependencies]`.
A dependency the whole package needs belongs in `dependencies`, not an
extra.
