---
type: Best-Practice Rule
title: Use ephemeral tool mounts (`RUN --mount=from=<image>`) for build-only CLI tools
description: Use ephemeral tool mounts (`RUN --mount=from=<image@sha256:...>,source=...,target=...`) for build-only CLI tools so they never enter any image layer.
tags: [image-size, supply-chain]
x-bp-when: dockerfile
---

**What.** When a stage needs a standalone build-only binary (`uv`, `buf`,
`protoc`, `tailwindcss`, `yq`) for one or two `RUN` steps and does not need it
at runtime, mount it ephemerally with
`RUN --mount=from=<image@sha256:...>,source=...,target=...` instead of
`COPY`ing or installing it into a layer.

**Why.** `COPY --from` commits the tool binary into a layer (which ships in
single-stage images and bloats builder layer exports in multi-stage CI caches).
An ephemeral `--mount=from=` injects the binary read-only for that single `RUN`
and leaves zero bytes in the image or exported layer cache. Renovate's
Dockerfile manager tracks and updates digest-pinned `RUN --mount=from=`
references alongside `FROM` and `COPY --from` (UV-001, SEC-010).

**How.**

```dockerfile
# syntax=docker/dockerfile:1
# uv is mounted only for this RUN — never enters any layer
RUN --mount=from=ghcr.io/astral-sh/uv:0.13.7@sha256:96f40d3904aad8d0bd010539001d36c8e2188b981e1334471a90c4a1d93bb490,source=/uv,target=/bin/uv \
    --mount=type=cache,id=uv-${TARGETARCH:-amd64},target=/root/.cache/uv,sharing=locked \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-install-project --no-dev
```

**When NOT to apply.** Multi-stage builder stages that run the tool across many
`RUN` instructions and discard the entire builder stage anyway — a single
`COPY --from=<image> /tool /usr/local/bin/` is cleaner to read there.
