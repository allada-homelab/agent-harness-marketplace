---
type: Best-Practice Rule
title: Shield the image's `.venv` with an anonymous volume when bind-mounting a uv project
description: "When bind-mounting a uv project for development (`-v .:/app`, compose `- .:/app`), add an anonymous volume `/app/.venv` after it so the image-built venv isn't hidden by the host's; after a rebuild run `docker compose up -V`. Prefer `develop.watch` with `ignore: .venv/` (COMPOSE-015); dev containers use DEVC-014."
tags: [volumes, dev-environment]
x-bp-when: uv
---

**What.** When you bind-mount the project into a container for
development (`docker run -v .:/app`, or compose `volumes: - .:/app`),
add an anonymous volume at `/app/.venv` after the bind mount, so the
image-built virtual environment stays visible instead of the host's.

**Why.** The bind mount covers everything under `/app`, including the
`.venv` that `uv sync` built in the image. The container then sees the
host's `.venv`, which is platform specific (host interpreter paths,
host-OS wheels), or no `.venv` at all, and imports and entry points
break. The uv guide: "it is important _not_ to include the project
virtual environment (`.venv`) in the mount, because the virtual
environment is platform specific and the one built for the image should
be kept." Checked live on uv 0.13.7: with only `-v "$PWD":/app`,
`test -d /app/.venv` failed and `/app/.venv/bin/python` was "not found";
with `-v /app/.venv` added, the image's venv was there and `import six`
worked.

**How.** `docker run`:

```console
$ docker run --rm --volume .:/app --volume /app/.venv myimage
```

Compose:

```yaml
services:
  app:
    build: .
    volumes:
      - .:/app
      - /app/.venv   # anonymous volume, filled from the image's /app/.venv
```

Docker fills a new anonymous volume from the image's directory at that
path. Compose keeps the old anonymous volume when it recreates a
container, so after a rebuild that changes dependencies run
`docker compose up -V` (`--renew-anon-volumes`). Checked live on
Compose v5.6.0: a file added to `/app/.venv` by the rebuilt image was
missing after `up --build` and present after `up -V`. With `docker run`,
`--rm` removes the anonymous volume with the container. Docker also
creates an empty, root-owned `.venv` directory on the host as the mount
point.

Better for hot reload: compose `develop.watch` with `ignore: - .venv/`
on the `sync` action, and a `rebuild` action on `pyproject.toml`
(COMPOSE-015). For dev containers, mount `.venv` as a named volume
(DEVC-014).

Cite: [uv Docker guide — developing in a container](https://docs.astral.sh/uv/guides/integration/docker/#developing-in-a-container),
[Docker storage — volumes](https://docs.docker.com/engine/storage/#volumes).

**When NOT to apply.** Images that keep the venv outside the mounted
directory (`UV_PROJECT_ENVIRONMENT=/usr/local` or another path, UV-007),
or no bind mount at all (production images, compose `develop.watch`
with `.venv/` ignored).
