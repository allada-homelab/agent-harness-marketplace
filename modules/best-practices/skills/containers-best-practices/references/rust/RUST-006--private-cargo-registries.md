---
type: Best-Practice Rule
title: Authenticate private Cargo registries and git crates via BuildKit secret or SSH mounts
description: Authenticate private Cargo registries and git crates via `--mount=type=secret` or `--mount=type=ssh`, never `ARG` or copied `.cargo/credentials.toml`.
tags: [secrets, auth, dependencies]
x-bp-when: rust
---

**What.** Supply private registry tokens via
`RUN --mount=type=secret,id=cargo_token,env=CARGO_REGISTRIES_<NAME>_TOKEN,required=true`
and private git dependencies via `--mount=type=ssh` (with
`CARGO_NET_GIT_FETCH_WITH_CLI=true`), never via `ARG` or baked
`.cargo/credentials.toml` (SEC-006, SEC-020).

**Why.** `ARG` tokens persist in image history and provenance (SEC-006,
SEC-014, BUILDX-008); copied `.cargo/credentials.toml` files remain recoverable from
prior layers even if deleted in a later `RUN`.

**How.**

```dockerfile
# Pin SSH host keys when using --mount=type=ssh (SEC-020)
COPY --chmod=0644 known_hosts /root/.ssh/known_hosts
RUN --mount=type=cache,id=cargo-reg-${TARGETARCH:-amd64},target=/usr/local/cargo/registry,sharing=locked \
    --mount=type=cache,id=cargo-git-${TARGETARCH:-amd64},target=/usr/local/cargo/git,sharing=locked \
    --mount=type=secret,id=cargo_token,env=CARGO_REGISTRIES_PRIVATE_TOKEN,required=true \
    --mount=type=ssh \
    CARGO_NET_GIT_FETCH_WITH_CLI=true cargo chef cook --release --recipe-path recipe.json
```

**When NOT to apply.** Projects depending solely on public crates from
`crates.io`.
