---
type: Best-Practice Rule
title: Install `uv` via `COPY --from=ghcr.io/astral-sh/uv:VERSION@sha256:DIGEST`
description: Install `uv` via `COPY --from=ghcr.io/astral-sh/uv:VERSION@sha256:DIGEST /uv /uvx /bin/`. Pin the literal version+digest pair (SEC-010) and verify it with `gh attestation verify`; the uv image is distroless, so the copy carries no extra weight.
tags: [pinning, supply-chain]
x-bp-when: uv
---

**What.** Don't `pip install uv` or `curl | sh` to bootstrap. Use Astral's
distroless uv image as a source stage and copy the binary out:

```dockerfile
COPY --from=ghcr.io/astral-sh/uv:0.13.7@sha256:96f40d3904aad8d0bd010539001d36c8e2188b981e1334471a90c4a1d93bb490 /uv /uvx /bin/
```

**Why.** Three reasons:

1. **No bootstrap dependencies.** The distroless uv image contains the static `uv` binary and nothing else — no Python, no shell, no package manager. Copying it doesn't pull in installer dependencies that bloat the build stage.
2. **Cacheable.** `COPY --from=image` is a layer the BuildKit cache can deduplicate across builds, even when manifests change.
3. **Pinnable.** Astral publishes per-version tags and digests. Pin the literal version+digest pair (SEC-010) so the install is reproducible and Renovate can keep the pair updated together.

**How.**

```dockerfile
# syntax=docker/dockerfile:1
FROM python:3.13-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS base

# Astral's uv image is distroless — just the binary
COPY --from=ghcr.io/astral-sh/uv:0.13.7@sha256:96f40d3904aad8d0bd010539001d36c8e2188b981e1334471a90c4a1d93bb490 /uv /uvx /bin/
```

Pin the literal version (`0.13.7`) and digest as a single pair (SEC-010).
Bumping `0.13.7` → `0.13.8` without updating the digest will silently
pull `0.13.7` (the digest wins). Renovate's Dockerfile manager handles
this lockstep if you configure it. It reads image references in
`COPY --from` and `RUN --mount=from=` as well as `FROM` (its docs example
for the latter is `ghcr.io/astral-sh/uv`), so this line is covered
([Renovate Dockerfile manager](https://docs.renovatebot.com/modules/manager/dockerfile/)).
(The pair above is the multi-arch index
digest of `ghcr.io/astral-sh/uv:0.13.7`, checked with
`docker buildx imagetools inspect`; resolve your own pin the same way.)

Verify the image's provenance before trusting a new pin — Astral publishes
GitHub attestations for its images:

```bash
gh attestation verify --owner astral-sh oci://ghcr.io/astral-sh/uv:0.13.7
```

Cite: [uv Docker guide](https://docs.astral.sh/uv/guides/integration/docker/).

**Multi-arch caveat.** Astral publishes per-architecture digests for
`linux/amd64` and `linux/arm64`. When you build for both architectures
(e.g. `docker buildx build --platform linux/amd64,linux/arm64`), pin
the **manifest list digest** (the top-level `sha256:` shown on the
registry's image overview), not a per-arch digest — otherwise the
non-matching arch silently fails or pulls something stale. If you only
build for one arch, the per-arch digest is fine.

Variant tags exist for people who want uv pre-installed in a fuller
base (`alpine`, `debian`, `debian-slim`,
`python3.11`–`python3.15` × `trixie`/`trixie-slim`/`alpine`, and
`python3.10`–`python3.14` × `-dhi` for Docker Hardened Images; checked
against the registry at uv 0.13.7, see the
[uv Docker guide's image list](https://docs.astral.sh/uv/guides/integration/docker/#available-images)). Note the `bookworm`/`bookworm-slim`
tags were **removed in uv 0.10.0** when the Debian base moved to Trixie
(see UV-011) — use `trixie-slim`. Astral's own
[example repo](https://github.com/astral-sh/uv-docker-example) uses
`ghcr.io/astral-sh/uv:python3.12-trixie-slim` as a *base* (single-stage)
rather than copying out of the distroless image — both forms are
legitimate, with the copy-from-distroless pattern being preferred when
you want strict control over the base layer.

**When NOT to apply.** When you can't reach ghcr.io from your build
runner (air-gapped or restricted CI). Then fall back to the standalone
installer, with the version in the URL path so the script is pinned:
`curl -LsSf https://astral.sh/uv/0.12.17/install.sh | sh` (the uv Docker
guide's equivalent is `ADD https://astral.sh/uv/0.12.17/install.sh /uv-installer.sh`
then `RUN sh /uv-installer.sh`; add `--checksum=` per DOCKER-026).
Cite: [uv installation — standalone installer](https://docs.astral.sh/uv/getting-started/installation/).
