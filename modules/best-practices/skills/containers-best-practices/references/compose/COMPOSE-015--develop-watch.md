---
type: Best-Practice Rule
title: Use `develop.watch` for hot-reload, not bare bind mounts
description: Use `develop.watch` (Compose ≥ 2.22) for hot-reload — `sync` / `rebuild` / `restart` / `sync+restart` / `sync+exec` per path, plus `initial_sync`; the image needs `stat`/`mkdir`/`rmdir` and a writable target (`COPY --chown`), `ignore` is relative to the rule's `path`, and `.venv/`/`node_modules/` stay unsynced.
tags: [dev-environment]
x-bp-when: compose
---

**What.** Compose ≥ 2.22 ships a [`develop.watch`](https://docs.docker.com/compose/how-tos/file-watch/)
mechanism that watches host files and, on change, performs an action
(`sync`, `rebuild`, `restart`, `sync+restart`, or `sync+exec`) inside the container. Use it for
hot-reload during `docker compose watch` instead of bind-mounting the
entire workspace.

**Why.** Bare bind mounts work but have three problems for dev:

1. **Performance** — every host file event triggers an inotify event inside the container, which most tools handle inefficiently when the workspace contains build artifacts (`.venv/`, `node_modules/`).
2. **Granularity** — bind mounts give you "everything or nothing." `develop.watch` lets you say "sync `src/` to `/app/src/` but *rebuild* when `pyproject.toml` changes" — different actions for different paths.
3. **Platform performance** — on macOS/Windows, bind mounts go through the file-sharing layer (slow). `develop.watch` does selective sync via Compose's own mechanism — faster cold-start, fewer host events.

**How.**

```yaml
services:
  api:
    build: .
    develop:
      watch:
        # Sync source changes immediately
        - action: sync
          path: ./src
          target: /app/src
          ignore:
            - "**/__pycache__/**"
            - "**/.pytest_cache/**"

        # Rebuild when dependency manifests change
        - action: rebuild
          path: ./pyproject.toml
        - action: rebuild
          path: ./uv.lock

        # Sync + restart for config changes that need a reload
        - action: sync+restart
          path: ./config
          target: /app/config
```

Run with:

```bash
docker compose watch
```

Cite: [compose file-watch how-to](https://docs.docker.com/compose/how-tos/file-watch/).

The actions:

- **`sync`** — copy file changes into the running container. No restart. Use for source files when the app handles its own hot-reload (uvicorn `--reload`, vite, nodemon).
- **`rebuild`** — full image rebuild + container recreate. Use for manifests / Dockerfile changes.
- **`restart`** (Compose ≥2.32) — restart the container without syncing; for a bind-mounted or image-baked file whose change needs a process restart.
- **`sync+restart`** (Compose ≥2.23) — sync the file, then restart the container. Use when the app *doesn't* hot-reload and a config change requires a clean restart.
- **`sync+exec`** (Compose ≥2.32) — sync, then run the rule's `exec.command` inside the container (e.g. send the app a reload signal or regenerate an asset) without restarting it.

`initial_sync: true` on a `sync+*` rule syncs the path when the watch
session starts, so files changed while watch was stopped are not stale in
the container.

```yaml
        - action: sync+exec
          path: ./templates
          target: /app/templates
          initial_sync: true
          exec:
            command: ["kill", "-HUP", "1"]
```

**Prerequisites and traps.**

1. **The image needs `stat`, `mkdir` and `rmdir`, and the container
   `USER` must be able to write the target.** When the Dockerfile drops
   to a non-root user, copy the source with `COPY --chown=<user>` so
   synced files can be updated. Minimal and distroless images can lack
   the tools.
2. **`ignore` patterns are relative to the rule's `path`**, not to the
   project directory. Rules from the build context's `.dockerignore`
   also apply.
3. **Don't sync platform-native dependency directories.** Ignore
   `node_modules/` and `.venv/` (uv's Docker guide ignores `.venv/`);
   they can contain native code built for the host, and the container
   installs its own on `rebuild`.
4. **Quote `include` patterns that start with `*`.** An unquoted
   leading `*` is a YAML alias.

```yaml
        - action: sync
          path: .
          target: /app
          ignore:
            - .venv/            # relative to path (.), not to the project directory
```

Cite: [compose-file develop — watch](https://docs.docker.com/reference/compose-file/develop/#watch),
[uv in Docker — developing in a container](https://docs.astral.sh/uv/guides/integration/docker/#developing-in-a-container).

**When NOT to apply.** When the app has no hot-reload mode and rebuild
times are short — a plain `docker compose up --build` may be simpler.
When you need bidirectional sync (`develop.watch` is host → container
only).
