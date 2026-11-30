---
type: Best-Practice Rule
title: Build multi-platform with `buildx` only when needed
description: Build multi-platform with `buildx` only when needed; single-platform is cheaper.
tags: [multi-platform, build-performance]
x-bp-when: dockerfile
---

**What.** `docker buildx build --platform linux/amd64,linux/arm64` produces
images that run on both x86 and ARM. Useful for cross-architecture
deployment, but it doubles build time.

**Why.** Multi-platform is *necessary* when:

- Running on Apple Silicon dev machines + x86 production (or vice versa).
- Targeting Raspberry Pi / ARM cloud (Graviton, Ampere).
- Distributing a public image used across architectures.

It's *not necessary* when:

- All your deployment targets are x86_64.
- You only build for local dev on one architecture.

On a single-node builder, the non-native platform's stages run under
QEMU emulation, which is much slower for CPU-bound steps. Native
multi-arch runners (or one runner per arch, combined with
`docker buildx imagetools create` — `docker manifest` is still an
experimental command) avoid the emulation tax but add CI complexity
(BUILDX-006).

**How.**

```bash
docker buildx create --use --name multi
docker buildx build \
  --platform linux/amd64,linux/arm64 \
  --tag ghcr.io/myorg/myapp:v1 \
  --push \
  .
```

For cheaper builds, use native runners per architecture:

```yaml
# build amd64 on ubuntu-latest, arm64 on ubuntu-24.04-arm or self-hosted
# then `docker buildx imagetools create` to combine into a manifest list
```

**When NOT to apply.** When all targets are one arch. Don't pay the build
cost for portability you don't need.
