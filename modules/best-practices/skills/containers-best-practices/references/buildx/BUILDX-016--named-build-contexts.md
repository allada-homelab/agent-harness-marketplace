---
type: Best-Practice Rule
title: Use named build contexts (`--build-context`) to share monorepo siblings without widening `.`
description: Use named build contexts (`--build-context common=libs/common` or Compose `additional_contexts`) to pull sibling monorepo dirs without widening `.` to the whole repo root.
tags: [monorepo, build-performance]
x-bp-when: dockerfile
---

**What.** When a service Dockerfile in a monorepo needs a sibling directory
(e.g., shared `libs/common/` or prebuilt frontend assets) in addition to its
own service directory, pass it as a **named build context**
(`docker buildx build --build-context common=./libs/common ./services/api` or
`contexts` in `docker-bake.hcl` / Compose `build.additional_contexts`) and
read it via `COPY --from=common` or `RUN --mount=from=common,...`.

**Why.** The naive workaround is setting the build context to the entire
monorepo root (`.`), which forces Docker to hash and transfer every unrelated
service's files and requires maintaining complex per-service `.dockerignore`
overrides. Named build contexts keep each service's primary context small and
cache-isolated while giving explicit read-only access to shared siblings.

**How.**

```dockerfile
# syntax=docker/dockerfile:1
FROM python:3.13-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS builder
WORKDIR /app
# Pull only the named sibling context — primary context stays ./services/api
COPY --from=common --link ./ /app/libs/common/
```

```bash
docker buildx build \
  --build-context common=./libs/common \
  -t ghcr.io/myorg/api:latest \
  ./services/api
```

In `docker-bake.hcl`:

```hcl
target "api" {
  context = "./services/api"
  contexts = {
    common = "./libs/common"
  }
}
```

Cite: [Build contexts — additional build contexts](https://docs.docker.com/build/concepts/context/#additional-build-contexts),
[Compose build — additional_contexts](https://docs.docker.com/reference/compose-file/build/#additional_contexts).

**When NOT to apply.** Single-package repositories where `.` is already the
service root, or uv/pnpm/Go workspaces that intentionally resolve a single
root lockfile from the repo root.
