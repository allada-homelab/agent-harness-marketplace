---
type: Best-Practice Rule
title: Set `pull_policy` explicitly for shared / production stacks
description: Set `pull_policy` explicitly on shared / production stacks; the default `missing` silently runs stale images for mutable tags other than `latest` (which is always pulled). `daily` / `weekly` / `every_<duration>` sit in between.
tags: [reproducibility, pinning]
x-bp-when: compose
generated: {by: "process:rules-sweep", at: "2026-12-21T14:06:14.887584Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T14:06:14.887584Z", x-bp-against: "docker/docs main@90c1b9e6bb98; uv 0.14.0; Engine 29.9.0; Compose 5.6.0"}
---

**What.** Compose's `pull_policy` controls when (or whether) Compose
pulls a service's image before starting it. Default is
`pull_policy: missing` (pull only if not present locally). Set it
explicitly when defaults bite you.

**Why.** Two real failure modes from leaving it at default:

1. **Stale tag** — you push a new `myimage:1.4` (or `:dev`, `:main`) to the registry, but a dev machine already has that tag cached locally. `compose up` doesn't pull; the dev runs old code and reports phantom bugs. (`latest` is the one tag Compose re-pulls even under `missing`.)
2. **Build vs pull confusion** — a service with both `image:` and `build:` defaults to pulling first, then falling back to build on failure. This isn't always what you want.

**How.**

```yaml
services:
  # Production: always pull the latest image at compose up
  api:
    image: ghcr.io/myorg/api:${API_TAG:-latest}
    pull_policy: always

  # Dev: always build locally, never pull (even if a registry image exists)
  worker:
    build: .
    image: myorg/worker:dev   # name for local cache
    pull_policy: build

  # Pinned-digest production: pull only if not present (default-ish, explicit)
  db:
    image: postgres:16-alpine@sha256:...
    pull_policy: missing
```

Cite: [compose-file pull_policy](https://docs.docker.com/reference/compose-file/container-spec/#pull_policy).

Valid values:

| Value | Behavior |
|---|---|
| `always` | Pull every `compose up`. Slowest but most up-to-date. Best for prod with mutable tags. |
| `missing` (default) | Pull only if not present locally — except the `latest` tag, which is always pulled even under `missing`. |
| `never` | Never pull. Build-only or strictly-local. |
| `build` | Always build (ignores existing local image, forces rebuild). Useful for dev. |
| `if_not_present` | Synonym for `missing`. |
| `daily`, `weekly`, `every_<duration>` | Pull if the last pull is older than the period (e.g. `every_12h`). A middle ground between `always` and `missing` for mutable non-`latest` tags. |

**When NOT to apply.** When you've pinned every service by digest
(SEC-010) — pulling is then a content-addressed no-op for cached
images, and `pull_policy` has no practical effect. Default `missing` is
fine.
