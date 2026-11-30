---
type: Best-Practice Rule
title: Don't `COPY` `.env` files into images
description: Never `COPY .env` / `COPY *.env` into images; it picks up `.env` only when `.dockerignore` misses it, and then bakes secrets into a layer permanently.
tags: [secrets]
x-bp-when: dockerfile
---

**What.** Reject any `COPY .env`, `COPY *.env`, `COPY .env.*`, or wildcard
copy whose target resolves to a dotenv file. `.dockerignore` filters
the build context for every `COPY`, named files included — with `.env`
excluded, `COPY .env /app/` fails with `"/.env": not found` and
`COPY .env* /app/` silently copies nothing. The leak happens when `.env`
is *not* ignored: then any of these, or a broad `COPY . .`, bakes it in.

**Why.** `.env` files almost universally contain real secrets:
`DATABASE_URL` with embedded password, `*_API_KEY`, `*_TOKEN`,
`AWS_SECRET_ACCESS_KEY`. Once `COPY .env /app/` runs, the file lives in
that layer **forever** — even if a later `RUN rm /app/.env` deletes it,
the file is recoverable from the prior layer via `docker save` /
`docker history`. Anyone who can `docker pull` the image can extract the
secret.

A Dockerfile line that names `.env` only picks it up while `.env` is
missing from `.dockerignore` (SEC-001) — so the line is a build break,
a dead wildcard, or a live leak, never useful. The fix is to
never reference `.env` from a Dockerfile at all — provide secrets at
runtime via the compose `secrets:` block (SEC-009) or the orchestrator's
secret store.

**How.** What to flag:

```dockerfile
# all of these are problems
COPY .env /app/
COPY .env.production /app/.env
COPY *.env /app/
COPY .env.* /app/
# only a problem if .dockerignore doesn't exclude .env* (see SEC-001, SEC-015)
COPY . .
```

What to do instead — read secrets at runtime, not build time:

```dockerfile
# Dockerfile: no .env reference at all
COPY src/ /app/src/
COPY pyproject.toml uv.lock /app/
# secrets come in via /run/secrets/ at runtime (SEC-009)
```

```yaml
# compose.yml: supply the values at runtime via secrets: block
services:
  api:
    build: .
    secrets:
      - database_url
secrets:
  database_url:
    file: ./.env.database_url   # gitignored, never copied into image
```

If a build-time credential is genuinely required (private package
registry token), use a BuildKit secret mount (SEC-006), not `COPY`.

**When NOT to apply.** Copying a `.env.example` *template* that contains
only placeholder values (`DATABASE_URL=postgres://user:pass@host/db`) is
fine — but rename it to make the intent obvious (`env.example`,
`.env.template`) and double-check it contains no real values before
allowing the copy.
