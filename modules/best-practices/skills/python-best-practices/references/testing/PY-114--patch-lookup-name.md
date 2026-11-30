---
type: Best-Practice Rule
title: Patch the name the code under test looks up; never patch builtins or stdlib originals
description: Patch the name the code under test looks up (`mymodule.getcwd`), not the stdlib original; never patch builtins such as `open`; for code you own, pass the dependency in.
tags: [testing]
x-bp-when: pytest
---

**What.** `monkeypatch.setattr` and `mock.patch` target the reference
the code under test uses. If `mymodule` does `from os import getcwd`,
patch `mymodule.getcwd`, not `os.getcwd`. Never patch builtins such as
`open` or `compile`. For code you control, pass the dependency in
explicitly instead of patching. When patching a stdlib object cannot
be avoided, scope it with `monkeypatch.context()`.

**Why.**

1. **Patching the original leaves the real object in use.** `from os import getcwd` binds the function into `mymodule` at import time, so replacing `os.getcwd` later does not change what `mymodule` calls. The test then exercises the real dependency and proves nothing. On pytest 9.2.0, `monkeypatch.setattr(os, "getcwd", ...)` left `mymodule.where()` returning the real directory and the assertion failed. `monkeypatch.setattr(mymodule, "getcwd", ...)` and `mock.patch("mymodule.getcwd", ...)` both passed.
2. **Patching builtins and stdlib can break pytest.** "It is not recommended to patch builtin functions such as `open`, `compile`, etc., because it might break pytest's internals" ([monkeypatch](https://docs.pytest.org/en/stable/how-to/monkeypatch.html)). pytest uses the same stdlib objects that the test replaces.

**How.**

```python
# mymodule.py
from os import getcwd

def where():
    return getcwd()
```

```python
# test_mymodule.py
import mymodule

def test_where(monkeypatch):
    monkeypatch.setattr(mymodule, "getcwd", lambda: "/fake")
    assert mymodule.where() == "/fake"
```

```python
# Better, for code you own: take the dependency as a parameter
import os

def where(getcwd=os.getcwd):
    return getcwd()

def test_where():
    assert where(getcwd=lambda: "/fake") == "/fake"
```

**When NOT to apply.** When the code does `import os` and calls
`os.getcwd()`, the name it looks up *is* `os.getcwd`. Patching it with
`monkeypatch` is then correct, ideally inside `monkeypatch.context()`
so the change is undone as soon as the block ends.
