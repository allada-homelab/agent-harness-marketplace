---
type: Best-Practice Rule
title: Fetch private Go modules via `GOPRIVATE` + BuildKit secret or SSH mounts
description: Fetch private Go modules via `GOPRIVATE` + BuildKit secret or `--mount=type=ssh` (with pinned `known_hosts`), never `ARG` tokens or copied `.netrc`.
tags: [secrets, dependencies, auth]
x-bp-when: go
---

**What.** Set `GOPRIVATE` for private module paths and authenticate `go mod download`
with BuildKit's host-scoped secret (`GIT_AUTH_TOKEN.<host>`) or
`--mount=type=ssh` (SEC-006, SEC-020). Never pass git tokens in `ARG` or copy
`~/.netrc` into a layer.

**Why.** `ARG GITHUB_TOKEN` persists in `docker history` and BuildKit provenance
attestations (SEC-006, SEC-014, BUILDX-008), and `COPY .netrc` bakes credentials into
the image layer permanently.

**How.**

```dockerfile
ENV GOPRIVATE=github.com/myorg/*

RUN --mount=type=cache,id=gomod,target=/go/pkg/mod,sharing=locked \
    --mount=type=bind,source=go.mod,target=go.mod \
    --mount=type=bind,source=go.sum,target=go.sum \
    --mount=type=secret,id=gh_token,env=GH_TOKEN,required=true \
    git config --global url."https://x-access-token:${GH_TOKEN}@github.com/".insteadOf "https://github.com/" \
 && go mod download \
 && git config --global --unset-all url."https://x-access-token:${GH_TOKEN}@github.com/".insteadOf
```

Or with SSH agent forwarding (`docker buildx build --ssh default .`, with pinned `known_hosts` per SEC-020):

```dockerfile
ENV GOPRIVATE=github.com/myorg/*
COPY --chmod=0644 known_hosts /root/.ssh/known_hosts
RUN --mount=type=cache,id=gomod,target=/go/pkg/mod,sharing=locked \
    --mount=type=bind,source=go.mod,target=go.mod \
    --mount=type=bind,source=go.sum,target=go.sum \
    --mount=type=ssh \
    git config --global url."git@github.com:".insteadOf "https://github.com/" \
 && go mod download
```

**When NOT to apply.** Repositories whose dependencies are all public on
`proxy.golang.org`.
