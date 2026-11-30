---
type: Best-Practice Rule
title: Configure Pydantic v2 models with `model_config = ConfigDict(...)`, not inner `class Config`
description: Configure Pydantic v2 models with `model_config = ConfigDict(...)`, not inner `class Config`.
tags: [schema, deprecation]
---

**What.** All Pydantic v2 model configuration goes in a class-level
`model_config = ConfigDict(...)`. The v1 inner `class Config:` still
works in v2 but is deprecated (`PydanticDeprecatedSince20`), and v1 keys
that v2 renamed, such as `orm_mode`, are **ignored** with only a
`UserWarning`.

**Why.** A warning is easy to miss. `class Config: orm_mode = True` on a
v2 model imports fine and does nothing ("'orm_mode' has been renamed to
'from_attributes'"), so the model looks correct until you notice ORM
attributes aren't being read off your SQLAlchemy objects. The v2 spelling
is `model_config = ConfigDict(from_attributes=True)`; without it,
`Model.model_validate(orm_obj)` won't pull attributes. Run tests with
warnings as errors (`filterwarnings = ["error"]`,
[PY-112](../../../python-best-practices/references/testing/PY-112--pytest-filterwarnings-error.md)) so both
warnings fail the suite instead of scrolling past.

**How.**

```python
from pydantic import BaseModel, ConfigDict

class ItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
```

**When NOT to apply.** Never on v2 — `class Config` is deprecated
there. If you're still on Pydantic v1 (FastAPI <0.100), `class Config` is
correct, but that's a migration to schedule, not a style choice.
