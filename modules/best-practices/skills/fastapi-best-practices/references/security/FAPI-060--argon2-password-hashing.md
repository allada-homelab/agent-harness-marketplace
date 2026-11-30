---
type: Best-Practice Rule
title: Hash passwords with Argon2 via `pwdlib`; never plaintext, MD5, or SHA-1
description: Hash passwords with Argon2 via `pwdlib` and offload `.hash()` / `.verify()` off the event loop (`run_in_threadpool`); never plaintext, MD5, or SHA-1.
tags: [auth, secrets]
x-bp-when: auth
---

**What.** Use `pwdlib` for password hashing and verification:
`PasswordHash.recommended()` selects Argon2. FastAPI's own security
tutorial uses `pwdlib[argon2]` (it moved off `passlib[bcrypt]`). Always
offload Argon2 hashing and verification off the asyncio event loop
(`run_in_threadpool`).

**Why.** Plaintext, MD5, and SHA-1 password storage have been cracked in
bulk from real breaches (LinkedIn 2012, RockYou). Fast general-purpose
hashes are GPU-crackable at scale; Argon2 is memory-hard, the Password
Hashing Competition winner, and the current OWASP recommendation. Because
Argon2 is intentionally slow (~50–200 ms per hash), calling `.hash()` or
`.verify()` directly inside an `async def` route stalls the entire event
loop for every concurrent request (FAPI-040); `argon2-cffi` releases the
GIL in C, so `run_in_threadpool` keeps the loop responsive.

**How.**

```python
from pwdlib import PasswordHash
from starlette.concurrency import run_in_threadpool

password_hash = PasswordHash.recommended()

# Offload off the event loop in async routes (argon2-cffi releases the GIL):
hashed = await run_in_threadpool(password_hash.hash, plain_password)             # registration
ok, updated_hash = await run_in_threadpool(
    password_hash.verify_and_update, plain_password, stored_hash
)                                                                                # login + transparent rehash
```

Install with `uv add "pwdlib[argon2]"`.

**When NOT to apply.** Migrating an existing bcrypt store can keep
verifying bcrypt hashes while re-hashing to Argon2 on next successful
login (`PasswordHash((Argon2Hasher(), BcryptHasher()))` with
`verify_and_update`) — don't force a flag-day rehash you can't do (you
never have the plaintext at rest). Never an excuse to keep MD5/SHA-1.
