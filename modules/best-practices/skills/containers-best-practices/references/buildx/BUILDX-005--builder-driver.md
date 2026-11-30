---
type: Best-Practice Rule
title: Pick the right builder driver
description: The default `docker` driver exports caches and builds multi-platform images only with the containerd image store, and never exports tarballs. Switch to `docker-container` (or `kubernetes`) for full BuildKit features. `setup-buildx-action` does this for you in CI.
tags: [caching, multi-platform]
x-bp-when: ci-build
---

**What.** Buildx supports five drivers. The choice determines what
features are available:

| Driver | Default? | Multi-arch | Full cache export | Notes |
|---|---|---|---|---|
| `docker` | Yes | Only with the containerd image store | With the containerd image store (`inline`/`local`/`registry`/`gha`) | Uses BuildKit baked into the Docker daemon. Simplest; least flexible. Auto-loads images. |
| `docker-container` | No | ✅ | ✅ | Spawns a BuildKit container. The "normal upgrade" — full feature set. |
| `cloud` | No | ✅ | ✅ | Connects to a managed builder in Docker Build Cloud. A `--tag`ged single-platform build auto-loads; otherwise the result stays in the cloud cache unless you set an output. |
| `kubernetes` | No | ✅ | ✅ | Spawns BuildKit pods in a K8s cluster. For build farms / large orgs. |
| `remote` | No | ✅ | ✅ | Connects to a pre-managed BuildKit daemon you run elsewhere. |

**Why.** On a daemon with the classic image store, the default `docker`
driver hits walls fast:

- `docker buildx build --platform linux/amd64,linux/arm64 --push .` → fails ("docker exporter does not currently support exporting manifest lists").
- `--cache-to type=registry,...` → fails: the `docker` driver exports caches only with the containerd image store.
- `--output type=oci` / tarball output → not supported by the `docker` driver on any image store.

The containerd image store (default on Docker Engine 29+ and Docker
Desktop) removes the first two; every one works on `docker-container`.

**How.** Create and use a `docker-container` builder:

```bash
# Create — runs once per machine
docker buildx create --name container --driver docker-container --use

# Optional: bootstrap immediately so first build doesn't pay the cost
docker buildx inspect --bootstrap

# Now multi-arch + full cache backends work
docker buildx build --platform linux/amd64,linux/arm64 --push -t myimage .
```

In CI, the `docker/setup-buildx-action` (GitHub Actions) creates a
`docker-container` builder by default — no extra setup needed.

For per-architecture native builders (avoid QEMU emulation cost):

```bash
# Append a remote arm64 native node to a builder
docker buildx create --name multi --driver docker-container --node node-amd64
docker buildx create --append --name multi --node node-arm64 ssh://user@arm-host
docker buildx use multi
```

Cite: [Buildx drivers](https://docs.docker.com/build/builders/drivers/),
[Cache storage backends](https://docs.docker.com/build/cache/backends/).

**When NOT to apply.** Local single-arch dev where `--load` and "just
works" matter more than feature completeness — the default `docker`
driver is fine there.
