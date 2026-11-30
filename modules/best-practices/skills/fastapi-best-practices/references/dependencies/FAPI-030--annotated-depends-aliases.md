---
type: Best-Practice Rule
title: Declare dependencies as `Annotated[T, Depends(fn)]` and reuse via type aliases
description: Declare dependencies as `Annotated[T, Depends(fn)]` and reuse via `TypeAlias` / assignment aliases (mind the PEP 695 `type` alias caveat).
tags: [typing, dependencies]
---

**What.** Write dependencies as `param: Annotated[T, Depends(fn)]`, and
hoist recurring ones into a module-level alias
(`CurrentUser = Annotated[User, Depends(get_current_user)]`). Prefer this
over the legacy `param: T = Depends(fn)` default form.

**Why.** The `= Depends(fn)` form confuses type checkers — the parameter
reads as having a dependency object as its default, so mypy/pyright lose
the real type and IDE autocompletion degrades down the call chain.
`Annotated` keeps the type and the dependency metadata as separate
concerns, so both static analysis and FastAPI see what they need. The
alias also kills the repetition of spelling the same dependency on twenty
routes.

**How.**

```python
from typing import Annotated, TypeAlias
from fastapi import Depends

# Use assignment or TypeAlias — avoid Python 3.12+ PEP 695 `type CurrentUser = ...`,
# which creates a lazy TypeAliasType that older FastAPI/Pydantic builds may fail to
# unwrap as a Depends() marker.
CurrentUser: TypeAlias = Annotated[User, Depends(get_current_user)]

@router.get("/me")
async def me(user: CurrentUser) -> UserOut:
    return user
```

**When NOT to apply.** Nothing real — `Annotated` is the current
recommended form for all FastAPI ≥0.95. The only reason to see
`= Depends(...)` is an old codebase mid-migration.
