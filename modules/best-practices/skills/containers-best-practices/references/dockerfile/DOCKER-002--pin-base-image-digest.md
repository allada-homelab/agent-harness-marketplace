---
type: Best-Practice Rule
title: Pin base images by digest
description: Pin base images by digest (`image@sha256:...`), not just tag, and pair every pin with a bot that updates the digest and with scheduled rebuilds.
tags: [pinning, supply-chain, reproducibility]
x-bp-when: dockerfile
---

**What.** Reference base images as `image@sha256:...`, not by tag alone.

**Why.** Tags are mutable. `python:3.12-slim` today is not the same blob as
`python:3.12-slim` next week. That breaks reproducibility, hides supply-chain
swaps, and can silently introduce CVEs (or fix them, which also matters for
auditability). A digest guarantees every build starts from the same base
image. It does not make the build reproducible on its own: package
installs, timestamps and unpinned downloads still vary. For whole-build
reproducibility see DOCKER-030.

**How.**

```dockerfile
FROM python:3.13-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS builder
```

A digest pin is not set-and-forget. The best-practices guide warns that
with a pin "you're opting out of automated security fixes"
([Pin base image versions](https://docs.docker.com/build/building/best-practices/#pin-base-image-versions)):
the base keeps its CVEs until someone changes the digest. So every pin
needs two companions:

- **An update bot that rewrites the digest.** [Renovate](https://docs.renovatebot.com/docker/)
  updates digests and keeps the tag in the `FROM` line for readability.
  With [Dependabot](https://docs.github.com/en/code-security/dependabot)
  (`package-ecosystem: "docker"`), confirm it opens digest PRs for your
  files (see [REPO-002](../../../repo-best-practices/references/hooks-and-bots/REPO-002--dependency-bot-cooldown.md)
  for repo-wide bot and cooldown policy).
- **Scheduled rebuilds.** "Building an image is taking a snapshot of that
  image at that moment"
  ([Rebuild your images often](https://docs.docker.com/build/building/best-practices/#rebuild-your-images-often)),
  so rebuild on a schedule even when the Dockerfile does not change.

**When NOT to apply.** Quick local experiments, ephemeral CI images that
don't need reproducibility, base images you control yourself and tag
immutably. Even then, prefer digests in long-lived files.
