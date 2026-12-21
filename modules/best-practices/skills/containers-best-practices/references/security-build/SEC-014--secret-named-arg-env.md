---
type: Best-Practice Rule
title: Don't put secrets in `ARG` or `ENV` names matching `*SECRET*` / `*TOKEN*` / `*PASSWORD*` / `*KEY*` / `*CREDENTIAL*`
description: Flag `ARG`/`ENV` names matching `*SECRET*` / `*TOKEN*` / `*PASSWORD*` / `*KEY*` / `*CREDENTIAL*` — values get baked into image metadata visible via `docker history` / `docker inspect`.
tags: [secrets, environment-variables]
x-bp-when: dockerfile
generated: {by: "process:rules-sweep", at: "2026-12-21T14:08:38.301178Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T14:08:38.301178Z", x-bp-against: "docker/docs main@90c1b9e6bb98; uv 0.14.0; Docker Engine 29.9.0; buildx v0.38.0; Compose v5.6.0"}
---

**What.** Scan Dockerfiles for `ARG` and `ENV` instructions whose names
match common secret-indicating patterns:
`*SECRET*`, `*TOKEN*`, `*PASSWORD*`, `*PASS*` (when not `BYPASS`/`COMPASS`),
`*KEY*` (when not `KEYRING`/`KEYBOARD`/public-key suffixes), `*CREDENTIAL*`,
`*PRIVATE*`, `*API_KEY*`, AWS-style `AWS_SECRET_*`, `AWS_SESSION_TOKEN`.

If any of these appear, the credential is being injected the wrong way.
Both `ARG` and `ENV` bake the value into image metadata visible via
`docker inspect` and `docker history`, and build arguments are also
recorded in the provenance attestation (values included under
`mode=max`). The build check `SecretsUsedInArgOrEnv` (DOCKER-029) flags
the same names mechanically.

**Why.** This is the dual to SEC-006 (use secret mounts for build-time
credentials) and SEC-009 (use file-mounted secrets for runtime). The
difference here: **it's not about the value, it's about the name**. Even
if the value is empty / overridden later, or removed with `ENV --unset`
(`docker/dockerfile:1-labs` only), the *presence* of a
secret-shaped ARG/ENV signals the wrong pattern was used somewhere — and
in practice the value is usually populated. `ENV --unset` drops the variable
(and a same-named build arg) from the image config and later steps, but the
reference says: Source: https://github.com/docker/docs/blob/90c1b9e6bb9884162748baaccceb78117404dc0e/_vendor/github.com/moby/buildkit/frontend/dockerfile/docs/reference.md

> Values set by earlier instructions remain in the image history.

Observed on Docker Engine 29.9.0 / buildx v0.38.0 (`1-labs`: `ARG TOKEN`,
`ENV TOKEN=$TOKEN`, `RUN true`, `ENV --unset TOKEN`, built with a dummy
value): `TOKEN` was gone from `Config.Env`, yet `docker history --no-trunc`
showed the value on 3 lines. Docker's own `ENV --unset` example removes a
path variable, so seeing it in a diff is not a fix for a secret. Examples:

- `ARG NPM_TOKEN` + `docker build --build-arg NPM_TOKEN=$TOKEN` → token visible in `docker history` of every layer below the `ARG` line, forever.
- `ENV DATABASE_PASSWORD=hunter2` → value visible in `docker inspect <container>`, `/proc/<pid>/environ`, and any framework that dumps env on crash (SEC-009 walks through this).
- `ARG AWS_SECRET_ACCESS_KEY` → the worst case; cloud credentials with broad blast radius, written into layer metadata.

Pattern-matching on the *name* catches the bug at review time without
needing to know the value.

**How.** What to flag:

```dockerfile
# all of these are problems regardless of value
ARG NPM_TOKEN
ARG GITHUB_TOKEN
ARG DATABASE_PASSWORD=hunter2
ENV API_KEY=sk-abc123
ENV AWS_SECRET_ACCESS_KEY=$AWS_SECRET_ACCESS_KEY
ENV JWT_SECRET
# not a fix: the value stays in `docker history`
ENV --unset NPM_TOKEN
# path is OK but the name pattern reads as secret-shaped — verify
ARG PRIVATE_KEY_PATH
```

Build-time secret → use a BuildKit secret mount (SEC-006):

```dockerfile
# good — env= needs Dockerfile syntax >= 1.10
RUN --mount=type=secret,id=npm_token,env=NPM_TOKEN \
    npm ci
```

```bash
docker buildx build --secret id=npm_token,env=NPM_TOKEN .
```

Runtime secret → use the compose `secrets:` block (SEC-009):

```yaml
services:
  api:
    secrets:
      - jwt_secret
secrets:
  jwt_secret:
    file: ./secrets/jwt_secret
```

**When NOT to apply.** Two genuine exceptions worth recognizing:

1. **Public keys / non-secret keys.** `ENV SIGNING_PUBLIC_KEY=...` or `ARG SSH_KNOWN_HOSTS_KEY` is fine — the name matches the pattern but the value is intentionally public.
2. **Pointers, not values.** `ENV SECRETS_DIR=/run/secrets` or `ENV API_KEY_FILE=/run/secrets/api_key` names a *path* and contains no secret material. Confirm the value before flagging.

In both cases, the name pattern is a heuristic that points at "look
closely here," not an automatic verdict. Inspect, then decide.
