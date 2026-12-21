---
type: Best-Practice Rule
title: Run init work as `pre_start` steps or a `service_completed_successfully` one-shot
description: "Run per-service setup (migrations, volume chown) as `pre_start` steps (Compose ≥5.3.0; skipped after success, rerun on definition change, failure or recreate); keep a `restart: \"no\"` one-shot gated by `service_completed_successfully` for setup several services share — it reruns on every `up`. Make both idempotent."
tags: [migrations, configuration]
x-bp-when: compose
generated: {by: "process:rules-sweep", at: "2026-12-21T14:08:31.724651Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T14:08:31.724651Z", x-bp-against: "docker/docs main@90c1b9e6bb98; uv 0.14.0; Docker Engine 29.9.0, Compose v5.6.0, buildx v0.38.0"}
---

**What.** Setup that must finish before a service starts (migrations,
schema setup, data seeding, volume ownership) has two forms:

- **One service needs it:** declare it as `pre_start` steps on that
  service (Compose ≥5.3.0). Docker's docs call this form "preferable"
  for per-service setup.
- **Several services need it, or it must be addressable on its own:** a
  one-shot service with `restart: "no"`, and downstream services gated
  with `condition: service_completed_successfully`.

**Why.** Init containers don't fit the healthcheck model — they don't
have a "healthy" steady state, they just need to *finish*.
`service_completed_successfully` blocks dependent services until the init
container exits 0. Real failure mode without this pattern: the API
service starts before migrations have run, fails on a missing column,
restarts, fails again, eventually succeeds when the *separate* migration
job happens to finish — masking real ordering bugs.

**How.**

```yaml
services:
  postgres:
    image: postgres:16-alpine
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -h 127.0.0.1 -U postgres -d postgres"]
      interval: 5s
      retries: 10

  migrate:
    build: .
    restart: "no"                                # one-shot — don't restart
    command: ["alembic", "upgrade", "head"]
    depends_on:
      postgres:
        condition: service_healthy

  api:
    build: .
    depends_on:
      postgres:
        condition: service_healthy
      migrate:
        condition: service_completed_successfully   # waits for migrate to exit 0
```

**The init container re-runs on every `up` — make it idempotent.**
Compose only *recreates* a container when its config changed,
`--force-recreate` was passed, or it was removed — but a plain
`docker compose up` still *starts* an existing `Exited (0)` one-shot
container again, so the migration or seed script executes on every run
(observed with Compose v5.5.1: two consecutive no-op `up -d` runs logged
the one-shot command twice). `restart: "no"` only stops the daemon from
restarting it after it exits; it does not stop `up` from starting it.
The operation must therefore be idempotent: `alembic upgrade head`
is; a seed script must use upserts or check for existing rows.

**`pre_start` for per-service setup.** Each step runs in its own
ephemeral container (the service's image unless `image:` is set),
after the service's `depends_on` conditions are met and before the
service container starts. A non-zero exit stops the service and its
dependents from starting. A step is a full container spec and inherits
every attribute it doesn't declare from the service, including image,
user, environment, volumes, networks, `cap_drop` and `read_only`.
Re-declared attributes merge like override files (mappings merge, scalars
replace, sequences append; `!override` and `!reset` are available). A step
that must write where the service mounts read-only re-declares that mount
read-write on the step; don't loosen the service's own mount.

Source: https://github.com/docker/docs/blob/90c1b9e6bb9884162748baaccceb78117404dc0e/content/reference/compose-file/services.md

> The step inherits every attribute it doesn't declare from the service.

Observed on Compose v5.6.0: `config` showed a step inheriting `cap_drop:
[ALL]`, `read_only`, the default network and the service image; its
`user: root` replaced the service user; its `data:/data` mount merged
without `read_only` while the service's own mount stayed read-only.

```yaml
services:
  api:
    build: .
    user: "1000:1000"
    depends_on:
      postgres:
        condition: service_healthy
    volumes:
      - uploads:/data
    pre_start:
      - command: ["alembic", "upgrade", "head"]
      - image: busybox:1.37
        user: root                           # the service itself stays non-root
        command: ["chown", "-R", "1000:1000", "/data"]

volumes:
  uploads:
```

Rerun behavior differs from the one-shot service. A step that succeeded
is skipped on later `up` runs and when the container restarts under its
`restart` policy. It runs again when its definition changes, when the
last run failed, or when the service is recreated. Checked on Compose
v5.6.0 with a step that appends a line to a volume: one line after the
first `up -d`, still one after a second `up -d` and a `restart`, two
after `up -d --force-recreate`. So steps must still be idempotent.

Limits: a step runs once for the whole service before any replica starts
(`per_replica: false`, the default). On a scaled service it can't reach
per-instance mounts (`tmpfs`, anonymous volumes), so data it shares with
the service belongs in a named volume or bind mount. The reference
documents `per_replica: true`, but Compose rejects it at `up`
(v5.6.0: `pre_start[0]: per_replica is not yet supported; remove
per_replica or set it to false`), as the init-containers how-to says;
don't use it.

Source: https://github.com/docker/docs/blob/90c1b9e6bb9884162748baaccceb78117404dc0e/content/manuals/compose/how-tos/init-containers.md

> Per-replica execution (`per_replica: true`) is not yet supported.

On v5.6.0
its output appeared in neither the `up -d` output nor
`docker compose logs`, so have a step print failures to somewhere you
can read, or test it with a foreground `up`.

Cite: [compose reference — depends_on](https://docs.docker.com/reference/compose-file/workload-spec/#depends_on),
[compose up](https://docs.docker.com/reference/cli/docker/compose/up/),
[Init containers](https://docs.docker.com/compose/how-tos/init-containers/),
[compose reference — pre_start](https://docs.docker.com/reference/compose-file/services/#pre_start),
[Compose v5.3.0 release](https://github.com/docker/compose/releases/tag/v5.3.0).

**When NOT to apply.** On Compose older than 5.3.0, `pre_start` is not
available; use the one-shot service. Services that *do* run long enough to have a
meaningful healthy state — use `service_healthy` (COMPOSE-001) for those.
Truly background sidecars use `service_started`.
