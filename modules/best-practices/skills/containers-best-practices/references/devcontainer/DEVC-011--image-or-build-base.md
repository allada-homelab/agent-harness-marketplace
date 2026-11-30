---
type: Best-Practice Rule
title: Prefer `image` or `build` + pinned base; avoid ambiguous Dockerfile references
description: Prefer `image` or `build` + a pinned base; avoid bare `Dockerfile` references that resolve ambiguously.
tags: [pinning, reproducibility]
x-bp-when: devcontainer
---

**What.** Be explicit about how the container image is sourced:

- `"image": "mcr.microsoft.com/devcontainers/python:3-3.12-trixie"` — use a pre-built image, pinned per DEVC-026.
- `"build": { "dockerfile": "Dockerfile" }` — build a custom image.
- `"dockerComposeFile": "../docker-compose.yml"` — use compose.

Pick one and pin the base.

**Why.** Mixing modes or leaving versions unpinned causes drift between
contributors. `mcr.microsoft.com/devcontainers/python:latest` will be a
different Python next month — and your `uv` lockfile won't tell you why
imports started failing.

**How.**

```jsonc
{
  "name": "myapp-dev",
  "build": {
    "dockerfile": "Dockerfile",
    "args": { "PYTHON_VERSION": "3.12" }
  }
}
```

With the Dockerfile pinning its base:

```dockerfile
ARG PYTHON_VERSION=3.12
FROM mcr.microsoft.com/devcontainers/python:${PYTHON_VERSION}@sha256:...
```

**When NOT to apply.** When sharing a compose stack with production is the
right call (`dockerComposeFile` mode) — then the base pinning lives in
the compose file's image references.
