---
type: Best-Practice Rule
title: "Postgres: mount the data volume at the path for your major version"
description: "Postgres: mount the data volume at `/var/lib/postgresql/data` for ≤17 and at `/var/lib/postgresql` for 18+ (version-qualified `PGDATA`); the wrong level silently writes to an anonymous volume."
tags: [volumes, sql, compatibility]
x-bp-when: compose
---

**What.** The official `postgres` image changed its data layout in 18:

- **Postgres ≤17** — `PGDATA` is `/var/lib/postgresql/data` and the image
  declares `VOLUME /var/lib/postgresql/data`. Mount the volume **there**,
  not at `/var/lib/postgresql`.
- **Postgres 18+** — `PGDATA` is version-qualified
  (`/var/lib/postgresql/18/docker`) and the `VOLUME` moved to
  `/var/lib/postgresql`. Mount the volume at `/var/lib/postgresql`.

**Why.** Mounting at the wrong level loses data silently. On ≤17, a
volume at `/var/lib/postgresql` leaves the image's `VOLUME` path
unmounted, so the runtime creates an *anonymous* volume there, the data
is written to it, and it is not reused when the container is re-created —
the image docs: mounts at the parent path "WILL NOT PERSIST database data
when the container is re-created." On 18+, a volume at the old
`/var/lib/postgresql/data` path misses the new `PGDATA` the same way. The
18+ layout also keeps one major version per subdirectory, so `pg_upgrade
--link` works across majors on the same volume.

**How.** Postgres ≤17:

```yaml
services:
  postgres:
    image: postgres:16-alpine
    environment:
      POSTGRES_PASSWORD_FILE: /run/secrets/postgres_password
    volumes:
      - app-db-data:/var/lib/postgresql/data       # ≤17: the image's VOLUME path
    secrets:
      - postgres_password
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -h 127.0.0.1 -U postgres -d postgres"]
      interval: 5s
      retries: 10

volumes:
  app-db-data:

secrets:
  postgres_password:
    environment: POSTGRES_PASSWORD
```

Postgres 18+:

```yaml
postgres:
  image: postgres:18-alpine
  # PGDATA defaults to /var/lib/postgresql/18/docker — no override needed
  volumes:
    - app-db-data:/var/lib/postgresql       # mount one level above the version dir
```

A `PGDATA` *subdirectory* of the mount (e.g. `.../data/pgdata`) is only
needed when the mount point itself is unusable as a data directory — a
filesystem root containing `lost+found`, or a host path whose ownership
the `postgres` user can't take — because `initdb` refuses a non-empty or
foreign-owned directory. A fresh named volume needs no subdirectory.

Upgrading 17 → 18 on an existing volume is a data migration, not a tag
bump: move the files into the `<major>/docker` layout (or `pg_upgrade`)
first, as the image docs describe.

Cite: [postgres image docs — PGDATA](https://github.com/docker-library/docs/blob/master/postgres/content.md#pgdata).

**When NOT to apply.** Other databases — MySQL, MariaDB, MongoDB have
their own `VOLUME` paths; check the image's docs for the equivalent.
