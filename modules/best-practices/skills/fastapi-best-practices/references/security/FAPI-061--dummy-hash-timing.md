---
type: Best-Practice Rule
title: Verify against a dummy hash when the user lookup misses (timing attack)
description: Verify against a lazy/pre-computed dummy hash (offloaded off the event loop, never hashed at import time) when the user lookup misses.
tags: [auth]
x-bp-when: auth
---

**What.** In `authenticate_user`, if the username isn't found, still run a
hash verification against a constant dummy hash (offloaded off the event
loop) before returning failure. Never compute the dummy hash at module
import time — use a pre-computed Argon2id hash string or compute it
lazily/in `lifespan`.

**Why.** Hashing is deliberately slow; a missing user that returns
immediately is measurably faster than a found user whose (wrong) password
gets hashed and compared. That timing difference lets an attacker
enumerate valid usernames. Running the verification unconditionally makes
both paths take the same time. Computing `DUMMY_HASH = password_hash.hash(...)`
at module import time stalls every worker startup, CLI invocation, and
pytest import.

**How.**

```python
from functools import lru_cache
from starlette.concurrency import run_in_threadpool


@lru_cache(maxsize=1)
def get_dummy_hash() -> str:
    # Computed once lazily (or store a pre-computed Argon2id hash constant matching your params)
    return password_hash.hash("dummy-password-never-matched")


async def authenticate_user(username: str, password: str, repo: UserRepo) -> User | None:
    user = await repo.get_by_username(username)
    if user is None:
        await run_in_threadpool(password_hash.verify, password, get_dummy_hash())
        return None
    ok, updated_hash = await run_in_threadpool(
        password_hash.verify_and_update, password, user.hashed_password
    )
    if not ok:
        return None
    if updated_hash is not None:
        await repo.update_password_hash(user.id, updated_hash)
    return user
```

**When NOT to apply.** Threat models where username enumeration is a
non-issue because usernames are already public (e.g. they're email
addresses you publish) — though the cost of the dummy verify is tiny, so
there's little reason to drop it.
