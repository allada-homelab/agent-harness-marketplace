---
type: Best-Practice Rule
title: "`TypedDict` / `@dataclass` / `pydantic.BaseModel` decision matrix"
description: "`TypedDict` for JSON / API shapes (no runtime cost); `@dataclass` for internal records (see PY-125); `pydantic.BaseModel` only at system boundaries needing runtime validation."
tags: [typing, schema]
---

**What.** Pick the data container based on what you actually need:

| Container | Best for | Cost |
|---|---|---|
| `TypedDict` | Typing the shape of JSON / API responses you already have | Zero runtime cost |
| `@dataclass` | Internal records, config structs, value objects | Stdlib; minimal runtime cost |
| `@dataclass(frozen=True)` / `NamedTuple` | Immutable, hashable records | Same as dataclass |
| `pydantic.BaseModel` | Validating untrusted input (API requests, env config) | Runtime validation; extra dependency |
| `attrs.define` | When you need dataclass features mypy doesn't fully support (validators, converters) | Extra dep; powerful |

**Why.** The trap is using one tool for everything:

1. **`pydantic` everywhere.** Pydantic does runtime validation. That's its value at API boundaries — but inside the application, you have *already validated* data. Re-validating on every internal data passing wastes CPU and forces an unnecessary dependency. A 50-field internal record that uses `BaseModel` is paying validation cost for data that was validated at the entrypoint hours ago.
2. **`TypedDict` for user input.** TypedDict provides *typing* but not *validation*. If you receive `{"age": "not_a_number"}` from an HTTP request and parse it as `User: TypedDict[{"age": int}]`, mypy thinks `user["age"]` is an int — but at runtime it's the string `"not_a_number"`. Type-checker says "fine," runtime says `TypeError` when you do arithmetic.
3. **`@dataclass` for ad-hoc dicts.** When the data is genuinely shaped like a dict (it comes from JSON, it'll go back to JSON, you index it by key), forcing it into a dataclass adds friction (`.field` syntax, custom serializers).

The decision is one question: *where does this data come from, and
who is responsible for validating it?*

**How.**

```python
# TypedDict — pure shape, no validation
from typing import TypedDict

class UserDict(TypedDict):
    id: int
    name: str
    email: str

def format_user(user: UserDict) -> str:
    return f"{user['name']} <{user['email']}>"

def build_user_payload(user_id: int, name: str, email: str) -> UserDict:
    return {"id": user_id, "name": name, "email": email}

# Dataclass — internal record, mutable (prefer slots=True, kw_only=True — PY-125)
from dataclasses import dataclass

@dataclass(slots=True, kw_only=True)
class Connection:
    host: str
    port: int
    retries: int = 3

# Frozen dataclass — immutable, hashable value object
@dataclass(frozen=True, slots=True, kw_only=True)
class Coordinate:
    x: float
    y: float

# Pydantic — validating untrusted input at a boundary
from pydantic import BaseModel, EmailStr, Field

class CreateUserRequest(BaseModel):
    name: str
    email: EmailStr        # validated
    age: int = Field(ge=0, le=150)

# Use the validated model at the boundary, then convert to a dataclass for internal use:
def handle_create_user(req: CreateUserRequest) -> User:
    return User(name=req.name, email=req.email, age=req.age)
```

**When NOT to apply.** Two real exceptions:

1. **Codebases that use Pydantic as the framework's data shape (FastAPI is the canonical example).** When the framework already does request/response validation via Pydantic, sticking with Pydantic for internal data avoids constant conversion. The "validation cost" is amortized over the framework's benefit.
2. **Microservices with heavy serialization round-trips.** When the same shape is hydrated/dehydrated frequently, a serialization-friendly framework (Pydantic, `msgspec`) may be a better default than `@dataclass` + manual `to_dict()` / `from_dict()` everywhere.
