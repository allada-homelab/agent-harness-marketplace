---
type: Best-Practice Rule
title: "`@warnings.deprecated` (PEP 702) for type-checker-visible deprecations"
description: "`@warnings.deprecated` (PEP 702, 3.13+ / `typing_extensions`) for type-checker-visible deprecations — flags call sites inline at edit time, not just at runtime."
tags: [deprecation, typing]
x-bp-requires: python>=3.13 or typing-extensions>=4.5
---

**What.** On Python 3.13+ (or `typing_extensions ≥ 4.5`), decorate
deprecated callables and classes with
[`@warnings.deprecated`](https://peps.python.org/pep-0702/). This
both emits the `DeprecationWarning` at runtime and tells type
checkers / IDEs to flag *call sites* with an inline deprecation
diagnostic — before the user ever runs the code.

```python
import warnings

@warnings.deprecated("Use new_api() instead. Removed in v3.0.")
def old_api(x: int) -> int:
    return new_api(x, mode="compat")

@warnings.deprecated("OldClient is deprecated; use Client.")
class OldClient(Client):
    ...
```

A call to `old_api(5)` now produces:

- A `DeprecationWarning` at runtime (same as PY-066).
- An inline squiggle / diagnostic in pyright, mypy, and any IDE
  using either — *before* the code runs.

**Why.** The runtime-warning-only approach (PY-066) has a real
gap: developers only see the deprecation when the code actually
runs and the warning filter happens to be permissive. In a test
suite that filters `DeprecationWarning` by default (which is the
Python default), the warning is silenced until production —
exactly when you don't want to discover it.

`@warnings.deprecated` plugs that gap:

1. **Type checkers see it.** pyright (≥ 1.1.350) and mypy (≥ 1.11) implement PEP 702 and flag every call site with a `deprecated` diagnostic. Errors-as-CI-gate stacks catch the deprecation before merge.
2. **IDEs see it.** VS Code / PyCharm render the call with a strikethrough or warning underline. Developers see deprecations during typing, not at runtime.
3. **`stacklevel` is automatic.** The decorator computes the correct stack level internally; no risk of forgetting it.

The runtime behavior is identical to `warnings.warn(...,
DeprecationWarning, stacklevel=...)` — same warning class, same
filters, same `pytest.warns(DeprecationWarning)` semantics.

**How.**

```python
# 3.13+ — stdlib
import warnings

@warnings.deprecated("old_api() is deprecated; use new_api(). Removed in v3.0.")
def old_api(x: int) -> int:
    return new_api(x, mode="compat")

# pre-3.13 — typing_extensions backport
from typing_extensions import deprecated

@deprecated("OldClient is deprecated; use Client.")
class OldClient(Client):
    ...

# Decorator + the function still works at runtime
result = old_api(5)            # runtime: DeprecationWarning fires
                                # static:  pyright/mypy flag the call
```

Side-by-side with the PY-066 form:

```python
# PY-066 — works on every Python; runtime-only signal
def old_api(x: int) -> int:
    warnings.warn(
        "old_api() is deprecated; use new_api().",
        DeprecationWarning,
        stacklevel=2,
    )
    return new_api(x, mode="compat")

# PY-070 — runtime + static; needs 3.13 or typing_extensions
@warnings.deprecated("old_api() is deprecated; use new_api().")
def old_api(x: int) -> int:
    return new_api(x, mode="compat")
```

The decorator form is additive — `stacklevel` is handled
internally, so you don't need to drop the PY-066 knowledge; you
just don't need to *apply* it manually for the common case.

For conditional or argument-level deprecations (deprecating
`fetch(retry=...)` but not `fetch(retry_policy=...)`), the
decorator can't help — fall back to `warnings.warn(...,
stacklevel=2)` inside the function body (PY-066).

**When NOT to apply.** Three cases:

1. **Libraries supporting Python < 3.13 without `typing_extensions`.** The decorator doesn't exist; use PY-066.
2. **Conditional deprecations.** Deprecating one argument value, one combination of kwargs, or behavior triggered by environment — `@warnings.deprecated` decorates the *callable*, not branches inside it. Use PY-066 inline.
3. **Tools-don't-understand-it cases.** If your team's static checker doesn't yet implement PEP 702 (very old pyright/mypy), the decorator works at runtime but you lose the static signal. Either upgrade or live with the runtime-only behavior (which is still equivalent to PY-066).
