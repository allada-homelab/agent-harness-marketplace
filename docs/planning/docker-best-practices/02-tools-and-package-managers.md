# Part 2: Tools, Package Managers & Build Mechanics

Exhaustive tiering of package managers, BuildKit mechanics, CLI tool installation patterns, and ecosystem utilities.

---

## Tier 1 — Core Toolchains & Mechanics (Recommended: INCLUDE — dedicated rules + examples)

### 1. `uv` (Python Package & Tool Manager)
- **Recommendation:** **Include** (synthesize existing `UV-001`–`UV-012` into full examples + check for any gaps against latest uv docs).
- **Why:** Fast becoming the standard Python container build tool, with very specific conventions that break silently if misapplied (missing `UV_LINK_MODE=copy`, missing `UV_TOOL_BIN_DIR`, forgetting `--no-editable`, using `--frozen` instead of `--locked`, or using `uv run` as prod PID 1).
- **Cache path:** `/root/.cache/uv` (or custom `UV_CACHE_DIR` with `uid=`/`gid=` when non-root).
- **Install method:** `COPY --from=ghcr.io/astral-sh/uv:<ver>@sha256:<digest> /uv /uvx /bin/` (or per-`RUN --mount=from=...` for single-stage).

### 2. `apt` / `apt-get` (Debian & Ubuntu System Packages)
- **Recommendation:** **Include** (update/clarify existing `DOCKER-018/019/020/037` + demonstrate both modes in `python-uv-native.Dockerfile`).
- **Why:** The #1 source of bloated layers and silently broken BuildKit caches. Must draw a bright line between the two valid modes:
  - **Mode A — With BuildKit cache mount** (fast repeat builds):
    ```dockerfile
    RUN rm -f /etc/apt/apt.conf.d/docker-clean \
     && echo 'Binary::apt::APT::Keep-Downloaded-Packages "true";' > /etc/apt/apt.conf.d/keep-cache
    RUN --mount=type=cache,id=apt-cache-${TARGETARCH:-amd64},target=/var/cache/apt,sharing=locked \
        --mount=type=cache,id=apt-lib-${TARGETARCH:-amd64},target=/var/lib/apt,sharing=locked \
        DEBIAN_FRONTEND=noninteractive apt-get update \
     && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
          build-essential libpq-dev
    ```
    *(Note: do NOT `rm -rf /var/lib/apt/lists/*` inside Mode A — it wipes the mounted cache!)*
  - **Mode B — Without cache mount** (simple / ephemeral runners):
    Single `RUN` with `DEBIAN_FRONTEND=noninteractive apt-get update && apt-get install -y --no-install-recommends ... && rm -rf /var/lib/apt/lists/*`.
  - **Also:** always use `apt-get` (stable scripting CLI), never `apt`; keep `-dev` headers and compilers strictly in `builder`, install only runtime `.so` packages in `final`.

### 3. `npm`, `pnpm`, and `bun` (JS/TS Package Managers)
- **Recommendation:** **Include all three** (`npm` & `bun` as standalone examples; `pnpm` either as its own example or full section in `references/node-js.md`).
- **Why:** Each has different cache mount paths, lockfile flags, and production-pruning mechanics:
  - **`npm`**: `--mount=type=cache,target=/root/.npm` + `npm ci` (builder) and `npm ci --omit=dev` (prod stage). Never `npm install` in Docker.
  - **`pnpm`**: pin via `corepack` (`corepack enable` + `packageManager` field) or official binary; set `ENV PNPM_HOME="/pnpm" PATH="$PNPM_HOME:$PATH"`; `--mount=type=cache,target=/pnpm/store`; `pnpm fetch` (lockfile-only pass!) → `pnpm install --frozen-lockfile --offline`; `pnpm deploy --prod` for clean monorepo runtime extraction.
  - **`bun`**: `--mount=type=cache,target=/root/.bun/install/cache` + `bun install --frozen-lockfile --production`.

### 4. Go Toolchain (`go mod` / `go build`)
- **Recommendation:** **Include** (in `references/go.md` + `go.Dockerfile`).
- **Why:** Dual cache mounts (`--mount=type=cache,target=/go/pkg/mod` + `--mount=type=cache,target=/root/.cache/go-build`) + bind-mounted `go.mod`/`go.sum` + `FROM --platform=$BUILDPLATFORM` cross-compilation (`GOOS=$TARGETOS GOARCH=$TARGETARCH`) makes Go builds blazingly fast even for multi-arch.

### 5. Cargo & `cargo-chef` (Rust)
- **Recommendation:** **Include** (in `references/rust.md` + `rust.Dockerfile`).
- **Why:** Cargo cannot install dependencies from `Cargo.toml`/`Cargo.lock` alone without source files. `cargo-chef` solves layer caching cleanly, paired with `--mount=type=cache` on `/usr/local/cargo/registry`, `/usr/local/cargo/git`, and `target/` (copying the final binary *out* of the cache mount inside the same `RUN`).

### 6. BuildKit Mounts (`cache`, `bind`, `secret`, `ssh`, `from`) & Modern `COPY` Flags
- **Recommendation:** **Include universally across every example + add missing general rules (`COPY --chown`, ephemeral `--mount=from=`).**
- **Why:** BuildKit mounts are the core engine behind fast, leak-free modern Dockerfiles:
  - `--mount=type=cache,id=<tool>-${TARGETARCH:-amd64},target=...,sharing=locked` (plus `uid=`/`gid=` after `USER`).
  - `--mount=type=bind,source=...,target=...` for manifests and build-only inputs (`DOCKER-035`).
  - `--mount=type=secret,id=...,env=...,required=true` & `--mount=type=ssh` for private registries/repos (`SEC-006`, `SEC-020`).
  - `--mount=from=<image@sha256:...>,source=...,target=...` for ephemeral build-only tools that never land in any layer.
  - `COPY --link --chown=10001:10001`, `COPY --parents`, `COPY --exclude`.

### 7. Dev / CLI Tool Installation & Multi-Target Images
- **Recommendation:** **Include** (dedicated `cli-tools.Dockerfile`).
- **Why:** Common patterns for developer images, CI toolboxes, and utility containers are rarely documented well:
  - Python CLIs: `ENV UV_TOOL_BIN_DIR=/usr/local/bin UV_TOOL_DIR=/opt/uv-tools` + `uv tool install <pkg>==<ver>` (`UV-009`).
  - Prebuilt static binaries from OCI images: `COPY --from=ghcr.io/...:<ver>@sha256:... /bin/tool /usr/local/bin/tool` (zero curl, zero installer scripts).
  - Verified remote tarballs/binaries: `ADD --checksum=sha256:... https://... /tmp/tool.tar.gz` (`DOCKER-026`, `SEC-017`).
  - Multi-target structure (`base` → `dev` / `test` / `prod`) so one Dockerfile powers local dev, CI, and prod without drift.

---

## Tier 2 — Secondary Package Managers & Runtime Utilities (Recommended: INCLUDE targeted rules/callouts)

### 8. `apk` (Alpine Package Manager)
- **Recommendation:** **Include as a new `DOCKER-*` rule.**
- **Why:** High frequency in audits. Two valid modes (mirroring `apt`):
  - Without cache mount: `RUN apk add --no-cache ca-certificates tzdata` (never `apk update && apk add` without cleaning `/var/cache/apk/*`).
  - With BuildKit cache mount: `RUN --mount=type=cache,id=apk-${TARGETARCH:-amd64},target=/etc/apk/cache apk add ca-certificates` (omit `--no-cache` and do NOT `rm -rf /var/cache/apk/*`!).

### 9. `pip` (Legacy Python)
- **Recommendation:** **Include concise coverage** (rules/section + optional `python-pip.Dockerfile`).
- **Why:** Plenty of legacy repos haven't migrated to `uv`. Proper pattern: create a dedicated venv (`python -m venv /opt/venv`), `--mount=type=cache,target=/root/.cache/pip` (or `--no-cache-dir` without cache mount per `DOCKER-021`), `pip install --require-hashes -r requirements.txt`, copy `/opt/venv` to clean runtime stage. Never run `pip install --upgrade pip` on every build.

### 10. Process Supervision & Privilege Dropping (`tini`, `dumb-init`, `gosu`, `su-exec`)
- **Recommendation:** **Include across examples (already `DOCKER-006` and `DOCKER-038`).**
- **Why:** Demonstrates baking `tini` into slim stages (`ENTRYPOINT ["/usr/bin/tini", "--"]`), copying static `tini` into distroless when the runtime spawns subprocesses, and using `exec gosu` only when an entrypoint genuinely must start as root (e.g., fixing volume ownership) before dropping privileges.

### 11. Unprivileged Web / Static Servers (`nginx-unprivileged`, Caddy)
- **Recommendation:** **Include `nginxinc/nginx-unprivileged` in `react-spa-nginx.Dockerfile` + brief Caddy note.**
- **Why:** `nginx-unprivileged` is the battle-tested standard for static SPAs (UID 101, port 8080, explicit temp dirs for read-only rootfs); Caddy is a clean alternative when automatic compression/simpler `Caddyfile` syntax is preferred.

### 12. Private Registry & Git Authentication Patterns
- **Recommendation:** **Include one clean snippet per language** (in `uv-python.md`, `go.md`, `node-js.md`, `rust.md`, cross-linked to `SEC-006`/`SEC-020`).
- **Why:** Private packages are the #1 reason people accidentally leak tokens via `ARG` or `COPY .npmrc`. Concrete safe patterns:
  - **uv:** `--mount=type=secret,id=uv_index_pass,env=UV_INDEX_PRIVATE_PASSWORD,required=true` (or `netrc` secret file).
  - **npm / pnpm:** `--mount=type=secret,id=npmrc,target=/root/.npmrc,required=true` (or `env=NPM_TOKEN` with `${NPM_TOKEN}` in `.npmrc`).
  - **Go:** `GOPRIVATE=github.com/myorg/*` + `--mount=type=secret,id=GIT_AUTH_TOKEN.github.com` or `--mount=type=ssh`.
  - **Cargo:** `--mount=type=secret,id=cargo_token,env=CARGO_REGISTRIES_PRIVATE_TOKEN,required=true` or `--mount=type=ssh`.

### 13. Native Addons & ORM Engines (Prisma, `sharp`, `better-sqlite3`, `psycopg`, `Pillow`)
- **Recommendation:** **Include targeted rules/callouts in `node-js.md` and `python-uv-native.Dockerfile`.**
- **Why:** Top real-world Docker breakages: Prisma OpenSSL 3 / `binaryTargets` mismatches on Debian Trixie vs Alpine, `sharp`/`better-sqlite3` native `.node` binaries failing when builder and runtime have different libc or Node ABI versions, and Python C-extensions missing runtime `.so` files after multi-stage copy.

### 14. Codegen & Asset Build Tools (`protoc`, `buf`, `sqlc`, `tailwindcss`, `esbuild`)
- **Recommendation:** **Cover via the general `RUN --mount=from=<image>` ephemeral-tool-mount rule.**
- **Why:** One clean pattern covers every build-time-only CLI tool without writing per-tool rules.

---

## Tier 3 — Niche / Alternative Tools (Recommended: BRIEF MENTION or DEFER)

| Tool | Recommendation | Why |
|---|---|---|
| **`dnf` / `microdnf` / `yum` (RHEL / UBI)** | **Brief note in `DOCKER-020` / package-manager section** | `--setopt=install_weak_deps=False` + `dnf clean all` (or `/var/cache/dnf` cache mount) is worth a 5-line reference; rarely needs a full example unless targeting OpenShift/UBI. |
| **`yarn` (Classic v1 & Berry v4)** | **Brief note in `references/node-js.md`** | Mention `/usr/local/share/.cache/yarn` (v1) / `.yarn/cache` (Berry) and `--immutable`; `npm`, `pnpm`, and `bun` cover the vast majority of modern JS/TS projects. |
| **`poetry` / `pdm` / `pipenv`** | **Defer** | `uv` supersedes these in modern Python workflows; `pip` covers legacy fallback. |
| **`conda` / `mamba` / `pixi`** | **Defer to v2 (ML/scientific)** | Separate ecosystem with its own `conda-pack` / `pixi` multi-stage rules. |
| **`mise` / `asdf`** | **Defer (dev-container territory)** | Useful in dev containers, usually unnecessary overhead in production Dockerfiles where the base image pins the runtime. |
| **`zig cc` / `cargo-zigbuild` / `musl-tools`** | **Brief callout in `rust.md` / `go.md`** | Handy when cross-compiling CGO or Rust with C dependencies without QEMU. |
| **`hadolint` / `trivy` / `dive` / `buildx bake`** | **Cross-link existing rules (`DOCKER-029`, `SEC-027`, `BUILDX-*`)** | Already covered in `dockerfile.md`, `security-build.md`, and `buildx.md`; use `docker buildx build --check` to verify our examples. |

---

## Quick Decision Checklist (Part 2)

- [x] `uv` (Tier 1)
- [x] `apt` / `apt-get` dual-mode + `-dev` vs `.so` split (Tier 1)
- [x] `npm`, `pnpm`, `bun` (Tier 1 — want standalone `node-ts-pnpm.Dockerfile` in addition to `npm` & `bun`?)
- [x] Go toolchain + Cargo/`cargo-chef` (Tier 1)
- [x] BuildKit mounts (`cache`/`bind`/`secret`/`ssh`/`from`) + `COPY --chown` (Tier 1)
- [x] Dev/CLI tools (`uv tool install`, `COPY --from`, `ADD --checksum`, multi-target) (Tier 1)
- [x] `apk` Alpine hygiene (Tier 2)
- [ ] `pip` legacy Python (include standalone example, or rules-only?)
- [x] Private registry/git auth snippets per language (Tier 2)
- [x] Prisma / native addon callouts (Tier 2)
- [ ] Any Tier 3 tools you want promoted now?


# My Review
I generally agree with your recommendations, I agree with your quick decision checklist of all of tier 1 + tier 2. For each of these, do research on the absolute proper and optimized way to install everything properly and make use of caches (ex: like the uv two step install of deps), as well as note the common foot-guns
