---
type: Best-Practice Rule
title: Don't disable BuildKit (`DOCKER_BUILDKIT=0`)
description: Don't disable BuildKit (`DOCKER_BUILDKIT=0`) in CI or build scripts; the legacy builder is deprecated and breaks modern Dockerfile syntax (pair with DOCKER-027).
tags: [deprecation, compatibility]
x-bp-when: dockerfile
---

**What.** Never set `DOCKER_BUILDKIT=0` in CI configs, Makefiles, or shell
scripts. BuildKit has been the default builder since Docker Engine 23.0 (and
`docker buildx` always drives BuildKit); the legacy builder is deprecated. Pair
with `# syntax=docker/dockerfile:1` in every Dockerfile (DOCKER-027).

**Why.** Forcing the legacy builder via `DOCKER_BUILDKIT=0` silently breaks
`RUN --mount=type=cache` (DOCKER-009), `--mount=type=secret` (SEC-006),
`--mount=type=ssh` (SEC-020), `HEREDOC` syntax, `COPY --link`/`--exclude`/`--parents`,
parallel multi-stage execution (DOCKER-043), and SBOM/provenance attestations.

Cite: [BuildKit](https://docs.docker.com/build/buildkit/),
[legacy builder deprecation](https://docs.docker.com/engine/deprecated/#legacy-builder-for-linux-images).

**How.** Remove any `DOCKER_BUILDKIT=0` environment overrides (and drop
obsolete `DOCKER_BUILDKIT=1` boilerplate on Engine ≥23.0). In GitHub Actions,
initialize Buildx with a pinned action (BUILDX-010):

```yaml
- uses: docker/setup-buildx-action@f87e5991a6d7451dcb8d9637bfbc97413f497069 # v4.4.1
```

**When NOT to apply.** Windows containers (where BuildKit still lacks feature
parity). Otherwise, never disable BuildKit.
