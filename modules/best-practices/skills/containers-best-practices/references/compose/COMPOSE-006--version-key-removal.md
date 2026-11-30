---
type: Best-Practice Rule
title: Remove the top-level `version:` key
description: Compose v2 ignores the top-level `version:` key — remove it from new files.
tags: [deprecation, configuration]
x-bp-when: compose
---

**What.** Compose v2 ignores the top-level `version:` key. Files starting
with `version: "3.8"` are still parsed, but the directive does nothing —
remove it for clarity.

**Why.** The `version:` key was meaningful in Compose v1 (Python). Compose
v2 (Go, the current implementation in `docker compose`) follows the
[Compose Specification](https://github.com/compose-spec/compose-spec), which
is unversioned. Leaving `version:` in causes warnings on newer Compose
versions and gives a false sense of pinning that does nothing.

**How.**

```yaml
# good
services:
  api:
    image: myapp:latest
```

```yaml
# stale — version: is ignored, remove it
version: "3.8"
services:
  api:
    image: myapp:latest
```

**When NOT to apply.** When you genuinely need backward compatibility with
the deprecated Python `docker-compose` v1 binary. That binary is end-of-life
— migrate instead.
