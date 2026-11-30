---
type: Best-Practice Rule
title: Commit `compose.override.yml` as the shared dev overlay
description: Commit `compose.override.yml` as the shared dev overlay; prod uses `-f`, personal tweaks a gitignored `compose.local.yml`.
tags: [configuration, dev-environment]
x-bp-when: compose
---

**What.** `compose.yml` (or `docker-compose.yml`) holds the canonical
config. `compose.override.yml` holds the shared *development* overlay
(build from source, published ports, debug settings) that a bare
`docker compose up` auto-loads on top of it. Commit both. Production and
other deployed environments name their files explicitly with `-f`, which
leaves the override out. Personal, per-developer tweaks go in a
gitignored file (e.g. `compose.local.yml`) passed with an extra `-f`.

**Why.** Without a committed dev overlay, contributors fork the base file
or pile dev settings into it, and those settings then ship to prod.
Gitignoring the override instead makes every contributor's dev stack
drift, and nothing in the repo describes how to run it. Docker's own
merge docs use the override for the dev configuration and deploy prod
with `-f`: "This deploys all three services using the configuration in
`compose.yaml` and `compose.prod.yaml` but not the dev configuration in
`compose.override.yaml`."
([Docker docs — Merge Compose files](https://docs.docker.com/compose/how-tos/multiple-compose-files/merge/))

**How.**

`compose.yml` (committed):

```yaml
services:
  api:
    build: .
    environment:
      LOG_LEVEL: info
```

`compose.override.yml` (committed; dev only):

```yaml
services:
  api:
    environment:
      LOG_LEVEL: debug
    ports:
      - "5678:5678"     # debugger port — dev only
```

```bash
docker compose up   # dev: automatically merges compose.override.yml on top
```

Deployed environments name their files explicitly, so the dev overlay is
never loaded:

```bash
docker compose -f compose.yml -f compose.prod.yml up -d
```

For personal tweaks, add a gitignored file and pass it on top of the
dev pair. Once you pass any `-f`, Compose stops auto-loading the
override, so list it too:

```bash
# .gitignore: compose.local.yml
docker compose -f compose.yml -f compose.override.yml -f compose.local.yml up
```

**When NOT to apply.** When the project has no dev-specific settings,
there is nothing to put in an override; don't create an empty one.
