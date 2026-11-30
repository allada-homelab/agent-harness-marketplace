---
type: Best-Practice Rule
title: Pin base image OS codenames alongside multi-arch manifest-list digests
description: Pin base image OS codenames (`-trixie`, `-bookworm`, `alpine:3.23`) alongside multi-arch manifest-list digests so OS major bumps never silently swap libc/OpenSSL ABI.
tags: [pinning, reproducibility]
x-bp-when: dockerfile
---

**What.** Include the OS codename or distro minor in every base image tag
(`python:3.13-slim-trixie`, `node:24-trixie-slim`, `golang:1.26-trixie`,
`alpine:3.23`), paired with the top-level **multi-arch OCI manifest-list
digest** (`@sha256:...`), not a single-architecture manifest digest.

**Why.** Two distinct breakages:
1. A codename-less tag like `python:3.13-slim` or `node:22-slim` silently jumps Debian major releases (e.g., Bookworm → Trixie) on upstream release day, swapping `glibc` and `OpenSSL` versions and breaking native extensions or `apt-get` package names.
2. Pinning a per-architecture digest (e.g., `amd64`'s manifest digest instead of the index digest) breaks multi-platform `buildx` builds (`--platform linux/amd64,linux/arm64`) with a platform-mismatch error or pulls the wrong arch (generalizing UV-001's multi-arch caveat to every `FROM`).

**How.** Resolve the top-level manifest-list digest with:

```bash
docker buildx imagetools inspect python:3.13-slim-trixie --format '{{.Manifest.Digest}}'
```

Then pin both the OS-codename tag and index digest literally (SEC-010):

```dockerfile
FROM python:3.13-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS base
```

**When NOT to apply.** Single-architecture images targeting a registry that
only stores single-arch manifests, or images whose tag scheme has no OS
codename (`scratch`, `ghcr.io/astral-sh/uv:0.13.7` distroless).
