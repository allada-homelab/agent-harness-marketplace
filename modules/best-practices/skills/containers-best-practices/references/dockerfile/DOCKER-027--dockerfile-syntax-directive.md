---
type: Best-Practice Rule
title: Pin `# syntax=docker/dockerfile:1` at the top of every Dockerfile
description: Pin `# syntax=docker/dockerfile:1` at the top of every Dockerfile; don't pin an older minor like `:1.8`, except pin a full version when the file sets `# check=error=true`.
tags: [pinning, compatibility]
x-bp-when: dockerfile
---

**What.** The very first line of every Dockerfile should be the syntax
directive:

```dockerfile
# syntax=docker/dockerfile:1
```

This pins the BuildKit *frontend* parser — independent of the Docker
engine version — to the current stable v1 release of the Dockerfile
language. Build checks (`docker build --check`, DOCKER-029) need
Dockerfile frontend ≥1.8, which `:1` already tracks.

**Why.** Without the directive, BuildKit falls back to whatever frontend
the engine ships with — which on older hosts is years behind. The
features that *silently* degrade or stop working:

- `RUN --mount=type=cache` / `--mount=type=secret` / `--mount=type=ssh` (DOCKER-009, SEC-006, SEC-020).
- `RUN <<EOF` heredoc syntax (DOCKER-014).
- `COPY --link` / `ADD --link` (DOCKER-016).
- `COPY --exclude=` / `ADD --exclude=` (DOCKER-028) — stable since 1.19; `COPY --parents` (DOCKER-031) — stable since 1.20.
- `ADD --checksum=` (≥1.6, SEC-017) and `ADD --unpack=` (≥1.17).
- `RUN --mount=type=secret,env=` (≥1.10, SEC-006).
- `# check=...` directives and `--check` lint pragmas (DOCKER-029) — require ≥1.8.

The failure mode is usually a confusing parse error ("unknown flag:
--mount") on the older host, *not* a clear "your frontend is too old"
message. The fix is one line at the top of the file — there is no good
reason to omit it.

Cross-link [SEC-002](../security-build/SEC-002--disable-buildkit.md).
SEC-002 guards against legacy `DOCKER_BUILDKIT=0` overrides; DOCKER-027 is the
per-file declaration that the file targets a known frontend version.

**How.** First line, always:

```dockerfile
# syntax=docker/dockerfile:1
FROM python:3.13-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7
```

Don't pin a minor to "require" a feature: `:1` always resolves to the
newest stable 1.x, so `:1.8` is a *downgrade* that freezes you out of
every later flag (`--exclude`, `--parents`, `env=` secrets) and security
fix. Pin a full version (or digest) only for a hard reproducibility
requirement, or when the file sets `# check=error=true` (below), and bump
it deliberately.

Docker's [Dockerfile overview](https://docs.docker.com/build/concepts/dockerfile/#dockerfile-syntax)
says: "We recommend using `docker/dockerfile:1`, which always points to
the latest release of the version 1 syntax." The reference adds that `:1`
"causes BuildKit to pull the latest stable version of the Dockerfile
syntax before the build"
([syntax](https://docs.docker.com/reference/dockerfile/#syntax)). That
tracks both minor and patch updates, so you get new features and security
fixes without manual bumps.

**When NOT to apply.** Never omit the directive. Even one-line throwaway
Dockerfiles cost nothing to annotate, and the line is the difference
between "works on my laptop" and "works on every BuildKit ≥0.10 host."
The directive is ignored by the legacy (pre-BuildKit) builder, so there's
no compatibility downside. The one exception is to the floating `:1`, not
to the directive: a file that sets `# check=error=true` (DOCKER-029)
should pin a full version (`# syntax=docker/dockerfile:1.28.0`).
The reference recommends this because otherwise "your build may start to
fail when new checks are added in the future versions"
([check](https://docs.docker.com/reference/dockerfile/#check)).
