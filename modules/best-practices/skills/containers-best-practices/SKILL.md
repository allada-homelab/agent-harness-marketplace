---
name: containers-best-practices
description: Use when working with Dockerfiles, compose.yml, buildx, devcontainer.json, or .dockerignore — including Python (uv/pip), Go, Node/TS/Bun/React, Rust, and polyglot builds. Covers image hardening, multi-stage builds, BuildKit cache/secret mounts, standalone Dockerfile examples, compose services, GPU/Model Runner, dev containers, and security footguns. For non-container packaging use python-, uv-, or go-best-practices.
user-invocable: false
---

# Container best practices

A curated rule set, deep-dive references, and complete standalone templates for
Dockerfiles (app and dev images), `docker-compose`/`compose.yml`, buildx, and
`devcontainer.json`.

## Start here — read `./examples/` and `./references/`, not just the rule index

The rule index below is a **map, not the full guidance** — one-line summaries
omit critical flags, cache-mount caveats, and exceptions.

1. **Authoring or refactoring a Dockerfile:** Open [`./examples/README.md`](./examples/README.md)
   and read the matching standalone template under `./examples/` (plus
   [`./examples/.dockerignore`](./examples/.dockerignore)) **before** writing code.
   Each example composes all general and language-specific rules end-to-end and
   is verified with both fixture builds and `docker buildx build --check`.
2. **Applying or auditing any rule:** Open the corresponding `./references/` file
   (`dockerfile.md`, `security-build.md`, `uv-python.md`, `go.md`, `node-js.md`,
   `rust.md`, `buildx.md`, `compose.md`, `devcontainer.md`) and read the full
   **What / Why / How / When NOT to apply** entry — never guess flags or
   exceptions from the one-line summary alone.
3. **Explaining changes:** Cite the stable rule ID (e.g., `DOCKER-005`, `UV-002`).

## When to apply this skill

Activate when any of these are true:

- The conversation involves Docker, container images, dev containers, or `docker-compose`.
- The user is editing or generating a `Dockerfile`, `*.dockerfile`, `devcontainer.json`, `compose.yml`, `compose.yaml`, `docker-compose.yml`, `docker-compose.yaml`, or `.dockerignore`.
- The user asks to scaffold a new repo that will need containers.
- The user asks about container image hardening, buildx, build checks, GPU compose services, Docker Model Runner, or language container builds (Python/`uv`/`pip`, Go, Node.js/TypeScript/Bun/React/Next.js, Rust, polyglot).
- The `containers-audit` skill is invoked.

## Coverage

Topics the rule index and `./examples/` cover, for matching against the task at hand:

- **Dockerfile authoring** — multi-stage builds, parallel BuildKit DAGs, builder `-dev`/full-image vs minimal runtime splits, layer ordering, non-root users, `COPY --chown`/`--chmod`, signal handling / PID 1 / `STOPSIGNAL`, read-only rootfs readiness, `VOLUME` pitfalls, healthchecks, `# syntax=docker/dockerfile:1` pin, HereDoc + `pipefail`, `COPY --exclude` / `--parents` / `--link`, ephemeral `--mount=from=`, `WORKDIR`, exec-form `ENTRYPOINT`/`CMD`, OS-codename + multi-arch digest pins, and production anti-patterns.
- **BuildKit & buildx** — `RUN --mount=type=cache|secret|ssh`, named build contexts (`--build-context`), cache backends (gha / registry / inline / local), `--load` vs `--push`, `docker buildx bake`, builder drivers, `docker buildx debug build`, `docker buildx build --check` lint, reproducible builds (`SOURCE_DATE_EPOCH` + `rewrite-timestamp`), SBOM + provenance attestations and their registry-compatibility caveats.
- **Compose** — service dependencies, `secrets:`, `develop.watch`, `configs:`, `include:`, `gpus:`, `models:` (Docker Model Runner).
- **Dev containers** — lifecycle hook choice, named-volume strategy, package-manager caches shared host-wide (uv, Go, npm, bun, pre-commit) and what not to share (managed Python, Playwright, VS Code extensions, Claude Code installs, Terraform plugins), agentic CLI tool state (Claude / Codex / `gh`) in per-worktree volumes rather than host bind mounts, `runArgs` / capabilities / `init`, declarative `secrets` property, `devcontainer-lock.json`, `hostRequirements.gpu`, SSH agent + known_hosts + git credentials, `containerEnv` vs `remoteEnv`, editor-vs-CLI parity, Docker socket risk, base-image tag pinning.
- **Python in containers (uv & legacy pip)** — two-pass sync, `--locked` vs `--frozen`, `UV_COMPILE_BYTECODE`, `UV_TOOL_BIN_DIR`, no `uv run` as prod PID 1, shared `base` stage, and legacy `pip` fallback (strongly recommending `uv`).
- **Go in containers (`GOC-`)** — zero-QEMU `BUILDPLATFORM` cross-compilation, dual cache mounts, binary stripping, `distroless/static:nonroot` vs `scratch`, Go 1.25+ `GOMAXPROCS`/`GOMEMLIMIT`, private modules.
- **Node.js, TypeScript, Bun & React (`NODE-`)** — parallel `build` + `deps-prod`, `NODE_ENV=production` timing, direct `node`/`bun` behind `tini`, `pnpm` without Corepack (Node 25+) + `pnpm deploy`, Bun cache mounts + `--compile` libc parity, React/Vite → `nginxinc/nginx-unprivileged`, Next.js `standalone`, Prisma/native addon ABI parity, private registry secret mounts.
- **Rust in containers (`RUST-`)** — `cargo-chef` caching, `/app/target` cache-mount copy-out vs ephemeral CI trade-offs, `--locked` + stripping, `distroless/cc:nonroot` vs musl allocator, self-healthcheck, private Cargo auth.
- **Reference Dockerfile examples** — 11 complete, rule-annotated, `buildx --check`-verified standalone examples under `./examples/` plus annotated `.dockerignore`.
- **Package managers** — `apt-get update`+`install` pairing, `--no-install-recommends`, `apk --no-cache` vs `/var/cache/apk` mount, `pip --no-cache-dir` vs cache mount, APT cache mount caveats.
- **Security & hygiene** — secret-shaped `ARG`/`ENV` detection, rootless / userns-remap daemons, `COPY .env` / `COPY .git` bans, `ADD <url>` checksum requirement, `curl | sh` checksum verification, `chmod 777` detection, `no-new-privileges`, image pinning by digest, `.dockerignore` existence *and* coverage, `.gitignore` checks for `.env`, OCI image labels, `MAINTAINER` deprecation, `EXPOSE`/`CMD` port + `0.0.0.0` binding agreement, json-file log rotation.

## Applicability

Rules with no `when:` tag apply to any repository with container files. A
tagged rule applies only when its tag's check matches the repository. To
audit a repo, run each check once, then read the untagged rules plus the
rules whose tag matched.

| Tag | Applies when | Detect |
|---|---|---|
| `dockerfile` | The repo has a Dockerfile | `git ls-files \| grep -iE '(^\|/)(Dockerfile[^/]*\|[^/]*\.dockerfile\|Containerfile)$'` |
| `cache-mount` | A Dockerfile uses BuildKit cache mounts | `git grep -l 'mount=type=cache' -- '*Dockerfile*' '*.dockerfile' '*Containerfile*'` |
| `build-secrets` | The build consumes secrets or SSH | `git grep -lE 'mount=type=(secret\|ssh)\|--secret[ =]\|--ssh[ =]\|GIT_AUTH_(TOKEN\|HEADER)'` |
| `compose` | The repo has a Compose file | `git ls-files \| grep -iE '(^\|/)(docker-)?compose[^/]*\.ya?ml$'` |
| `devcontainer` | The repo has a dev container | `git ls-files \| grep -E '(^\|/)\.devcontainer(/[^/]+)*/devcontainer\.json$\|(^\|/)\.devcontainer\.json$'` |
| `uv` | An image or Compose service uses uv | `git grep -lE 'astral-sh/uv\|uv (sync\|pip\|tool)' -- '*Dockerfile*' '*.dockerfile' '*compose*.y*ml'` |
| `python-pip` | A Dockerfile installs Python packages with pip (excluding `uv pip`) | `git grep -E '\bpip3? install' -- '*Dockerfile*' '*.dockerfile' '*Containerfile*' \| grep -vqE '\buv[[:space:]]+pip'` |
| `go` | A Dockerfile builds a Go binary | `git grep -lE 'FROM.*golang\|\bgo (mod\|build)' -- '*Dockerfile*' '*.dockerfile' '*Containerfile*'` |
| `node-js` | A Dockerfile builds a Node.js, TypeScript, Bun, React, or Next.js app | `git grep -lE 'FROM.*(node\|oven/bun)\|npm ci\|pnpm \|bun (install\|build\|run)' -- '*Dockerfile*' '*.dockerfile' '*Containerfile*'` |
| `rust` | A Dockerfile builds a Rust crate | `git grep -lE 'FROM.*(rust\|cargo-chef)\|cargo (build\|chef)' -- '*Dockerfile*' '*.dockerfile' '*Containerfile*'` |
| `ci-build` | CI or scripts build or push images | `git grep -lE 'docker/(build-push\|setup-buildx\|bake\|login\|metadata)-action\|docker (buildx )?(build\|bake\|push)' -- .github/workflows .gitlab-ci.yml scripts Makefile justfile` |
| `cache-export` | A build exports its cache | `git grep -lE -- '--cache-to\|cache-to:\|cache_to:' -- .github .gitlab-ci.yml '*bake*' '*compose*.y*ml' scripts Makefile justfile` |
| `multi-platform` | Images are built for more than one platform | `git grep -lE -- '(--platform[ =]\|platforms:).*(linux/[a-z0-9/]+,\|\[.*,)' -- .github .gitlab-ci.yml '*bake*' '*compose*.y*ml' scripts Makefile justfile` |
| `attestations` | Builds attach SBOM or provenance | `git grep -lE -- '--(sbom\|provenance\|attest)\b\|^\s*(sbom\|provenance\|attest):' -- .github .gitlab-ci.yml '*bake*' scripts Makefile justfile` |
| `docker-host` | The repo configures a Docker daemon | `git ls-files \| grep -E '(^\|/)daemon\.json$'`, or `git grep -lE 'userns-remap\|dockerd-rootless'` |

Core rules (`DOCKER-001`–`039`, `DEVC-*`, `COMPOSE-*`, `BUILDX-001`–`015`,
`SEC-*`, `UV-001`–`012`) were last checked on 2026-11-03 against docker/docs
main (d40e4d2), devcontainers/spec main (c95ffee) and uv 0.13.7 (316c827), with
live runs on Docker Engine 29.9.0, Buildx 0.38.0 and Compose 5.6.0, by the
`rules-sweep` command in the `best-practices-maintainer` module. The language
extensions (`DOCKER-040`–`049`, `BUILDX-016`, `UV-013`–`015`, `GOC-*`,
`NODE-*`, `RUST-*`) and `./examples/` were added and live-verified against
fixture builds on 2026-11-29.

## Rules — Dockerfile authoring

See [`references/dockerfile.md`](./references/dockerfile.md).

- **DOCKER-001** — Use multi-stage builds for any compiled or dependency-heavy app. _(when: dockerfile)_
- **DOCKER-039** — Name build stages (`FROM … AS build`) and `COPY --from=build` by name; `COPY --from=0` silently points at another stage when stages are added or reordered. _(when: dockerfile)_
- **DOCKER-002** — Pin base images by digest (`image@sha256:...`), not just tag, and pair every pin with a bot that updates the digest and with scheduled rebuilds. _(when: dockerfile)_
- **DOCKER-003** — Order layers cache-friendly: dependency manifests first, source last. _(when: dockerfile)_
- **DOCKER-004** — `COPY` only what's needed; rely on `.dockerignore` to keep context small. _(when: dockerfile)_
- **DOCKER-005** — Run as a non-root user in the final stage, with an explicit `USER <uid>:<gid>`; a user with no primary group runs with the root group. _(when: dockerfile)_
- **DOCKER-038** — Don't install or use `sudo` in runtime images; do root work before `USER` and drop privileges with `exec gosu` when a process must start as root. _(when: dockerfile)_
- **DOCKER-006** — Use `tini`/`dumb-init` (or run with `--init`) for proper PID 1 / signal handling. _(when: dockerfile)_
- **DOCKER-007** — Add `HEALTHCHECK` for long-lived services. _(when: dockerfile)_
- **DOCKER-009** — Use `RUN --mount=type=cache` for package managers under BuildKit; it must be optional for correctness, and a non-root step needs `uid=`/`gid=` on the mount. _(when: cache-mount)_
- **DOCKER-011** — Minimize the final image: distroless / alpine / slim — choose with eyes open. _(when: dockerfile)_
- **DOCKER-012** — Set an absolute `WORKDIR` (leading `/`) explicitly; never rely on `/` or the base image's directory; `WORKDIR` does not expand a tilde. _(when: dockerfile)_
- **DOCKER-013** — Prefer `ENTRYPOINT` (exec form) + exec-form `CMD` over shell form; single quotes silently fall back to shell form, and a derived `ENTRYPOINT` resets an inherited `CMD`. _(when: dockerfile)_
- **DOCKER-014** — Use HereDoc syntax (`RUN <<EOF ... EOF`) for multi-line `RUN` blocks. _(when: dockerfile)_
- **DOCKER-015** — Use `set -o pipefail` (or exec-form bash) for piped `RUN` commands. _(when: dockerfile)_
- **DOCKER-016** — Prefer `COPY --link` unless the copy relies on earlier filesystem state (destination symlinks, an existing directory's mode); with `--link`, `--chown` must be numeric. _(when: dockerfile)_
- **DOCKER-017** — Scope BuildKit cache mount `id=` by `${TARGETARCH}` for multi-platform builds. _(when: cache-mount)_
- **DOCKER-036** — Redeclare global and platform `ARG`s (`ARG TARGETARCH`) inside each stage that uses them; otherwise they expand to an empty string with no error. _(when: dockerfile)_
- **DOCKER-037** — Use `ARG` or an inline `RUN` prefix for build-only values like `DEBIAN_FRONTEND`, not `ENV`, which persists at runtime and silently overrides `--build-arg`. _(when: dockerfile)_
- **DOCKER-018** — Remove the `docker-clean` snippet from the image's apt.conf.d before mounting an APT cache (otherwise the cache is silently wiped after every install). _(when: cache-mount)_
- **DOCKER-019** — `apt-get update` and `apt-get install` must share a single `RUN` — split layers cache the package index separately and serve stale data on rebuild. _(when: dockerfile)_
- **DOCKER-020** — Pass `--no-install-recommends` to `apt-get install` (and the RHEL `--setopt=install_weak_deps=False` equivalent) — recommends pull in tens of MB of unneeded packages. _(when: dockerfile)_
- **DOCKER-021** — `pip install` takes `--no-cache-dir` and uv takes `--no-cache` / `UV_NO_CACHE=1`, unless the install is wrapped in a BuildKit cache mount; the default cache bloats the layer. _(when: dockerfile)_
- **DOCKER-022** — Replace deprecated `MAINTAINER` (flagged by the `MaintainerDeprecated` check) with `LABEL org.opencontainers.image.authors=...` / `.vendor=...`. _(when: dockerfile)_
- **DOCKER-023** — Declare OCI image labels (`org.opencontainers.image.source`, `.revision`, `.version`, `.created`, `.licenses`) for traceability; declare per-build ARGs after the last `RUN` so they don't bust its cache. _(when: ci-build)_
- **DOCKER-024** — Avoid `chmod 777` / `chmod -R 777`; almost always masks a UID mismatch that wants `chown` instead. _(when: dockerfile)_
- **DOCKER-025** — `EXPOSE` must agree with the port `CMD`/`ENTRYPOINT` actually binds, and containerized servers must bind `0.0.0.0` (not `127.0.0.1`); drift breaks `docker run -P`, compose `expose:`, and published ports. _(when: dockerfile)_
- **DOCKER-026** — Never `curl ... | sh` without checksum verification — fetch remote artifacts with `ADD --checksum=sha256:...` (Dockerfile ≥1.6) or verify `sha256sum` before executing. _(when: dockerfile)_
- **DOCKER-027** — Pin `# syntax=docker/dockerfile:1` at the top of every Dockerfile; don't pin an older minor like `:1.8`, except pin a full version when the file sets `# check=error=true`. _(when: dockerfile)_
- **DOCKER-028** — Use `COPY --exclude=<pattern>` (Dockerfile ≥1.19) to filter unwanted files from multi-file copies instead of `COPY` + `RUN rm` or multi-COPY workarounds. _(when: dockerfile)_
- **DOCKER-029** — Run `docker build --check` as a Dockerfile lint step in CI (Buildx ≥0.15, Dockerfile ≥1.8); it exits non-zero on violations, `# check=error=true` (with a full-version syntax pin) fails ordinary builds too, and `skip=` names are case-sensitive. _(when: dockerfile)_
- **DOCKER-030** — Make image builds bit-for-bit reproducible via `SOURCE_DATE_EPOCH` + `--output type=image,...,rewrite-timestamp=true` (BuildKit ≥0.13); a changing epoch invalidates the cache from `WORKDIR` on. _(when: dockerfile)_
- **DOCKER-031** — Use `COPY --parents` (Dockerfile ≥1.20) to preserve source directory structure instead of flattening or post-copy `mkdir`. _(when: dockerfile)_
- **DOCKER-032** — Cap heavy `RUN` steps with build-time resource limits (`--resource memory=` / `cpu-quota=`, one key per flag; there is no `cpu` key) on shared builders. _(when: dockerfile)_ _(requires buildx>=0.35, buildkit>=0.31, dockerfile>=1.25)_
- **DOCKER-033** — Pin `RUN --network=none` on steps that must not touch the network, to enforce reproducibility. _(when: dockerfile)_
- **DOCKER-035** — Bind-mount build-only inputs (`RUN --mount=type=bind`, output written outside the read-only mount) instead of `COPY`ing them into a layer and the build cache. _(when: dockerfile)_
- **DOCKER-040** — Use `COPY --chown=<uid>:<gid>` (numeric IDs with `--link`) and `COPY --chmod=0755` instead of follow-up `RUN chown`/`RUN chmod`, which duplicate copied files on overlayfs. _(when: dockerfile)_
- **DOCKER-041** — Use ephemeral tool mounts (`RUN --mount=from=<image@sha256:...>,source=...,target=...`) for build-only CLI tools so they never enter any image layer. _(when: dockerfile)_
- **DOCKER-042** — Alpine `apk` cache hygiene: use `apk add --no-cache` without a mount, OR enable Alpine's `apk` cache symlink + mount `--mount=type=cache,id=apk-${TARGETARCH:-amd64},target=/var/cache/apk,sharing=locked` without `--no-cache` or `rm -rf`. _(when: dockerfile)_
- **DOCKER-043** — Structure independent build stages (frontend, backend, prod-deps) as a parallel BuildKit DAG with narrow subtree copies so stages run concurrently without cross-invalidating caches. _(when: dockerfile)_
- **DOCKER-044** — Keep compilers, `-dev` headers, and full official images strictly in `builder` stages; copy built artifacts into a non-full minimal `final` stage with only runtime `.so` libraries. _(when: dockerfile)_
- **DOCKER-045** — Make Dockerfiles read-only rootfs ready (paired with SEC-031): pre-compile bytecode/assets at build time, redirect temp/pid/cache paths to `/tmp`, and avoid runtime rootfs writes. _(when: dockerfile)_
- **DOCKER-046** — Check the base image's `StopSignal` first (`docker image inspect`), and set `STOPSIGNAL` explicitly when installing a non-SIGTERM daemon yourself (e.g., Nginx on plain Debian/Alpine needs `STOPSIGNAL SIGQUIT`; official Nginx images already set it). _(when: dockerfile)_
- **DOCKER-047** — Pin base image OS codenames (`-trixie`, `-bookworm`, `alpine:3.23`) alongside multi-arch manifest-list digests so OS major bumps never silently swap libc/OpenSSL ABI. _(when: dockerfile)_
- **DOCKER-048** — Avoid general production Dockerfile anti-patterns: legacy `--squash`, debug/network utilities (`curl`, `wget`, `vim`, `procps`) in prod stages, and `pip install --upgrade pip` (see NODE-003 / UV-013 for PM-as-PID-1). _(when: dockerfile)_
- **DOCKER-049** — Avoid `VOLUME` instructions in application Dockerfiles (leaks orphaned anonymous volumes on `docker run` without `-v` and punches writable holes through `--read-only`); declare volumes in Compose/Kubernetes instead. _(when: dockerfile)_

## Rules — Dev containers

See [`references/devcontainer.md`](./references/devcontainer.md).

- **DEVC-001** — Map host UID/GID to avoid file-ownership pain on bind mounts (`updateRemoteUserUID`; it skips taken UIDs, is off on macOS, only re-owns `$HOME`, and misfires under rootless Docker). _(when: devcontainer)_
- **DEVC-002** — Put long-running installs in the **image**, not `postCreateCommand`. _(when: devcontainer)_
- **DEVC-003** — Use official `features` for common tooling instead of hand-rolling; always write the major tag (`:1` pins the feature major; untagged means `:latest`, which can be a newer major), the `version` option is the tool version; avoid deprecated legacy, GitHub-release and renamed Feature IDs. _(when: devcontainer)_
- **DEVC-004** — Pick the right lifecycle hook: `onCreateCommand` vs `updateContentCommand` vs `postCreateCommand` vs `postStartCommand` vs `postAttachCommand`; every in-container hook sees the mounted source, prebuild hooks get no user secrets (credential steps go in `postCreateCommand`), and a failing hook skips all later ones. _(when: devcontainer)_
- **DEVC-028** — Pick the lifecycle command form deliberately: a string runs in `/bin/sh`, an array is argv with no shell (`&&` and `$VARS` pass literally), an object runs its entries in parallel and all must succeed; `runArgs` is argv too. _(when: devcontainer)_
- **DEVC-005** — Share each concurrency-safe package-manager cache (uv, Go build + module cache, npm, bun) as one host-wide named volume (`uv-cache`, not `<repo>-uv-cache`) at the same absolute path in every dev container, on a local volume, never NFS; schedule `uv cache prune` for idle times and never run a cache's clean or `--force` command while other containers use it. _(when: devcontainer)_
- **DEVC-029** — Set `UV_LINK_MODE=copy` when the uv cache is its own mount: hardlinks never cross Docker mounts, even two mounts of one volume; keep the venv per container instead of moving it into the cache mount. _(when: devcontainer)_
- **DEVC-030** — Don't share uv's managed-Python install dir across dev containers by default: one container's `uv python uninstall` / `--reinstall` breaks every other container's venv. If shared, use its own volume (never inside the uv cache), an identical path, and never uninstall or reinstall. _(when: devcontainer)_
- **DEVC-031** — Share one pre-commit store at a constant path (`PRE_COMMIT_HOME`); never run `pre-commit gc` (deletes other containers' repos) or `pre-commit clean` on it. _(when: devcontainer)_
- **DEVC-032** — Keep Playwright browsers, VS Code server extensions, Claude Code's native installs and Terraform's plugin cache per container: each deletes or assumes exclusive use of what it thinks is unused. _(when: devcontainer)_
- **DEVC-006** — Be deliberate about `mounts` and `workspaceFolder`: never mount key files or credential dirs (SSH goes through the agent, DEVC-019); set `workspaceMount` together with `workspaceFolder`, mount the repo root, and set `workspaceFolder` explicitly in Compose configs (it defaults to `/`). _(when: devcontainer)_
- **DEVC-007** — Choose `remoteUser` vs `containerUser` consciously; on images that supply a non-root user (mcr devcontainers images do it via their metadata label) set neither. _(when: devcontainer)_
- **DEVC-008** — Don't commit secrets in `devcontainer.json`; use `${localEnv:...}` or a mounted env file. `containerEnv`/`remoteEnv` are not secret handling (`docker inspect` shows `containerEnv`), so setup-only credentials go through `--secrets-file` / Codespaces secrets. _(when: devcontainer)_
- **DEVC-009** — Declare required `customizations.vscode.extensions` and settings the project assumes. _(when: devcontainer)_
- **DEVC-010** — Lifecycle scripts must be idempotent (they re-run on rebuild). _(when: devcontainer)_
- **DEVC-011** — Prefer `image` or `build` + a pinned base; avoid bare `Dockerfile` references that resolve ambiguously. _(when: devcontainer)_
- **DEVC-012** — Cross-platform host mount paths use `${localEnv:HOME}${localEnv:USERPROFILE}`; an empty or missing bind source is a hard mount error, and `${localEnv:VAR:default}` covers only an unset variable. _(when: devcontainer)_
- **DEVC-013** — Two-tier named volume naming: `<tool>-cache` host-wide for DEVC-005's shareable caches (`<repo>-<tool>` for any other cache), `<repo>-<purpose>-${devcontainerId}` for per-worktree state (`.venv`, history, tool auth); chown mount targets and the parent dirs Docker creates root-owned; prune orphaned per-worktree volumes by name, never `docker volume prune --all`. _(when: devcontainer)_
- **DEVC-014** — On macOS, mount `.venv` (and other heavy tool-generated dirs) as a named volume — bind-mounted Python venvs are dramatically slower through VirtioFS. On Linux too when host and container both run uv: a shared venv symlinks an interpreter missing on the other side, so each side deletes and rebuilds it. _(when: devcontainer)_
- **DEVC-015** — Persist agentic CLI tool state (the home-directory `.claude`, `.codex`, `.config/gh` dirs, etc.) in per-worktree named volumes. Don't bind-mount these from the host — leaks tokens and conversation history both directions. Don't omit the mount — every rebuild wipes login state. _(when: devcontainer)_
- **DEVC-016** — Use `forwardPorts` + `portsAttributes` for editor port forwarding, but the devcontainer CLI ignores them — use `appPort` (published on `127.0.0.1`) for headless use, with the server listening on `0.0.0.0` inside the container (a loopback-bound server resets published connections); `runArgs` only for flags the spec doesn't model. _(when: devcontainer)_
- **DEVC-017** — Add capabilities deliberately via the first-class `capAdd` / `securityOpt` properties (they also reach compose, unlike `runArgs`); never default to `privileged`. The merge only adds privilege: a Feature's or image label's `privileged: true` wins over your `false`, so audit what you pull in. _(when: devcontainer)_
- **DEVC-018** — Set `"init": true` at the devcontainer.json level (it also reaches Compose configs; `services.<x>.init: true` is an alternative) so signals + zombie reaping work — not `runArgs --init`, which Compose configs silently ignore; same DOCKER-006 rationale, at the dev-container layer. _(when: devcontainer)_
- **DEVC-019** — SSH and git credentials: bind the host ssh-agent socket (the CLI never forwards it), never key files or the host SSH dir; pin known_hosts; strip credential helpers and host pagers from a copied gitconfig. _(when: devcontainer)_
- **DEVC-020** — Use the top-level `secrets` property to declare *recommended* secret names (Codespaces offers an optional prompt; the devcontainer CLI ignores it); `--secrets-file` feeds lifecycle commands only. _(when: devcontainer)_
- **DEVC-021** — Commit `devcontainer-lock.json` (stable, generated by default in CLI ≥0.87.0) for reproducible feature versions; use `--frozen-lockfile` in CI. _(when: devcontainer)_
- **DEVC-022** — Declare `hostRequirements.gpu` for GPU dev containers; don't hard-code `runArgs --gpus all` (the CLI adds it when it detects a GPU). _(when: devcontainer)_
- **DEVC-023** — `containerEnv` reaches every process (`docker exec`, agents); `remoteEnv` only tool-spawned ones; `${containerEnv:VAR}` is valid only in `remoteEnv`. _(when: devcontainer)_
- **DEVC-024** — Configs started headless (CLI, CI, agents) must do what VS Code does for you: agent forwarding, gitconfig, known_hosts, port forwarding, GPG. _(when: devcontainer)_
- **DEVC-025** — A Docker socket (docker-outside-of-docker) is root on the host — every credential boundary is moot with it, especially with auto-approve agents; make it an explicit, documented choice. _(when: devcontainer)_
- **DEVC-026** — Pin mcr dev container images to `<image-major>-<lang>-<os>` (e.g. `python:3-3.14-trixie`) or a digest; short tags float across image majors and OS releases, which breaks features. _(when: devcontainer)_
- **DEVC-027** — Set `"overrideCommand": false` when the image's `CMD` must run: image/Dockerfile configs default to `true` (CMD replaced by a sleep loop), Compose configs to `false`. _(when: devcontainer)_

## Rules — docker-compose

See [`references/compose.md`](./references/compose.md).

- **COMPOSE-001** — Use `depends_on` with `condition: service_healthy`, not bare `depends_on`; add `restart: true` (≥2.17) to restart on dependency updates and `required: false` (≥2.20) for optional dependencies. _(when: compose)_
- **COMPOSE-002** — Pick named volumes vs bind mounts deliberately; start relative bind sources with `./`, and use long syntax with `create_host_path: false` when a missing source must be an error rather than a new root-owned directory. _(when: compose)_
- **COMPOSE-003** — Use `env_file` for non-secret, per-environment config (credentials go to secrets, SEC-009); `environment:` beats `env_file` even when empty, later env files win, and optional files need `required: false`. _(when: compose)_
- **COMPOSE-004** — Gate optional services with `profiles` (tools, debug, monitoring); a dependency in an inactive profile is an error, not auto-enabled — share the profile, leave the dependency unprofiled, or use `required: false`. _(when: compose)_
- **COMPOSE-005** — Commit `compose.override.yml` as the shared dev overlay; prod uses `-f`, personal tweaks a gitignored `compose.local.yml`. _(when: compose)_
- **COMPOSE-035** — Override files append `ports`/`expose`/`dns`/`tmpfs` and merge volumes/secrets/configs by target; use `!override` / `!reset` to replace or clear a list, and check the merge with `docker compose config`. _(when: compose)_
- **COMPOSE-006** — Compose v2 ignores the top-level `version:` key — remove it from new files. _(when: compose)_
- **COMPOSE-033** — Choose the project name deliberately: a unique `-p`/`COMPOSE_PROJECT_NAME` per CI build on shared runners; a fixed top-level `name:` only when volumes must survive any checkout directory, since it makes every worktree share them. _(when: compose)_
- **COMPOSE-039** — An explicit `name:` on a top-level volume, network or config is used verbatim and shared across projects; set it only for deliberately shared resources (with `external: true` in consumers). _(when: compose)_
- **COMPOSE-007** — Define explicit `networks` for multi-service apps; don't rely on the default bridge for everything. _(when: compose)_
- **COMPOSE-036** — Address services as `<service>:<container port>` (db:5432, not the published host port), never by container IP; reach the host via `extra_hosts: host.docker.internal:host-gateway`. _(when: compose)_
- **COMPOSE-037** — Keep ordinary services off `network_mode: host` (host-wide network access, no service DNS, `ports:` silently discarded with a warning) and `network_mode: bridge` (no service-name resolution). _(when: compose)_
- **COMPOSE-041** — Publish only ports the host needs; an unqualified `ports:` mapping binds 0.0.0.0 and bypasses the host firewall — bind dev-only ports to `127.0.0.1:HOST:CONTAINER` and don't publish backing services at all. _(when: compose)_
- **COMPOSE-009** — Use `restart: unless-stopped` for long-lived services; it differs from `always` only in keeping a manually stopped container stopped across a daemon restart. _(when: compose)_
- **COMPOSE-010** — Use YAML anchors / `extends` instead of duplicating service definitions. _(when: compose)_
- **COMPOSE-011** — Healthchecks belong on the services that need to be waited on, not the waiters. _(when: compose)_
- **COMPOSE-012** — Run per-service setup (migrations, volume chown) as `pre_start` steps (Compose ≥5.3.0; skipped after success, rerun on definition change, failure or recreate); keep a `restart: "no"` one-shot gated by `service_completed_successfully` for setup several services share — it reruns on every `up`. Make both idempotent. _(when: compose)_
- **COMPOSE-013** — Postgres: mount the data volume at `/var/lib/postgresql/data` for ≤17 and at `/var/lib/postgresql` for 18+ (version-qualified `PGDATA`); the wrong level silently writes to an anonymous volume. _(when: compose)_
- **COMPOSE-014** — Reverse-proxy healthchecks hit a *local* endpoint (e.g. nginx `location = /__healthz`), not a path that proxies upstream — otherwise backend slowness restarts the proxy. _(when: compose)_
- **COMPOSE-015** — Use `develop.watch` (Compose ≥ 2.22) for hot-reload — `sync` / `rebuild` / `restart` / `sync+restart` / `sync+exec` per path, plus `initial_sync`; the image needs `stat`/`mkdir`/`rmdir` and a writable target (`COPY --chown`), `ignore` is relative to the rule's `path`, and `.venv/`/`node_modules/` stay unsynced. _(when: compose)_
- **COMPOSE-016** — Use the top-level `configs:` block for non-secret config files; pairs cleanly with `secrets:` (SEC-009) and avoids the "single-file bind mount becomes a directory" footgun. _(when: compose)_
- **COMPOSE-017** — Set `pull_policy` explicitly on shared / production stacks; the default `missing` silently runs stale images for mutable tags other than `latest` (which is always pulled). `daily` / `weekly` / `every_<duration>` sit in between. _(when: compose)_
- **COMPOSE-034** — When one service's Dockerfile builds `FROM` another service's image, declare `build.additional_contexts: {base: "service:<name>"}` — Compose builds in parallel and doesn't order builds by `image:` name. _(when: compose)_
- **COMPOSE-018** — Know the two unrelated `.env` mechanisms: project-dir `.env` (parse-time `${VAR}` substitution) vs `env_file:` (runtime container env). Shell variables win; `--env-file` replaces the project `.env` rather than layering over it; inspect with `docker compose config`. _(when: compose)_
- **COMPOSE-031** — Mark required interpolated variables `${VAR:?message}` and optional ones `${VAR:-default}`; a bare unset `${VAR}` becomes an empty string with only a warning (`postgres:${V}` → `postgres:`). _(when: compose)_
- **COMPOSE-032** — Escape literal `$` as `$$` in compose files (container-side vars in command/healthcheck, via explicit `sh -c`); in env files single-quote values with `$` or use `format: raw` — otherwise `ab$cd` arrives as `ab`. _(when: compose)_
- **COMPOSE-023** — Set `security_opt: ["no-new-privileges:true"]` and `cap_drop: [ALL]` (adding back only needed caps) on production services; `no-new-privileges`, `=true` and `:true` are equivalent spellings. _(when: compose)_
- **COMPOSE-026** — Declare `logging:` on long-lived services — prefer the `local` driver (rotates by default); on `json-file` set `max-size` + `max-file`, since it has no size limit and silently fills the host disk. _(when: compose)_
- **COMPOSE-038** — Set `deploy.resources.limits` (memory, cpus, pids) on long-lived services on shared hosts — plain Compose applies them; one source per limit; rootless needs cgroup v2 + systemd. _(when: compose)_
- **COMPOSE-040** — Put container labels (Traefik, autoheal, discovery) under the service's `labels:`; `deploy.labels` never reach containers under plain Compose. _(when: compose)_
- **COMPOSE-019** — Use the `include:` directive (Compose ≥2.20) to compose modular sub-applications into a parent project; distinct from `extends:` (single-service) and `-f` (file-level merge). A redeclared included service silently merges — customize via a per-include override path. Remote `oci://` sources need Compose ≥2.34 (and COMPOSE-028). _(when: compose)_
- **COMPOSE-020** — Use the `gpus:` shorthand (Compose ≥2.30) for GPU services; on shared hosts set `count` or `device_ids` (never both — unset reserves every GPU), and give the longhand `capabilities`. _(when: compose)_
- **COMPOSE-021** — Use the top-level `models:` block (Compose ≥2.38) for declarative AI-model dependencies via Docker Model Runner (Docker Engine or Desktop); `<KEY>_URL` / `<KEY>_MODEL` injected as env vars. _(when: compose)_
- **COMPOSE-027** — Use `post_start` / `pre_stop` lifecycle hooks (Compose ≥2.30) for privileged (`user: root` / `privileged`) setup/teardown without weakening the service; `post_start` has no ordering guarantee vs the entrypoint, so pre-start work belongs in `pre_start` (COMPOSE-012). _(when: compose)_
- **COMPOSE-028** — Treat remote compose sources (`include: oci://`, `extends`, `-f oci://`) as code: pin by `@sha256:` digest, review the fully resolved `docker compose config`, audit the transitive chain, host on a registry you control — and require Compose ≥2.40.2 (or v5) for CVE-2025-62725. _(when: compose)_ _(requires compose>=2.40.2)_
- **COMPOSE-029** — Set `init: true` on services whose image runs the app as PID 1 without an init — signals get forwarded and zombies reaped; doesn't replace DOCKER-006 for images you build. _(when: compose)_
- **COMPOSE-042** — Raise `stop_grace_period` on databases, queue consumers and workers that flush on SIGTERM; Compose SIGKILLs after 10 s by default. _(when: compose)_
- **COMPOSE-043** — Gate tests on `docker compose up -d --wait --wait-timeout N`, not `sleep`; it fails the job on an unhealthy or timed-out service, but only as well as the services' healthchecks. _(when: compose)_
- **COMPOSE-030** — Gate CI on `docker compose config --quiet` over the deploy's exact `-f` files and env — catches schema typos, undefined services and unset `${VAR:?}`, not bad values or host state. _(when: compose)_

## Rules — Buildx & cache backends

See [`references/buildx.md`](./references/buildx.md). Pairs with the
BuildKit-side rules under "Dockerfile authoring" (DOCKER-009, 017)
and "Security & build" (SEC-002, 004, 006).

- **BUILDX-001** — Pick a cache backend per scenario: `gha` for GitHub Actions, `registry` for portable CI, `inline` for simplest-but-limited, `local` for single-machine. A `type=local` dir that persists between runs needs `--cache-to ...,reset=true` (Buildx ≥0.35) or it grows on every export. _(when: cache-export)_
- **BUILDX-002** — Cache reuse requires **both** `--cache-from` and `--cache-to`. Specify `--cache-from` multiple times (branch + main fallback). Use `mode=max` for multi-stage builds. Give every cache export its own location: a registry cache `ref` distinct from the pushed image, one per branch, and a `type=gha` `scope=` per image. `image-manifest=true` is the default since BuildKit v0.21. _(when: cache-export)_
- **BUILDX-003** — Choose `--load` (single-arch, into local daemon), `--push` (registry, multi-arch OK), or `--output type=...` (OCI archive, local dir). Without one of these, multi-arch builds run and **discard** the result. _(when: ci-build)_
- **BUILDX-004** — Use `docker buildx bake` for multi-target / declarative builds — replaces long CLI commands, reads `compose.yaml` directly, builds all targets in parallel. _(when: dockerfile)_
- **BUILDX-005** — The default `docker` driver exports caches and builds multi-platform images only with the containerd image store, and never exports tarballs. Switch to `docker-container` (or `kubernetes`) for full BuildKit features. `setup-buildx-action` does this for you in CI. _(when: ci-build)_
- **BUILDX-006** — Avoid QEMU emulation for non-trivial multi-arch builds. For compiled languages, cross-compile first: put the build stage on `FROM --platform=$BUILDPLATFORM` and pass `TARGETOS`/`TARGETARCH` to the compiler. Use native nodes per architecture (a multi-node builder, or separate CI jobs + `imagetools create`) for builds that can't cross-compile. _(when: multi-platform)_
- **BUILDX-007** — Use `docker buildx debug build` (still experimental) — or `docker buildx dap build` (out of experimental since buildx v0.33.0) for editor integration — for interactive step-through of failing builds; replaces the `RUN sleep 999` + `docker exec` hack. _(when: dockerfile)_ _(requires buildx>=0.12 (preview))_
- **BUILDX-008** — The buildx CLI attaches min-mode provenance by default, which already makes the push an index. `build-push-action` uses `mode=max` (it records build-arg values) in public repos. A registry that can't store an index needs `--provenance=false` / `BUILDX_NO_DEFAULT_ATTESTATIONS=1`, not `mode=min`. One that rejects OCI-artifact attestations (BuildKit ≥0.32) needs `oci-artifact=false`. On the classic image store, attestations fail with the `docker` driver and on `--load`. SBOMs are opt-in, and they scan only the final stage unless a stage declares `ARG BUILDKIT_SBOM_SCAN_STAGE=true`. _(when: attestations)_
- **BUILDX-009** — Use `bake` matrix targets + composable HCL attributes for multi-variant builds. _(when: dockerfile)_
- **BUILDX-010** — Pin the Docker GitHub Actions (`setup-buildx-action@v4`, `build-push-action@v7`, `bake-action@v7`) by commit SHA. The SHA does not pin the toolchain, so also pin Buildx (`version:`) and BuildKit (`driver-opts: image=moby/buildkit:<tag>`) when the build depends on a minimum feature version. _(when: ci-build)_
- **BUILDX-011** — Gate build inputs (digest-pinned images, approved sources) with a `Dockerfile.rego` build policy; in CI load it with `--policy reset=true,filename=Dockerfile.rego` so a missing policy fails (`strict=true` didn't, live). _(when: dockerfile)_ _(requires buildx>=0.31 (preview), buildkit>=0.27)_
- **BUILDX-012** — In workflows with read-only Actions cache access (`issue_comment`, `pull_request_target`, `pull_request` `types: [closed]`), keep `cache-from: type=gha`, omit `cache-to`, and fill the cache from a default-branch `push` workflow. Don't mask `failed to reserve cache` with `ignore-error=true`. _(when: ci-build)_
- **BUILDX-013** — `docker/build-push-action` builds from the Git context of the triggering ref by default and ignores files that earlier steps generated. Set `context: .` after checkout when the build needs them. _(when: ci-build)_
- **BUILDX-014** — On `pull_request`, build but don't log in or push: gate `docker/login-action` with `if: github.event_name != 'pull_request'` and set `push: ${{ github.event_name != 'pull_request' }}`. _(when: ci-build)_
- **BUILDX-015** — Copy or promote multi-platform images between registries with `docker buildx imagetools create --tag <dst> <src>` (whole index, all platforms + attestations), not `docker pull` + `tag` + `push`, which carries only the host platform. _(when: multi-platform)_
- **BUILDX-016** — Use named build contexts (`--build-context common=libs/common` or Compose `additional_contexts`) to pull sibling monorepo dirs without widening `.` to the whole repo root. _(when: dockerfile)_

## Rules — Security & build

See [`references/security-build.md`](./references/security-build.md).

- **SEC-001** — Always have a `.dockerignore`. At minimum: `.git`, `node_modules`, `__pycache__`, `.venv`, `.env*`, `dist/`, build artifacts. _(when: dockerfile)_
- **SEC-002** — Don't disable BuildKit (`DOCKER_BUILDKIT=0`) in CI or build scripts; the legacy builder is deprecated and breaks modern Dockerfile syntax (pair with DOCKER-027). _(when: dockerfile)_
- **SEC-004** — Build multi-platform with `buildx` only when needed; single-platform is cheaper. _(when: dockerfile)_
- **SEC-006** — Use BuildKit secret mounts for build-time credentials (`env=` exposes one as a variable, Dockerfile ≥1.10; `required=true` fails the step when the secret is missing instead of running with it empty; file mounts are `0400` root-owned, so set `uid=` after a non-root `USER`; compose grants a build secret only under `build.secrets`); never `ARG` them — build args persist in image history and provenance. _(when: build-secrets)_
- **SEC-008** — Combine related `RUN` steps (install + cleanup in one layer), not unrelated ones; layer count itself isn't the goal. _(when: dockerfile)_
- **SEC-009** — Use Compose's `secrets:` block (mounted as files under `/run/secrets/`) instead of `environment:` for any sensitive value — env vars leak via `docker inspect`, `/proc/<pid>/environ`, and logs. `file:` secrets are world-readable `0444` bind mounts; `uid`/`gid`/`mode` are ignored for them. _(when: compose)_
- **SEC-010** — Image references with `@sha256:` digest must be fully literal; don't templatize the digest in Jinja/copier (template drift makes the version+digest pair inconsistent) and don't split version + digest across separate variables. A template's version choices are each a complete literal `image:tag@sha256` string kept current by Renovate.
- **SEC-012** — Never `COPY .env` / `COPY *.env` into images; it picks up `.env` only when `.dockerignore` misses it, and then bakes secrets into a layer permanently. _(when: dockerfile)_
- **SEC-013** — `.git/` must be in `.dockerignore` and never `COPY`'d (or `ADD --keep-git-dir=true`'d) into the final image — leaks full repo history, rotated secrets, internal codenames. _(when: dockerfile)_
- **SEC-014** — Flag `ARG`/`ENV` names matching `*SECRET*` / `*TOKEN*` / `*PASSWORD*` / `*KEY*` / `*CREDENTIAL*` — values get baked into image metadata visible via `docker history` / `docker inspect`. _(when: dockerfile)_
- **SEC-028** — Don't declare the predefined proxy `ARG`s (`HTTP_PROXY`, `HTTPS_PROXY`, `NO_PROXY`, ...) in a Dockerfile — `--build-arg` alone works and stays out of `docker history` and the cache key; declaring one writes the proxy URL (often with credentials) into history. _(when: dockerfile)_
- **SEC-015** — `.dockerignore` must be *comprehensive*, not just present; check coverage against a baseline (VCS, secrets, per-ecosystem build dirs, tool caches, editor/OS, Docker meta), and audit any `<name>.Dockerfile.dockerignore` too — it replaces the root file. _(when: dockerfile)_
- **SEC-016** — Broad `COPY . .` is only safe when `.dockerignore` passes SEC-015; without comprehensive ignores, prefer narrow per-subtree copies. _(when: dockerfile)_
- **SEC-017** — Prefer `COPY` over `ADD`; flag only un-checksummed `ADD <url>` (silent supply chain) and implicit local tar auto-extract. `ADD --checksum=` is the recommended remote fetch; pin a remote Git build context with `?tag=…&checksum=<sha>`, and authenticate downloads with `HTTP_AUTH_TOKEN_<host>` secrets, never a token in the URL. _(when: dockerfile)_
- **SEC-019** — `.env` files must be in `.gitignore` (not only `.dockerignore`) *and* must not already be git-tracked — `git rm --cached` is required to actually untrack a previously-committed `.env`.
- **SEC-020** — Use `RUN --mount=type=ssh` (or `ADD git@...`) + `docker buildx build --ssh default` for SSH-authenticated git/dep access during builds, or a host-scoped `GIT_AUTH_TOKEN.<host>` secret for HTTPS (`GIT_AUTH_HEADER.<host>` for hosts that don't take `x-access-token` Basic auth); never `COPY id_rsa` or `ARG SSH_PRIVATE_KEY`. _(when: build-secrets)_
- **SEC-029** — Don't grant builds privileged entitlements — flag `RUN --security=insecure` (equivalent to `--privileged`), `RUN --network=host`, `--allow`/`--allow-insecure-entitlement`, and compose `build.entitlements` / `build.privileged`. _(when: dockerfile)_
- **SEC-021** — Pin third-party scanner/tool images by digest and CI Actions by commit SHA — floating tags get hijacked (Trivy supply-chain compromise, CVE-2026-33634). _(when: ci-build)_
- **SEC-022** — Sign images with keyless cosign and verify with explicit `--certificate-identity` + `--certificate-oidc-issuer` (Docker Content Trust was removed in Engine 29; its Notary v1 service shuts down 2026-12-08); verify third-party bases against the publisher's identity before adopting a new digest pin. _(when: ci-build)_
- **SEC-023** — Prefer a hardened/minimal verified base (Docker Hardened Images — Apache-2.0, distroless runtime variants — Chainguard, distroless) for production runtimes. _(when: dockerfile)_
- **SEC-024** — Run the daemon rootless (or with userns-remap, enabled on a fresh install — it hides existing objects and blocks `--privileged` / host namespaces without `--userns=host`) on hosts that run untrusted workloads; neither replaces DOCKER-005. _(when: docker-host)_
- **SEC-030** — Don't strip default confinement from containers: no `privileged: true`, `seccomp=unconfined`, `apparmor=unconfined` or `label=disable` on compose services or `docker run` (dev containers: DEVC-017).
- **SEC-031** — Run production containers with `read_only: true` (`--read-only`) plus a `tmpfs:` per writable path; a writable rootfs lets a compromised process drop tools and edit the app, but services that write at startup (nginx cache dirs) fail until each path is mounted.
- **SEC-027** — Scan the built image in CI and fail on severity (`trivy image --exit-code 1 --severity CRITICAL,HIGH --ignore-unfixed <digest>`); Trivy exits 0 on findings by default. _(when: ci-build)_

## Rules — Python + uv

See [`references/uv-python.md`](./references/uv-python.md). Apply alongside
the general Dockerfile rules above (especially DOCKER-001, 002, 003, 009,
and SEC-010, SEC-015).

- **UV-001** — Install `uv` via `COPY --from=ghcr.io/astral-sh/uv:VERSION@sha256:DIGEST /uv /uvx /bin/`. Pin the literal version+digest pair (SEC-010) and verify it with `gh attestation verify`; the uv image is distroless, so the copy carries no extra weight. _(when: uv)_
- **UV-002** — Two-pass sync: bind-mount manifests + `uv sync --locked --no-install-project` first; then copy source + `uv sync --locked`. Dependency layer caches independently from source edits. Declare `ARG TARGETARCH` in the stage before using it in a cache `id=`. _(when: uv)_
- **UV-003** — Set `ENV UV_LINK_MODE=copy` whenever a BuildKit cache mount is used — silences the cross-filesystem link warning (the default is `clone` on macOS/Linux, `hardlink` on Windows) that fires on every install otherwise. _(when: uv)_
- **UV-004** — Set `ENV UV_COMPILE_BYTECODE=1` (or pass `--compile-bytecode`) for production images; trades a bit of build time for noticeably faster cold starts. _(when: uv)_
- **UV-005** — `--locked` asserts the lockfile is up to date with `pyproject.toml`; `--frozen` skips that check. Default to `--locked` everywhere; use `--frozen` only in workspace pass-1 where members aren't yet present. _(when: uv)_
- **UV-006** — For minimal final images, use the copy-from-builder pattern: install with `--no-editable` in a builder stage, then `COPY --from=builder /app/.venv /app/.venv` into a clean final stage — source doesn't ship. Single stage: mount uv per `RUN` (`--mount=from=ghcr.io/astral-sh/uv:…,source=/uv,target=/bin/uv`) so the binary never ships. _(when: uv)_
- **UV-007** — Set `UV_PYTHON_DOWNLOADS=0` (use the base image's Python, don't download another) and optionally `UV_PROJECT_ENVIRONMENT` pointed at the system prefix (install into system Python, skip the `.venv` indirection) for system-Python builds. _(when: uv)_
- **UV-008** — Workspace pattern: pass 1 uses `uv sync --frozen --no-install-workspace` (members not yet copied), pass 2 uses `uv sync --locked` after the source is in place. _(when: uv)_
- **UV-009** — Point `UV_TOOL_BIN_DIR` at the system bin dir when installing CLI tools via `uv tool install` on bases other than uv's derived images (those already set it), so the binaries land on `PATH` instead of uv's default executable dir (`$HOME/.local/bin`). _(when: uv)_
- **UV-010** — Set production builder `UV_*` env vars once (`UV_LINK_MODE=copy`, `UV_COMPILE_BYTECODE=1`, `UV_PYTHON_DOWNLOADS=0`, `UV_NO_MANAGED_PYTHON=1`, `UV_LOCKED=1`, `UV_NO_DEV=1`, `UV_NO_EDITABLE=1`, `UV_NO_INSTALL_*`) instead of repeating flags across the two-pass sync. _(when: uv)_ _(requires uv>=0.11.20)_
- **UV-011** — Migrate off the removed `bookworm` uv base tags to `trixie` (uv 0.10.0 dropped `bookworm`/`bookworm-slim`). _(when: uv)_
- **UV-012** — When bind-mounting a uv project for development (`-v .:/app`, compose `- .:/app`), add an anonymous volume `/app/.venv` after it so the image-built venv isn't hidden by the host's; after a rebuild run `docker compose up -V`. Prefer `develop.watch` with `ignore: .venv/` (COMPOSE-015); dev containers use DEVC-014. _(when: uv)_
- **UV-013** — Never run `uv run` as production PID 1; put `/app/.venv/bin` on `PATH`, set `PYTHONUNBUFFERED=1` and `PYTHONDONTWRITEBYTECODE=1` at runtime (after build-time `UV_COMPILE_BYTECODE=1`), and invoke the app directly behind `tini`. _(when: uv)_
- **UV-014** — Share a single pinned `FROM ... AS base` stage across Python builder and runtime so copied `.venv` interpreter symlinks cannot drift across versions. _(when: uv)_
- **UV-015** — Legacy plain `pip` builds (strongly prefer migrating to `uv`): use an isolated venv on `PATH`, `PIP_DISABLE_PIP_VERSION_CHECK=1`, two-pass bind-mounted `requirements.txt` (`--require-hashes`) → `pip install --no-deps .` + `compileall`, and never set `PIP_NO_CACHE_DIR=1` alongside a pip BuildKit cache mount. _(when: python-pip)_

## Rules — Go in containers

See [`references/go.md`](./references/go.md). Apply alongside the general
Dockerfile rules (DOCKER-001, 002, 005, 009, 016, 017, 035, 040, BUILDX-006).

- **GOC-001** — Cross-compile Go natively via `FROM --platform=$BUILDPLATFORM golang:...` + `ARG TARGETOS TARGETARCH` + `CGO_ENABLED=0 GOOS=$TARGETOS GOARCH=$TARGETARCH` (never QEMU emulation). _(when: go)_
- **GOC-002** — Two-pass Go build with dual BuildKit cache mounts: bind-mount `go.mod`/`go.sum` for `go mod download` (`/go/pkg/mod`, arch-independent), then compile with `/root/.cache/go-build` scoped by `${TARGETOS}-${TARGETARCH}` (omit `--network=none` unless modules are vendored or in a layer, DOCKER-009). _(when: go)_
- **GOC-003** — Strip static Go binaries with `-trimpath -ldflags="-s -w"` for smaller, reproducible images. _(when: go)_
- **GOC-004** — Ship static Go binaries on `gcr.io/distroless/static-debian13:nonroot` by default (or `scratch` with CA certs, tzdata, and numeric `USER 65532:65532`) and use a self-contained `-healthcheck` binary flag. _(when: go)_
- **GOC-005** — On Go ≥ 1.25, rely on native container-aware `GOMAXPROCS` (do not hardcode `ENV GOMAXPROCS`; drop `automaxprocs`) and set `GOMEMLIMIT` at deploy time (~70–80% of container memory limit). _(when: go)_ _(requires go>=1.25)_
- **GOC-006** — Fetch private Go modules via `GOPRIVATE` + BuildKit secret or `--mount=type=ssh` (with pinned `known_hosts`), never `ARG` tokens or copied `.netrc`. _(when: go)_

## Rules — Node.js, TypeScript, Bun & React

See [`references/node-js.md`](./references/node-js.md). Apply alongside the
general Dockerfile rules (DOCKER-001, 002, 005, 006, 009, 016, 017, 040, 043,
045, 046).

- **NODE-001** — Use parallel multi-stage builds for Node/TS (`build` + `deps-prod` → `final`) with `npm ci --omit=dev` (never `npm install` or deprecated `--only=production`), bind-mounted manifests, and `/root/.npm` cache mount with default `sharing=shared`. _(when: node-js)_
- **NODE-002** — Set `ENV NODE_ENV=production` in the final runtime stage only; setting it in `base` or `builder` silently skips `devDependencies` during install. _(when: node-js)_
- **NODE-003** — Never run `npm`/`pnpm`/`yarn`/`bun run` as production PID 1; run `node dist/index.js` directly behind `tini` (or `bun dist/index.js`) with a zero-dependency `fetch()` `HEALTHCHECK`. _(when: node-js)_
- **NODE-004** — `pnpm` in Docker: Node.js 25+ removed Corepack — install a pinned `pnpm` in `builder` only with `PNPM_HOME="/pnpm"` on `PATH` and both `pnpm_config_store_dir` (≥11) and `npm_config_store_dir` (≤10) matching `/pnpm/store`; use `pnpm deploy --prod` (`--legacy` or `inject-workspace-packages=true` on v10+) for monorepos, or `pnpm fetch` + `--offline` without cache mounts. _(when: node-js)_
- **NODE-005** — Bun in Docker: use `oven/bun:<ver>-slim` (or `-distroless`), `--mount=type=cache,target=/root/.bun/install/cache` (`--frozen-lockfile`, text `bun.lock`), bundled `bun build --target bun` without dead `node_modules` (or `--packages=external` + `deps-prod`), and glibc-matching `distroless/base-debian13:nonroot` for Debian-compiled `bun build --compile` binaries (`bun-linux-x64-musl`/`bun-linux-arm64-musl` for Alpine). _(when: node-js)_
- **NODE-006** — Serve React/Vite static SPAs from `nginxinc/nginx-unprivileged` (UID 101, port 8080, inherits `SIGQUIT` and `/tmp` paths for `--read-only`, SPA `try_files`, `/assets/` `immutable` + `index.html` `no-cache`, `/__healthz`), never a Node runtime; never put secrets in `VITE_*`/`NEXT_PUBLIC_*` build `ARG`s. _(when: node-js)_
- **NODE-007** — Next.js SSR: enable `output: "standalone"`, copy only `public/`, `.next/standalone`, and `.next/static` with `--chown` into a non-root `runner`, set `HOSTNAME="0.0.0.0"` + `NEXT_TELEMETRY_DISABLED=1`, and run `node server.js`. _(when: node-js)_
- **NODE-008** — Match builder and runtime OS/libc/OpenSSL major (`-trixie-slim` ↔ `-trixie-slim`) for native Node addons (`sharp`, `better-sqlite3`) and Prisma ≤6 (`binaryTargets = ["native", "debian-openssl-3.0.x"]` + runtime `openssl`; Prisma 7's default client has no native query engine). _(when: node-js)_
- **NODE-009** — Authenticate private npm/pnpm/Bun registries via `--mount=type=secret,id=npmrc,target=/root/.npmrc,required=true` (or `env=NPM_TOKEN`), never `COPY .npmrc` or `ARG NPM_TOKEN`. _(when: node-js)_

## Rules — Rust in containers

See [`references/rust.md`](./references/rust.md). Apply alongside the general
Dockerfile rules (DOCKER-001, 002, 005, 009, 016, 017, 040).

- **RUST-001** — Use `cargo-chef` (pinned `lukemathwalker/cargo-chef` base) to cache Rust dependencies (`prepare` → `cook`) separately from source edits. _(when: rust)_
- **RUST-002** — Cache-mount Cargo's registry and git directories (`$CARGO_HOME/registry` and `$CARGO_HOME/git`); when also mounting `/app/target` (persistent builders), share the identical mount across `cook` and `build` and copy the binary out inside the same `RUN`; on ephemeral CI with `type=gha,mode=max`, omit the `/app/target` cache mount so `cargo chef cook` persists as a Docker layer. _(when: rust)_
- **RUST-003** — Always pass `--locked` to `cargo build --release --locked` and strip release binaries (`strip = true` in `[profile.release]`). _(when: rust)_
- **RUST-004** — Run default glibc Rust binaries on `gcr.io/distroless/cc-debian13:nonroot` (never `distroless/static`/`scratch`); pair static `musl` builds with `mimalloc` or `tikv-jemallocator`. _(when: rust)_
- **RUST-005** — Use a self-contained `--healthcheck` binary flag on distroless/scratch Rust services instead of installing `curl` or a shell. _(when: rust)_
- **RUST-006** — Authenticate private Cargo registries and git crates via `--mount=type=secret` or `--mount=type=ssh`, never `ARG` or copied `.cargo/credentials.toml`. _(when: rust)_

## Reference Dockerfile examples

Complete, rule-annotated, `docker buildx build --check`-verified standalone
templates live in [`examples/README.md`](./examples/README.md):

- [`.dockerignore`](./examples/.dockerignore) — annotated denylist baseline (allowlist pattern in `examples/README.md`).
- [`python-uv.Dockerfile`](./examples/python-uv.Dockerfile) — Python + `uv` (recommended Python default).
- [`python-uv-native.Dockerfile`](./examples/python-uv-native.Dockerfile) — Python + `uv` with full-image builder, `apt` `docker-clean` + locked cache mounts, and `-dev` vs runtime `.so` split.
- [`python-pip.Dockerfile`](./examples/python-pip.Dockerfile) — legacy plain Python + `pip` fallback (strongly recommends migrating to `uv`).
- [`go.Dockerfile`](./examples/go.Dockerfile) — Go zero-QEMU `BUILDPLATFORM` cross-compile → `distroless/static-debian13:nonroot`.
- [`node-ts-npm.Dockerfile`](./examples/node-ts-npm.Dockerfile) — Node.js + TypeScript (`npm`) parallel `build` + `deps-prod` → `node:24-trixie-slim`.
- [`bun-ts.Dockerfile`](./examples/bun-ts.Dockerfile) — Bun + TypeScript parallel stages → `oven/bun:1-slim`.
- [`react-spa-nginx.Dockerfile`](./examples/react-spa-nginx.Dockerfile) — React/Vite SPA → `nginxinc/nginx-unprivileged:1.29-alpine` (`STOPSIGNAL SIGQUIT`, `--read-only` ready).
- [`rust.Dockerfile`](./examples/rust.Dockerfile) — Rust `cargo-chef` + cache mounts → `gcr.io/distroless/cc-debian13:nonroot`.
- [`polyglot-python-react.Dockerfile`](./examples/polyglot-python-react.Dockerfile) — parallel BuildKit DAG: React/Vite + Python/`uv`.
- [`polyglot-go-react.Dockerfile`](./examples/polyglot-go-react.Dockerfile) — parallel BuildKit DAG: React/Vite + Go → `distroless/static-debian13:nonroot`.
- [`cli-tools.Dockerfile`](./examples/cli-tools.Dockerfile) — multi-target `dev`/`prod` + `uv tool install`, pinned OCI CLI copy, and ephemeral `--mount=from=`.

## Reference file structure

Every rule in every `references/` file follows the same shape:

- **What** — the rule, restated precisely.
- **Why** — a concrete failure mode if you violate it (real footgun, not theory).
- **How** — a minimal correct snippet.
- **When NOT to apply** — exceptions and tradeoffs.

When citing a rule in a response or PR, give the rule ID and a one-line
summary; expand only if the user asks for the rationale.
