---
type: Best-Practice Rule
title: Use `model_dump(exclude_unset=True)` for `PATCH` updates and `extra="forbid"` on strict input schemas
description: Use `payload.model_dump(exclude_unset=True)` for `PATCH` updates (preserving explicit `null`s) and `ConfigDict(extra="forbid")` on strict input schemas.
tags: [input-validation, schema]
---

**What.** On `PATCH` routes, model optional update fields with default
`None`, extract only the fields the client actually sent via
`payload.model_dump(exclude_unset=True)`, and set
`model_config = ConfigDict(extra="forbid")` on strict input schemas so
unknown or misspelled keys fail with 422 instead of being silently
dropped.

**Why.** Two subtle bugs hit `PATCH` endpoints without this pattern:

1. **`exclude_none=True` breaks clearing nullable columns.** If a client
   sends `{"bio": null}` to clear their bio, `exclude_none=True` strips
   `"bio"` along with omitted fields. Conversely, a plain `model_dump()`
   overwrites omitted fields with `None`. `exclude_unset=True` preserves
   explicit `null` values while omitting keys the client did not send.
2. **Default `extra="ignore"` turns client typos into silent 200s.** A
   client sending `{"dispaly_name": "Ada"}` gets a `200 OK` with zero
   fields changed. `ConfigDict(extra="forbid")` surfaces the typo
   immediately as a `422`.

**How.**

```python
from pydantic import BaseModel, ConfigDict


class UserPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str | None = None
    bio: str | None = None


@router.patch("/users/{user_id}")
async def update_user(user_id: int, payload: UserPatch, db: DbSession) -> UserOut:
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(user, field, value)  # explicit {"bio": null} clears bio; omitted keys untouched
    await db.commit()
    return UserOut.model_validate(user)
```

If a non-nullable column (`display_name`) is optional in `UserPatch`
only because it may be omitted, guard against an explicit `null` with a
validator or reject `None` when `"display_name" in updates`.

**When NOT to apply.** Webhook receivers or forward-compatible event
ingesters where upstream producers add fields freely (`extra="ignore"`
is intentional there), or `PUT` full-replacement endpoints where all
fields are required.
