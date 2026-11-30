---
type: Best-Practice Rule
title: Validate the merged model in CI with `docker compose config --quiet`
description: Gate CI on `docker compose config --quiet` over the deploy's exact `-f` files and env — catches schema typos, undefined services and unset `${VAR:?}`, not bad values or host state.
tags: [ci, linting]
x-bp-when: compose
---

**What.** Run `docker compose config --quiet` in CI, with the same `-f`
files, profiles and env the deploy uses, before any `up`/`deploy` step.

**Why.** `config` "merges the Compose files set by `-f` flags, resolves
variables in the Compose file, and expands short-notation into the
canonical format"; `-q` / `--quiet` means "Only validate the configuration,
don't print anything". It exits non-zero on the errors that otherwise
surface at deploy time — checked live on Compose v5.6.0, each rc=1:

- a misspelled key: `services.web.prots false schema`
- a dangling reference: `service "web" depends on undefined service "db"`
- a required variable left unset: `required variable TAG is missing a value`

**How.**

```bash
# same files + env as the deploy; non-zero exit fails the job
docker compose -f compose.yaml -f compose.prod.yaml --env-file .env.ci config --quiet
```

Cite: [docker compose config](https://docs.docker.com/reference/cli/docker/compose/config/).

**When NOT to apply.** Don't read a pass as "the config is correct".
It validates schema shape and references, not values the engine reads
later: `restart: sometimes` passed with rc=0 in the same test. It also
can't see host state (ports in use, missing bind-mount sources, images
that don't exist). Keep a smoke `up` for those.
