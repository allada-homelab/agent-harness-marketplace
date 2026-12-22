---
type: Best-Practice Rule
title: Escape literal `$` in compose and env files
description: "Escape literal `$` as `$$` in compose files (container-side vars in command/healthcheck, via explicit `sh -c`); in env files single-quote values with `$` or use `format: raw` — otherwise `ab$cd` arrives as `ab`."
tags: [environment-variables, configuration]
x-bp-when: compose
generated: {by: "process:rules-sweep", at: "2026-12-21T14:06:15.295046Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T14:06:15.295046Z", x-bp-against: "docker/docs main@90c1b9e6bb98; uv 0.14.0; Engine 29.9.0; Compose 5.6.0"}
---

**What.** Write `$$` for a literal dollar sign in a compose file. This
includes variables that the *container* should expand in `command`,
`entrypoint` and `healthcheck`. In `.env` and `env_file` files,
single-quote values that contain `$`, or set `format: raw` on the
`env_file` entry.

**Why.** Compose interpolates `$` everywhere in the compose file, and in
unquoted and double-quoted env-file values. Checked on Compose v5.6.0
with an env file holding `P=ab$cd`, `Q='ab$cd'` and `R="ab$cd"`: Compose
warned `The "cd" variable is not set`, `P` and `R` arrived as `ab`, and
only `Q` stayed `ab$cd`. A password with a `$` in it is silently cut
short. In a healthcheck, `echo $HOME` was filled with the *host's* home
directory at parse time, while `$$HOME` was left for the container's
shell. `command` doesn't run through the image's shell, so
container-side expansion also needs an explicit `sh -c`.

**How.**

```yaml
services:
  db:
    image: postgres:18-alpine
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U $${POSTGRES_USER} -d $${POSTGRES_DB}"]
  worker:
    build: .
    command: ["sh", "-c", "exec worker --queue \"$$QUEUE_NAME\""]
    env_file:
      - path: ./worker.env
        format: raw          # values passed as-is: no interpolation
```

```
# app.env (default format)
SIGNING_SALT='ab$cd'   # single quotes keep the $ literal
```

With `format: raw`, quotes are part of the value too (`Q='ab$cd'`
arrived with its quotes in the same check), so leave raw values
unquoted.

Cite: [compose reference — interpolation](https://docs.docker.com/reference/compose-file/interpolation/),
[variable interpolation — .env syntax](https://docs.docker.com/compose/how-tos/environment-variables/variable-interpolation/),
[compose reference — env_file format](https://docs.docker.com/reference/compose-file/container-spec/#env_file).

**When NOT to apply.** When you *want* a host value substituted at parse
time; that is what `${VAR}` is for (COMPOSE-031).
