---
type: Best-Practice Rule
title: "Use `restart: unless-stopped` for long-lived services"
description: "Use `restart: unless-stopped` for long-lived services; it differs from `always` only in keeping a manually stopped container stopped across a daemon restart."
tags: [configuration, health-checks]
x-bp-when: compose
---

**What.** Set `restart: unless-stopped` (not `always`, not `on-failure`,
not unset) for services that should survive container exits.

**Why.** Restart-policy tradeoffs:

- `no` (default) — container stays exited after a crash. Bad for long-lived dev services.
- `always` — restarts whenever the container exits. A manual stop is honored until the Docker daemon restarts; then the container comes back.
- `on-failure` — restarts only on non-zero exit. Misses cases where the process exits cleanly but shouldn't have.
- `unless-stopped` — identical to `always` except after a manual stop: the container stays stopped even across a daemon restart. Best default for "I want this running, but my `docker compose stop` should stick."

The *only* difference between `always` and `unless-stopped` is that
daemon-restart case — both honor a manual stop while the daemon keeps
running. `always` fits a service that must come back after a host reboot
even if someone stopped it by hand.

Cite: [Start containers automatically](https://docs.docker.com/engine/containers/start-containers-automatically/),
[compose reference — restart](https://docs.docker.com/reference/compose-file/services/#restart).

**How.**

```yaml
services:
  postgres:
    image: postgres:16-alpine
    restart: unless-stopped

  api:
    build: .
    restart: unless-stopped
    depends_on:
      postgres:
        condition: service_healthy
```

**When NOT to apply.** One-shot containers (migrations, seed scripts,
batch jobs) — use `restart: no` and let the orchestrator (or `docker
compose run`) handle them.
