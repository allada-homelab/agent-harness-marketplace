---
type: Best-Practice Rule
title: Never put secrets, PII, or session state in a JWT payload, and enforce `algorithms=` + required claims on decode
description: "Never put secrets, PII, or session state in a JWT payload, and pass an explicit `algorithms=` allow-list + `require: [\"exp\", \"sub\"]` to `jwt.decode`."
tags: [auth, secrets]
x-bp-when: auth
---

**What.** A JWT is base64-encoded and signed, **not encrypted** — anyone
holding the token can read the payload. Store only the minimum
non-sensitive claims needed to identify the subject and authorize:
`sub`, `exp`, and optionally `scope`. When verifying with `jwt.decode`,
always pass an explicit `algorithms=[...]` allow-list and
`options={"require": ["exp", "sub"]}`.

**Why.** Tokens travel in headers, sit in browser storage or cookies,
land in proxy access logs, and show up in packet captures — PII in a
payload leaks everywhere the token passes. On the verification side,
omitting an explicit `algorithms=` allow-list (or accepting the token's
own header algorithm) enables `alg: none` and RS256-to-HS256
key-confusion attacks, and omitting `require: ["exp", "sub"]` accepts
tokens with no expiration claim at all.

**How.**

```python
import jwt

JWT_ALGORITHM = "HS256"

# Encode — minimal claims, always with exp
to_encode = {"sub": str(user.id), "exp": expire, "scope": " ".join(scopes)}
token = jwt.encode(
    to_encode,
    settings.jwt_secret.get_secret_value(),
    algorithm=JWT_ALGORITHM,
)

# Decode — explicit algorithm allow-list and mandatory claims
payload = jwt.decode(
    token,
    settings.jwt_secret.get_secret_value(),
    algorithms=[JWT_ALGORITHM],
    options={"require": ["exp", "sub"]},
)
```

Use **PyJWT** (`pyjwt`) for `jwt.encode` / `jwt.decode` — FastAPI's
current security tutorial uses it; the older `python-jose` is effectively
unmaintained. Fetch profile data in `get_current_user` from `sub`
server-side, never from the token.

**When NOT to apply.** Never store secrets/PII in the payload. If you
genuinely must carry confidential data in a token, that's JWE (encrypted
JWT), a different mechanism — not a signed JWT with extra claims.
