---
type: Best-Practice Rule
title: Avoid production Dockerfile anti-patterns (`--squash`, debug tools in prod, `pip --upgrade`)
description: "Avoid general production Dockerfile anti-patterns: legacy `--squash`, debug/network utilities (`curl`, `wget`, `vim`, `procps`) in prod stages, and `pip install --upgrade pip` (see NODE-003 / UV-013 for PM-as-PID-1)."
tags: [image-size, least-privilege]
x-bp-when: dockerfile
---

**What.** Reject three recurring general Dockerfile anti-patterns in production
images (see NODE-003 and UV-013 for banning package managers like `npm start`
or `uv run` as production PID 1):
1. **`docker build --squash`** — legacy/deprecated experimental flag; use multi-stage builds (DOCKER-001).
2. **Installing debug/network utilities (`curl`, `wget`, `vim`, `procps`, `net-tools`) in final runtime stages** — use language-native `HEALTHCHECK`s (DOCKER-007) and `docker debug` / ephemeral debug containers instead.
3. **`RUN pip install --upgrade pip` on every build** — pointless network churn, layer bloat, and non-reproducibility.

**Why.** Each anti-pattern inflates CVE count and image size, breaks layer
caching and reproducibility, or hands attackers post-exploitation utilities
inside production containers.

**How.** Flag all three during code review and `best-practices-audit`, and replace
them with multi-stage builds and language-native healthchecks.

**When NOT to apply.** Dedicated interactive `dev` targets (`--target dev`) or
CLI toolbox images where utilities like `curl`/`jq` are the explicit purpose of
the container.
