---
type: Best-Practice Rule
title: Migrate off the removed `bookworm` uv base tags to `trixie`
description: Migrate off the removed `bookworm` uv base tags to `trixie` (uv 0.10.0 dropped `bookworm`/`bookworm-slim`).
tags: [deprecation, compatibility]
x-bp-when: uv
---

**What.** uv 0.10.0 removed the `bookworm` / `bookworm-slim` image tags
when the Debian base moved to Trixie (Debian 13). Pinned references to
`ghcr.io/astral-sh/uv:python3.X-bookworm-slim` no longer resolve on
current uv image tags — use the `trixie-slim` variant.

**Why.** A Dockerfile pinning a `bookworm` uv tag silently breaks the day
it can no longer pull that tag (or keeps building from a stale cached
layer while the rest of the ecosystem moves to Trixie). The Alpine line
similarly moved to 3.22+; Python 3.8 base variants were dropped.

**How.**

```dockerfile
# before: FROM ghcr.io/astral-sh/uv:python3.13-bookworm-slim
FROM ghcr.io/astral-sh/uv:python3.13-trixie-slim
```

If you copy the binary out of the distroless image (UV-001), only the
version+digest pin matters — this rule is about the *base-image* variant
tags.

**When NOT to apply.** Images deliberately pinned to an older uv release
by digest that still publishes `bookworm` — but new pulls and upgrades
will hit the removal, so plan the move.
