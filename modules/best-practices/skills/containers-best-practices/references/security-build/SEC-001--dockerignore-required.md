---
type: Best-Practice Rule
title: Always have a `.dockerignore`
description: "Always have a `.dockerignore`. At minimum: `.git`, `node_modules`, `__pycache__`, `.venv`, `.env*`, `dist/`, build artifacts."
tags: [secrets, image-size]
x-bp-when: dockerfile
---

**What.** A `.dockerignore` at the build context root excludes files from
the context Docker sends to the daemon. Without it, *everything* in the
working directory is shipped to the build — slow, leaky, and often
including things that should never be in an image.

**Why.** Three failure modes:

1. **Performance** — `node_modules/` and `.venv/` can be hundreds of MB. Without `.dockerignore`, they get shipped every build, then potentially re-copied into the image.
2. **Cache invalidation** — files that change frequently (logs, editor swap files) bust the build cache even if your `COPY` doesn't reference them, because the build context hash includes them.
3. **Secrets** — `.env`, `.aws/credentials`, `.git/config` (which often contains tokens), private keys. `COPY . .` will happily slurp these into a layer.

**How.** A solid starter `.dockerignore` for most repos:

```
# VCS
.git
.gitignore

# Python
**/__pycache__
*.py[cod]
*$py.class
**/.venv
**/venv
.env
.env.*
!.env.example
**/.pytest_cache
**/.mypy_cache
**/.ruff_cache
**/dist
**/build
**/*.egg-info

# Node
**/node_modules
npm-debug.log
yarn-error.log
**/.next
**/.nuxt

# Editors
.vscode
.idea
*.swp
.DS_Store

# Docker itself
Dockerfile*
.dockerignore
compose*.yml
docker-compose*.yml

# Build artifacts and caches
# (comments must start the line: `target  # Rust` would be read as a pattern)
# Rust
**/target
# Java
**/.gradle
# Go (if you have one)
**/bin
coverage
*.log

# Secrets (defense in depth — they shouldn't be here, but if they are, exclude)
**/*.pem
**/*.key
**/secrets/
```

Patterns match from the context root (Go `filepath.Match`). `*.pem` or
`node_modules` excludes only `./x.pem` and `./node_modules`, so
`src/leak.pem` and `web/node_modules` still ship. Prefix any pattern
that can appear below the root with `**/`
([build context — matching](https://docs.docker.com/build/concepts/context/#matching)).

Tune per project. Critically, **exclude `.env*` but include `.env.example`**
(the `!.env.example` line above).

**When NOT to apply.** Never — every project should have one.
