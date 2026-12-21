---
type: Best-Practice Rule
title: Pick named volumes vs bind mounts deliberately
description: "Pick named volumes vs bind mounts deliberately; start relative bind sources with `./`, and use long syntax with `create_host_path: false` when a missing source must be an error rather than a new root-owned directory."
tags: [volumes, filesystem]
x-bp-when: compose
generated: {by: "process:rules-sweep", at: "2026-12-21T14:06:14.605449Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T14:06:14.605449Z", x-bp-against: "docker/docs main@90c1b9e6bb98; uv 0.14.0; Engine 29.9.0; Compose 5.6.0"}
---

**What.** Two distinct mount types:

- **Named volume** — managed by Docker, lives in Docker's storage. `db_data:/var/lib/postgresql/data`.
- **Bind mount** — points at a host path. `./src:/app/src`.

Use named volumes for *Docker-managed state* (databases, package caches),
bind mounts for *developer-edited content* (source code, config files).

**Why.** Bind-mounting a database directory causes file-permission issues
(database UIDs don't match host UIDs), slow I/O on macOS/Windows (the file
sharing layer is slow), and accidental destruction (`rm -rf ./db_data` on
the host wipes the DB). Conversely, putting source code in a named volume
makes it invisible to the host editor.

**How.**

```yaml
services:
  postgres:
    image: postgres:16-alpine
    volumes:
      - db_data:/var/lib/postgresql/data   # named volume — managed state
      - ./db/init:/docker-entrypoint-initdb.d:ro  # bind mount — initialization scripts

  api:
    build: .
    volumes:
      - ./src:/app/src    # bind mount — live source for development
      - api_cache:/app/.cache  # named volume — internal cache

volumes:
  db_data:
  api_cache:
```

Two short-syntax traps for bind mounts (both checked on Compose v5.6.0):

- **Start a relative source with `./` or `../`.** Without it Compose reads
  the source as a named volume: `missing.conf:/etc/app.conf` fails with
  `service "s" refers to undefined volume missing.conf`.
- **A missing source becomes a root-owned directory.** The short syntax
  creates any missing host path as a directory (`drwxr-xr-x root root`),
  so a single-file mount of a file that doesn't exist yet hands the app an
  empty directory instead of an error. For a source that must exist, use
  the long syntax with `create_host_path: false`; a missing source then
  fails with `bind source path does not exist`. For config files,
  `configs:` (COMPOSE-016) is often the better fit.

```yaml
    volumes:
      - type: bind
        source: ./nginx/default.conf
        target: /etc/nginx/conf.d/default.conf
        read_only: true
        bind:
          create_host_path: false   # missing file is an error, not a new directory
```

Cite: [compose reference — volumes](https://docs.docker.com/reference/compose-file/container-spec/#volumes).

**When NOT to apply.** When you genuinely need to inspect database files
from the host (rare and usually a smell — use a DB client instead).
