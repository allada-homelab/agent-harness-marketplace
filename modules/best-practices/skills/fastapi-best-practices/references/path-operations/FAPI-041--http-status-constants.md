---
type: Best-Practice Rule
title: Use `status.HTTP_*` constants and semantic codes (`201` create, `204` delete)
description: Use `status.HTTP_*` constants and semantic codes (`201` create, `204` delete).
tags: [compatibility]
---

**What.** Declare non-200 status codes with `from fastapi import status`
constants, and use the semantically correct code: `201 Created` for
resource creation, `204 No Content` for deletes that return no body — not
a default `200`.

**Why.** Two problems with raw integers and wrong codes. Raw literals
(`status_code=201`) are typo-prone and unreadable. Wrong semantics break
contracts: a generated SDK client uses the status code to decide whether
to parse a body, so a `204` that returns content or a `200` that created a
resource confuses clients and violates REST expectations.

**How.**

```python
from fastapi import status

@router.post("/users/", status_code=status.HTTP_201_CREATED)
async def create_user(user: UserIn) -> UserOut: ...

@router.delete("/users/{uid}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user(uid: int) -> None: ...
```

**When NOT to apply.** A plain `200` read endpoint needs no
`status_code=` at all — the rule is about *non-200* codes and getting
creation/deletion semantics right, not annotating every route.
