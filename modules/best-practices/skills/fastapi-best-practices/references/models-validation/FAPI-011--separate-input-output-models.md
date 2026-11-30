---
type: Best-Practice Rule
title: Use separate input and output models so secrets never leak into responses
description: Use separate input and output models so secrets never leak into responses.
tags: [secrets, schema]
---

**What.** Don't reuse one model for both the request body and the
response when it carries fields that must not go back to the client
(passwords, internal flags, audit columns). Define `UserIn` with the
sensitive field and a `UserOut`/`BaseUser` without it, and use the output
model as the return annotation.

**Why.** A single `User` model returned from a create endpoint echoes the
submitted password straight back. With a separate output model, FastAPI
does the protecting: it filters the response to the fields of the
declared return type (or `response_model`), so returning the `UserIn`
instance still sends only `BaseUser`'s fields. Type checkers don't catch
this: `UserIn` is a subclass of `BaseUser`, so "The editor, mypy, and
other tools won't complain about this"
([FastAPI — Return Type and Data Filtering](https://fastapi.tiangolo.com/tutorial/response-model/#return-type-and-data-filtering)).
The filtering is runtime behavior, so cover it with a test that asserts
the secret field is absent from the response.

**How.**

```python
from fastapi import status

class BaseUser(BaseModel):
    username: str
    email: str

class UserIn(BaseUser):
    password: str          # inbound only

class UserOut(BaseUser):
    model_config = ConfigDict(from_attributes=True)
    id: int                # server-assigned; never accepted on input

@router.post("/users/", status_code=status.HTTP_201_CREATED)
async def create_user(user: UserIn) -> UserOut:   # FastAPI filters to UserOut fields
    ...
```

**When NOT to apply.** Models with no sensitive or internal fields (a
public `Tag` with `id`/`name`) can be shared input and output — the
split is overhead with nothing to protect.
