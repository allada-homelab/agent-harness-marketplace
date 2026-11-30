---
type: Best-Practice Rule
title: Use `post_start` / `pre_stop` lifecycle hooks for privileged setup/teardown
description: "Use `post_start` / `pre_stop` lifecycle hooks (Compose ≥2.30) for privileged (`user: root` / `privileged`) setup/teardown without weakening the service; `post_start` has no ordering guarantee vs the entrypoint, so pre-start work belongs in `pre_start` (COMPOSE-012)."
tags: [hooks, least-privilege]
x-bp-when: compose
---

**What.** Compose ≥2.30 supports per-service `post_start` and `pre_stop`
lifecycle hooks — commands that run after the container starts and before
it's stopped, each able to run as `user: root` or with `privileged: true`
independently of the service's own privilege level.

**Why.** The usual ways to do post-boot registration (announce to a
service registry, warm a cache) or pre-stop work (flush a buffer, take a
backup) are to bake them into the entrypoint — coupling unrelated
concerns — or to grant the whole service elevated privileges it doesn't
otherwise need. Hooks keep the service's runtime posture minimal
(COMPOSE-023) while letting a *specific* setup step run privileged.

**How.**

```yaml
services:
  app:
    image: myapp:1.2.3
    post_start:
      - command: /usr/local/bin/register-with-mesh.sh
    pre_stop:
      - command: /usr/local/bin/drain-and-flush.sh
        user: root          # the hook runs as root; the service does not
```

Cite: [Use lifecycle hooks](https://docs.docker.com/compose/how-tos/lifecycle/),
[compose reference — post_start](https://docs.docker.com/reference/compose-file/services/#post_start).

**When NOT to apply.** `post_start` has no ordering guarantee relative
to the container's entrypoint, so use it only for work the app does not
wait on, such as registering with an external system. Setup the app
needs before it starts belongs in `pre_start` (COMPOSE-012).
`pre_stop` does **not** run on a crash or `kill`
(only on graceful stop), so don't rely on it for correctness-critical
teardown — that belongs in a supervisor or an idempotent external job.
On Compose older than 2.30 the keys are ignored; gate on the version.
