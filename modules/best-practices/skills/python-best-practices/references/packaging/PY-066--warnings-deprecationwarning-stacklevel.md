---
type: Best-Practice Rule
title: "`warnings.warn(..., DeprecationWarning, stacklevel=2)` for public API deprecations"
description: Use `warnings.warn(..., DeprecationWarning, stacklevel=2)` for conditional/argument-level deprecations; use `@warnings.deprecated` (PY-070) for whole functions and classes.
tags: [deprecation, compatibility]
---

**What.** When deprecating a public API, emit a `DeprecationWarning`
at least one minor version before removal. Pass `stacklevel=2` so
the warning points at the *caller's* line, not your library's
internal `warnings.warn` line.

On Python 3.13+ (or with `typing_extensions`), see PY-070 — the
`@warnings.deprecated` decorator (PEP 702) is the modern shape
and gives static type checkers + IDEs visibility into the
deprecation at edit time. Use this `warnings.warn(...,
stacklevel=2)` pattern as the fallback for pre-3.13 environments
or for one-off conditional deprecations (e.g. deprecating only a
specific argument value).

```python
import warnings

def old_function(x):
    warnings.warn(
        "old_function() is deprecated and will be removed in v3.0. "
        "Use new_function() instead.",
        DeprecationWarning,
        stacklevel=2,
    )
    return new_function(x)
```

**Why.** Two failure modes:

1. **No deprecation warning before removal.** Users who depended on the API discover the breakage in v3.0 when their code crashes. They have no warning during the v2.x cycle that they should migrate. Always: deprecate in vN.Y, remove in v(N+1).0.
2. **`stacklevel=1` (the default) points at the wrong code.** The warning says "deprecated at `mylib/old_module.py:42`" — useless to the user, who needs to know which of *their* lines call this. `stacklevel=2` points at the caller; `stacklevel=3` at the caller's caller (use when wrapping the warn call in a helper).

Concretely: `stacklevel=1` produces output like:

```
/site-packages/mylib/legacy.py:42: DeprecationWarning: old_function() is deprecated
  warnings.warn("old_function() ...", DeprecationWarning)
```

— the user has to grep their own code for "where do I call
`old_function`?" `stacklevel=2`:

```
/myapp/handlers/users.py:123: DeprecationWarning: old_function() is deprecated
  result = mylib.old_function(user_id)
```

— directly actionable.

**How.**

```python
import warnings
from typing import Any
from functools import wraps

# Function-level deprecation
def old_api(x: int) -> int:
    warnings.warn(
        "old_api() is deprecated since v2.5 and will be removed in v3.0. "
        "Use new_api(x, mode='compat') instead.",
        DeprecationWarning,
        stacklevel=2,
    )
    return new_api(x, mode="compat")

# Class-level (use __init_subclass__ or a metaclass for inherited deprecation)
class OldClient:
    def __init__(self, *args, **kwargs):
        warnings.warn(
            "OldClient is deprecated. Use Client instead.",
            DeprecationWarning,
            stacklevel=2,
        )
        super().__init__(*args, **kwargs)

# Argument-level
def fetch(url: str, timeout: int | None = None, retry: int | None = None) -> bytes:
    if retry is not None:
        warnings.warn(
            "fetch(retry=...) is deprecated; pass retry_policy=RetryPolicy(...) instead.",
            DeprecationWarning,
            stacklevel=2,
        )
    ...

# Decorator pattern for clean reuse
def deprecated(reason: str, *, removal: str | None = None):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            msg = f"{fn.__name__}() is deprecated. {reason}"
            if removal:
                msg += f" Removed in {removal}."
            warnings.warn(msg, DeprecationWarning, stacklevel=2)
            return fn(*args, **kwargs)
        return wrapper
    return decorator

@deprecated("Use new_api() instead.", removal="v3.0")
def old_api(x):
    ...
```

For libraries that document deprecation policy, write the version
schedule into the warning text and the CHANGELOG:

- v2.5 — emit DeprecationWarning (still works)
- v2.6 — emit louder warning, possibly elevate to a custom subclass
- v3.0 — remove

Test the warnings in your test suite with `pytest.warns`:

```python
import pytest
import mylib

def test_old_api_deprecated():
    with pytest.warns(DeprecationWarning, match="v3.0"):
        mylib.old_api(42)
```

**When NOT to apply.** Two cases:

1. **Pre-1.0 software.** API breakage is expected; the version number itself signals "no compatibility guarantees yet." Skip the deprecation cycle; just break and note in the CHANGELOG.
2. **Internal helpers.** `_private_function` is not part of the public API; you can change or remove it without a deprecation warning. The rule applies to documented public APIs.
