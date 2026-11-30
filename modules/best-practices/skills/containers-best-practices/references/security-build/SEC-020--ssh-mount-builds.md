---
type: Best-Practice Rule
title: Use `--mount=type=ssh` for SSH-agent forwarding during builds
description: Use `RUN --mount=type=ssh` (or `ADD git@...`) + `docker buildx build --ssh default` for SSH-authenticated git/dep access during builds, or a host-scoped `GIT_AUTH_TOKEN.<host>` secret for HTTPS (`GIT_AUTH_HEADER.<host>` for hosts that don't take `x-access-token` Basic auth); never `COPY id_rsa` or `ARG SSH_PRIVATE_KEY`.
tags: [secrets, auth]
x-bp-when: build-secrets
---

**What.** When a build needs to clone a private git repository or
otherwise present an SSH identity (typical for vendored private deps),
use BuildKit's SSH-agent forwarding mount — `RUN --mount=type=ssh` —
combined with `docker buildx build --ssh default` at the CLI. The
build connects to the host's `ssh-agent` through a forwarded socket;
no key material ever touches the build context, a layer, or the
resulting image.

```dockerfile
# syntax=docker/dockerfile:1
RUN --mount=type=ssh \
    --mount=type=cache,target=/root/.cache/go-build \
    git clone git@github.com:myorg/private-dep.git /src/private-dep
```

```bash
ssh-add ~/.ssh/id_ed25519
docker buildx build --ssh default -t myimage .
```

**Why.** This rule promotes a paragraph buried in SEC-006 to first-class
status because the failure modes around SSH-in-builds are uniquely
dangerous and uniquely common:

1. **`COPY id_rsa` antipattern.** The naive "I'll copy my SSH key into the build context" approach bakes the key into a layer forever. `RUN rm` in a later layer doesn't help (layers are immutable; `docker save` recovers the file). The key is now exfiltratable by anyone with pull access — and SSH keys are usually long-lived and broadly authorized, so the blast radius is huge.

2. **`ARG SSH_PRIVATE_KEY`.** Same outcome, different path: `ARG` and `ENV` values are visible in `docker history` and `docker inspect`. Even if the value is immediately consumed, it's etched into image metadata.

3. **`.ssh` bind mount in dev containers leaking into builds.** Teams sometimes bind-mount `~/.ssh` into a dev container (DEVC-006 warns against this), then run `docker build` *inside* that dev container — the key is now in two places it shouldn't be.

`--mount=type=ssh` solves all three. The mount appears at
`/run/buildkit/ssh_agent.0` (the default; configurable via `target=`)
*only inside the specific `RUN` step* that requests it, and it's a
forwarded socket — not the key itself. The key never leaves the host
agent. The build step uses it transparently because `SSH_AUTH_SOCK`
is set to the mount path.

Cite: [Dockerfile reference — RUN --mount=type=ssh](https://docs.docker.com/reference/dockerfile/#run---mounttypessh),
[buildx --ssh](https://docs.docker.com/reference/cli/docker/buildx/build/#ssh).

**How.** The canonical pattern:

```dockerfile
# syntax=docker/dockerfile:1
FROM golang:1.26-trixie AS builder
WORKDIR /src

# Pin known_hosts rather than running unverified `ssh-keyscan` (which is TOFU/MITM-prone; see DEVC-019).
# Publish GitHub's documented host keys in a committed `known_hosts` file and set mode during COPY (DOCKER-040):
COPY --chmod=0644 known_hosts /root/.ssh/known_hosts

RUN --mount=type=ssh \
    --mount=type=cache,target=/go/pkg/mod \
    git clone git@github.com:myorg/private-lib.git /src/private-lib && \
    cd /src/private-lib && go build ./...
```

```bash
# Make sure ssh-agent has the key
eval "$(ssh-agent -s)"
ssh-add ~/.ssh/id_ed25519

# Build with default forwarding (uses $SSH_AUTH_SOCK)
docker buildx build --ssh default -t myimage .
```

For Go modules that depend on private repos:

```dockerfile
# syntax=docker/dockerfile:1
ENV GOPRIVATE=github.com/myorg

# Rewrite https URLs to ssh so go-get uses the forwarded agent
RUN git config --global url."git@github.com:".insteadOf "https://github.com/"

RUN --mount=type=ssh \
    --mount=type=cache,target=/go/pkg/mod \
    go mod download
```

For npm private registries that need an SSH key (rare; tokens via
`--mount=type=secret` are more common — SEC-006):

```bash
docker buildx build \
  --ssh github=$HOME/.ssh/id_ed25519 \    # named identity instead of default
  -t myimage .
```

```dockerfile
RUN --mount=type=ssh,id=github \
    git clone git@github.com:myorg/private-npm-pkg.git
```

**Remote Git sources without a `RUN`.** `ADD` fetches a private repo over
SSH directly, using the same forwarded agent:

```dockerfile
# syntax=docker/dockerfile:1
ADD git@github.com:myorg/private-lib.git#v1.4.0 /src/private-lib
```

```bash
docker buildx build --ssh default .
```

For HTTPS Git sources, pass a token as the `GIT_AUTH_TOKEN` build secret,
scoped to one host with the `.<host>` suffix so it is never sent anywhere
else:

```bash
docker buildx build --secret id=GIT_AUTH_TOKEN.github.com,env=GITHUB_TOKEN .
```

`GIT_AUTH_TOKEN` sends Basic auth with the fixed username
`x-access-token`, which is what GitHub accepts. For a host that needs
another scheme, pass the full header value as a
`GIT_AUTH_HEADER.<host>` secret; BuildKit sends it unchanged. Checked
live against a local server: `GIT_AUTH_TOKEN` arrived as `basic` plus
base64 of `x-access-token:<token>`, and `GIT_AUTH_HEADER` arrived
exactly as given. For GitLab, use a personal or project access token.
The docs disagree on GitLab's `CI_JOB_TOKEN` (one note says it works
with neither secret, the next example builds a `GIT_AUTH_HEADER` from
it), and it has not been checked against GitLab, so don't rely on it.

Cite: [Dockerfile reference — ADD](https://docs.docker.com/reference/dockerfile/#add),
[build secrets — Git authentication](https://docs.docker.com/build/building/secrets/#git-authentication-for-remote-contexts),
[build secrets — HTTP authentication scheme](https://docs.docker.com/build/building/secrets/#http-authentication-scheme).

**GitHub Actions caveat.** GHA has its own SSH-agent action
([webfactory/ssh-agent](https://github.com/webfactory/ssh-agent)) that
loads a deploy key into the runner's agent, after which `--ssh default`
works as on a developer laptop. Don't try to put the key in a GitHub
secret and `COPY` it into the build — that's the antipattern this rule
addresses.

**When NOT to apply.**

- The build doesn't need any private SSH-authenticated access. Public dependencies → no SSH mount needed.
- Build-time **token** auth (private package registry, deploy token) — use `--mount=type=secret` (SEC-006) instead. Tokens aren't SSH identities.
- Air-gapped / offline builds where no agent forwarding is possible. Vendor the private dependency into the build context instead, accepting the maintenance cost.
