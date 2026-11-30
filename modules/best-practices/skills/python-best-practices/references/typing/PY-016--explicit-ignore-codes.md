---
type: Best-Practice Rule
title: "`# type: ignore[code]` and `# noqa: CODE` always with explicit code"
description: "`# type: ignore[code]` and `# noqa: CODE` always with the explicit code — never bare. Bare ignores swallow future errors silently."
tags: [typing, linting]
---

**What.** Suppression comments must name the rule:

```python
# CORRECT
result = some_untyped_lib.get()  # type: ignore[no-any-return]
import os  # noqa: F401  (intentionally unused, re-exported)

# WRONG — bare suppression
result = some_untyped_lib.get()  # type: ignore
import os  # noqa
```

**Why.** Bare suppressions are a long-term tax:

1. **They swallow future errors silently.** A bare `# type: ignore` suppresses *every* type error on that line, forever. Later, when a real type error appears on the same line (you refactored something, the library changed), it's silently hidden. The bug surfaces in production, not in CI.
2. **They can't be cleaned up.** `# noqa` without a code can't be flagged as "the suppressed rule no longer fires." With the code, ruff's `RUF100` rule flags any `# noqa: F401` on a line that doesn't have `F401` anymore.
3. **They obscure intent.** `# type: ignore  # mypy is wrong here` doesn't tell future readers *what* mypy was wrong about. `# type: ignore[arg-type]` does.

mypy's `warn_unused_ignores = true` (part of strict mode, PY-012)
catches `# type: ignore` lines that no longer have an error — but
only when the code is included. Bare ignores escape this check.
The bracketed codes are mypy's; pyright ignores them, so under
pyright/basedpyright use `# pyright: ignore[rule]` instead (PY-093).

**How.**

```python
# Right way
def process(data):  # type: ignore[no-untyped-def]
    # legitimately untyped: third-party callback signature
    return data * 2

# Multiple codes on the same line
result = library_call()  # type: ignore[no-any-return, attr-defined]

# Always include a one-line reason if it's not obvious
config_loader = LegacyConfigLoader()  # type: ignore[abstract]  # legacy concrete class lacks @final marker
```

For ruff:

```python
import os  # noqa: F401  — re-exported from this module
import unused_import  # noqa: F401  — keeps backwards compat with v1 API
```

Enable detection of unused suppressions:

```toml
[tool.ruff.lint]
select = ["RUF100"]   # PY-025 — flag unused noqa
```

```toml
[tool.mypy]
warn_unused_ignores = true   # part of strict mode
```

**When NOT to apply.** Never. Bare ignores are always wrong; the
rule has no real exceptions. If the code is *truly* unsuppressable
(third-party library breaks the type checker in some weird way), at
least pick the most specific error code and document with a comment.
