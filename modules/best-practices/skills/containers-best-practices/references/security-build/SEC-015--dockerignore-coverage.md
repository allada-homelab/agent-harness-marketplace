---
type: Best-Practice Rule
title: "`.dockerignore` must be *comprehensive*, not just present"
description: "`.dockerignore` must be *comprehensive*, not just present; check coverage against a baseline (VCS, secrets, per-ecosystem build dirs, tool caches, editor/OS, Docker meta), and audit any `<name>.Dockerfile.dockerignore` too — it replaces the root file."
tags: [secrets, image-size]
x-bp-when: dockerfile
---

**What.** SEC-001 checks that a `.dockerignore` exists. This rule checks
that it actually excludes the dangerous categories — anyone can satisfy
SEC-001 with a one-line file that ignores `*.tmp`. The minimum-coverage
baseline:

| Category | Required patterns |
|---|---|
| **VCS** | `.git`, `.gitignore`, `.github` |
| **Secrets** | `.env`, `.env.*`, `!.env.example`, `**/*.pem`, `**/*.key`, `**/secrets/`, `**/.aws`, `**/.ssh`, `**/.kube`, `**/.gnupg` |
| **Platform-specific build dirs** | `**/node_modules`, `**/.venv`, `**/venv`, `**/__pycache__`, `**/target`, `**/.gradle`, `**/dist`, `**/build`, `**/.next`, `**/.nuxt` |
| **Tool caches** | `**/.pytest_cache`, `**/.mypy_cache`, `**/.ruff_cache`, `**/.turbo`, `**/.cache` |
| **Editors & OS** | `.vscode`, `.idea`, `.DS_Store`, `*.swp` |
| **Docker meta** | `Dockerfile*`, `.dockerignore`, `compose*.yml`, `docker-compose*.yml` |

**Why.** Empirically, `.dockerignore` files drift: someone adds it once
during scaffolding with three patterns, the repo grows new ecosystems
(adds a Python venv, adopts pnpm, picks up cargo), and the ignore list
never gets updated. Five months later `COPY . .` ships a 400 MB
`node_modules` and a developer's `.env.local` because nothing flagged
the gap.

Platform-specific host build directories (`.venv`, `node_modules` with
native addons like `sharp`/`esbuild`/`better-sqlite3`, Rust `target/`,
`.gradle/`) are especially dangerous: a macOS arm64 `.venv/` contains
Mach-O binaries that segfault inside a Linux container, inflates the
build context by hundreds of MB, and busts the cache on every local run.
The uv guide is explicit: *"the project virtual environment is dependent
on your local platform and should be created from scratch in the image."*

Checking for *existence* misses the most common real failure mode
(coverage gaps). Checking against a baseline catches it.

**How.** Run a diff between the project's `.dockerignore` and the
baseline above; flag any baseline category with zero matching patterns.
The most-missed category in practice is **secrets** — `.env*` and
private-key globs. The second most-missed is **per-ecosystem build
dirs** when the repo is polyglot (Python service that also has a
frontend, but only Python paths got ignored).

An **allowlist** file (`*` first, then `!src`, `!pyproject.toml`, ...)
covers every category by construction, so a per-category pattern check
must count a leading `*` as full coverage. Its gap sits *inside* the
re-included paths. The last matching line wins, so `!src` re-admits
`src/node_modules` and `src/.env` unless you exclude them again *after*
the `!` lines (`**/node_modules`, `**/.env`, `**/*.pem`, ...). Audit an
allowlist for re-excludes below its last `!` line, not for the baseline
categories.

A Dockerfile-specific ignore file (`<name>.Dockerfile.dockerignore`
next to the Dockerfile being built) "takes precedence over the
`.dockerignore` file at the root of the build context": it replaces the
root file, the two are not merged. Checked live: with `secret.txt` in
the root `.dockerignore` and only `other` in
`app.Dockerfile.dockerignore`, `docker buildx build -f app.Dockerfile .`
copied `secret.txt` into the image. Audit each such file against the
baseline for the Dockerfile it serves
([build context — filename and location](https://docs.docker.com/build/concepts/context/#filename-and-location)).

A concrete starter that covers the baseline:

```
# VCS
.git
.gitignore
.gitattributes
.github

# Secrets — exclude all dotenv, allow only the template
.env
.env.*
!.env.example
**/*.pem
**/*.key
**/*.p12
**/secrets/
**/.aws
**/.ssh
**/.kube
**/.gnupg

# Python
**/__pycache__
**/.venv
**/venv
*.py[cod]
**/.pytest_cache
**/.mypy_cache
**/.ruff_cache
**/.tox
**/dist
**/*.egg-info

# Node / frontend
**/node_modules
**/.next
**/.nuxt
**/.svelte-kit
**/.parcel-cache
npm-debug.log*
yarn-error.log*

# Rust / Java / Go
**/target
**/.gradle
**/build
**/bin

# Tool caches
**/.cache
**/.turbo
coverage
*.log

# Editors / OS
.vscode
.idea
*.swp
.DS_Store

# Docker meta — don't recursively copy these into images
Dockerfile*
.dockerignore
compose*.yml
docker-compose*.yml
```

**When NOT to apply.** Unusual repos with documented reasons for
including paths the baseline excludes — e.g. a "secrets" directory that
genuinely contains *public* certificates, intentionally shipped in the
image. Document the deviation in a comment in `.dockerignore` itself.
