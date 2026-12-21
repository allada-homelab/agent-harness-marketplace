---
type: Best-Practice Rule
title: Treat Compose `jobs:` as an experimental opt-in
description: "Use scheduled `jobs:` (experimental; Compose ≥5.8.0, Engine ≥29.10.0, jobs extension on) only for work with its own lifecycle; set `timezone`, keep `depends_on` services running, redeploy with `down` then `up`, deploy with `--remove-orphans`, and verify successful runs elsewhere."
tags: [configuration, compatibility]
x-bp-when: compose
x-bp-requires: "compose>=5.8.0 (preview: jobs), docker-engine>=29.10.0 (preview: org.mobyproject.jobs.v0)"
generated: {by: "process:rules-sweep", at: "2026-12-21T14:08:31.724651Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T14:08:31.724651Z", x-bp-against: "docker/docs main@90c1b9e6bb98; uv 0.14.0; Docker Engine 29.9.0, Compose v5.6.0, buildx v0.38.0"}
---

**What.** A top-level `jobs:` element declares one-shot work that Docker
Engine runs on demand or on a cron schedule. It is experimental: the
syntax and behavior may change between releases. Use it only for work
with its own lifecycle, such as scheduled backups or periodic
maintenance, and only on hosts where you can turn on the Engine's jobs
extension. Work that a service waits for stays in `pre_start` or a
one-shot service (COMPOSE-012), because `depends_on` accepts only
services.

Source: https://github.com/docker/docs/blob/90c1b9e6bb9884162748baaccceb78117404dc0e/content/manuals/compose/how-tos/jobs.md

> Jobs are experimental. The Compose file syntax and the behavior of jobs
> might change between releases.

**Why.** Several failure modes are silent:

1. **UTC.** Without `timezone`, the cron expression is evaluated in UTC,
   so a "03:00" backup runs at another local hour.
2. **`depends_on` is not started.** Engine doesn't start or wait for the
   services in `depends_on` when it fires a scheduled job; they must
   already be running.
3. **`concurrency` defaults to `forbid`.** A fire is skipped while the
   previous run is still going. Use `queue` when runs must not be dropped.
   (`missed_fires` already defaults to `one`; don't set it to restate that.)
4. **A registered job is immutable.** Editing its definition or image makes
   `up` fail with `job ... has changed`, and `compose run` keeps running the
   old definition. Redeploy with `down` then `up`.
5. **Deleting a job from the file doesn't unregister it.** It keeps firing
   until `up --remove-orphans`. `down --remove-orphans` also removes the
   containers of failed runs.
6. **Successful runs leave no container.** Only failed runs are kept
   (`ps -a`, `logs`), so a successful job such as a backup must leave
   output you can verify elsewhere.

Source: https://github.com/docker/docs/blob/90c1b9e6bb9884162748baaccceb78117404dc0e/content/manuals/compose/how-tos/jobs.md

> Docker Engine doesn't start or wait for the services in `depends_on` when it
> fires a scheduled job, so make sure those services are running.

Source: https://github.com/docker/docs/blob/90c1b9e6bb9884162748baaccceb78117404dc0e/content/manuals/compose/how-tos/jobs.md

> If you remove a scheduled job from the Compose file, Docker Engine keeps the
> registered job and it keeps firing.

Source: https://github.com/docker/docs/blob/90c1b9e6bb9884162748baaccceb78117404dc0e/content/manuals/compose/how-tos/jobs.md

> A successful run of a scheduled job leaves no container.

Source: https://github.com/docker/docs/blob/90c1b9e6bb9884162748baaccceb78117404dc0e/content/reference/compose-file/jobs.md

> `timezone` is the IANA time zone name that Docker Engine uses to evaluate
> `cron`, for example `Europe/Paris`. When it's not set, Docker Engine uses UTC.

Source: https://github.com/docker/docs/blob/90c1b9e6bb9884162748baaccceb78117404dc0e/content/reference/compose-file/jobs.md

> `forbid` skips the new run. This is the default.

**How.** Turn the extension on in `daemon.json` and restart the daemon
(Compose ≥5.8.0, Engine ≥29.10.0):

Source: https://github.com/docker/docs/blob/90c1b9e6bb9884162748baaccceb78117404dc0e/content/manuals/compose/how-tos/jobs.md

> Docker Compose 5.8.0 or later

```json
{ "extensions": { "enable": ["org.mobyproject.jobs.v0"] } }
```

Then declare the job with an explicit timezone, and deploy with orphan removal:

```yaml
services:
  db:
    image: postgres:16-alpine

jobs:
  backup:
    image: postgres:16-alpine
    command: ["pg_dump", "-h", "db", "-f", "/backups/db.sql"]
    depends_on: [db]                  # must already be running when it fires
    volumes: ["./backups:/backups"]
    triggers:
      schedule:
        - cron: "0 3 * * *"
          timezone: Europe/Paris      # otherwise UTC
          concurrency: queue          # default forbid skips an overlapping fire
```

```bash
docker compose up -d --remove-orphans   # also unregisters jobs deleted from the file
```

Observed on Docker Engine 29.9.0 / Compose v5.6.0 (below the floor): `config`
accepted a `jobs:` element with `triggers.schedule`, and `up -d` failed
with `scheduled jobs are not supported in this version: backup`. Items 1–6
above rest on the documentation; they were not run live.

**When NOT to apply.** Compose older than 5.8.0, or hosts where you can't
enable the Engine extension: use host cron or a one-shot service. Work a
service must wait for belongs in `pre_start` or a one-shot (COMPOSE-012).
Processes that run until stopped are services.
