---
type: Best-Practice Rule
title: "`COPY` only what's needed; rely on `.dockerignore`"
description: "`COPY` only what's needed; rely on `.dockerignore` to keep context small."
tags: [image-size, secrets]
x-bp-when: dockerfile
---

**What.** Prefer explicit `COPY src/ ./src/` over `COPY . .`. Combined with a
strict `.dockerignore`, this keeps the build context small and predictable.

**Why.** `COPY . .` is a footgun: it picks up whatever is in the working
directory, including secrets that were accidentally placed there (`.env`,
private keys), large local caches (`__pycache__`, `node_modules`), and
artifacts from previous builds. It also inflates the build context Docker
sends to the daemon, slowing every build.

**How.**

- Be specific about what gets copied: `COPY src/ pyproject.toml ./`.
- Pair with a `.dockerignore` that excludes everything irrelevant (see SEC-001).
- When you do need `COPY . .` (e.g. Go monorepos), make the `.dockerignore` aggressive.

**When NOT to apply.** Simple repos where the build context is genuinely the
whole repo and `.dockerignore` is comprehensive. Even then, the explicit form
is more self-documenting.
