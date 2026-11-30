---
type: Best-Practice Rule
title: Type secret fields as `SecretStr`
description: Type secret fields as `SecretStr`.
tags: [secrets, logging]
---

**What.** Fields holding secrets — API keys, the JWT signing key, DB
passwords — are typed `SecretStr` in `BaseSettings`. Read the raw value
only at the point of use with `.get_secret_value()`.

**Why.** A plain `str` secret shows up in `repr()`, in logs that dump the
settings object, and in exception tracebacks. `SecretStr` renders as
`**********` in all default string conversions, so an accidental
`logger.info(settings)` or a traceback can't spill the credential.

**How.**

```python
from pydantic import SecretStr

class Settings(BaseSettings):
    jwt_secret: SecretStr

# at the use site only
token = jwt.encode(payload, settings.jwt_secret.get_secret_value(), algorithm="HS256")
```

**When NOT to apply.** Non-secret config (hostnames, ports, feature
flags) — `SecretStr` there just adds `.get_secret_value()` noise for no
protection.
