---
type: Best-Practice Rule
title: Use BuildKit secret mounts for build-time credentials
description: Use BuildKit secret mounts for build-time credentials (`env=` exposes one as a variable, Dockerfile ≥1.10; `required=true` fails the step when the secret is missing instead of running with it empty; file mounts are `0400` root-owned, so set `uid=` after a non-root `USER`; compose grants a build secret only under `build.secrets`); never `ARG` them — build args persist in image history and provenance.
tags: [secrets]
x-bp-when: build-secrets
---

**What.** When the build genuinely needs a credential (private package
registry token, SSH key for a private git dep), pass it via
`RUN --mount=type=secret` or `--mount=type=ssh`, not `ARG` or `ENV`.

**Why.** `ARG NPM_TOKEN=...` bakes the token into the image's history and
metadata, and build arguments are also recorded in the build's
provenance attestation (with `mode=max` their values too — BUILDX-008).
Anyone with pull access to the image can recover it. The secret
mount makes the credential available only inside that specific `RUN` step,
in a tmpfs that disappears after the step completes — nothing persists
into the resulting layer.

**How.** SSH for private git deps:

```dockerfile
# syntax=docker/dockerfile:1
RUN --mount=type=ssh \
    git clone git@github.com:myorg/private-dep.git
```

```bash
ssh-add ~/.ssh/id_ed25519
docker buildx build --ssh default .
```

Token for a private package registry:

```dockerfile
# syntax=docker/dockerfile:1
RUN --mount=type=secret,id=npmrc,target=/root/.npmrc \
    npm ci
```

```bash
docker buildx build --secret id=npmrc,src=$HOME/.npmrc .
```

A tool that reads the credential from an environment variable gets it
with `env=` (Dockerfile ≥1.10) — scoped to that one `RUN`, never written
to a layer, and no `$(cat /run/secrets/...)` shell plumbing:

```dockerfile
RUN --mount=type=secret,id=gh_token,env=GH_TOKEN \
    gh release download v1.2.3 --repo myorg/tool
```

Add `required=true` to a secret the step can't do without. By default
(`required` "Defaults to `false`") a secret the build wasn't given is
just missing: checked live, an `env=` secret mount built without
`--secret` ran its step with an empty variable and the build exited 0. With `required=true` "the instruction
errors out when the secret is unavailable" (`secret tok: not found`,
rc=1):

```dockerfile
RUN --mount=type=secret,id=gh_token,env=GH_TOKEN,required=true \
    gh release download v1.2.3 --repo myorg/tool
```

A secret file mounts with mode `0400`, uid `0` and gid `0` by default,
so a step after a non-root `USER` can't read it and the tool fails or
runs without the credential. Checked live: under `USER nobody`,
`cat /run/secrets/tok` failed with `Permission denied` (rc=1); the same
mount with `uid=65534` read the value (rc=0). Set `uid=`/`gid=` to the
build user, or `mode=0444`. An `env=` mount is not affected:

```dockerfile
USER 10001
RUN --mount=type=secret,id=npmrc,target=/app/.npmrc,uid=10001 \
    npm ci
```

**Compose.** A top-level `secrets:` entry grants no build access:
"Defining a secret in the top-level `secrets` must not imply granting
any service build access to it." List the secret under the service's
`build.secrets`; the long syntax's `target` is the `id` the Dockerfile
mount uses. Checked live: without the grant the build failed with
`secret tok: not found` (rc=1); with it the build passed. Pair the
grant with `required=true` so a missing grant fails the build instead
of running the step without the credential:

```yaml
services:
  api:
    build:
      context: .
      secrets:
        - npmrc
secrets:
  npmrc:
    file: ./.npmrc
```

Cite: [build secrets](https://docs.docker.com/build/building/secrets/),
[Dockerfile reference — RUN --mount=type=secret](https://docs.docker.com/reference/dockerfile/#run---mounttypesecret),
[build variables — build args in provenance](https://docs.docker.com/build/building/variables/),
[Compose build — secrets](https://docs.docker.com/reference/compose-file/build/#secrets).

For runtime secrets (DB passwords, API keys), use orchestrator-native
secret mechanisms (Kubernetes Secrets, Docker secrets, Vault sidecar) — not
build-time secrets and not env vars baked into the image.

**When NOT to apply.** Genuinely public build inputs (a public package
mirror URL). Default to "this is a secret" unless you're sure it isn't.
