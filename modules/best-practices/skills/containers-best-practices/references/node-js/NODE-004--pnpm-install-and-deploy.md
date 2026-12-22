---
type: Best-Practice Rule
title: "`pnpm` in Docker: install pinned `pnpm` without relying on Corepack, match store cache env vars, and use `pnpm deploy`"
description: "`pnpm` in Docker: Node.js 25+ removed Corepack — install a pinned `pnpm` in `builder` only with `PNPM_HOME=\"/pnpm\"` on `PATH` and both `pnpm_config_store_dir` (≥11) and `npm_config_store_dir` (≤10) matching `/pnpm/store`; use `pnpm deploy --prod` for monorepos (on pnpm <12.2 also `--legacy` or `injectWorkspacePackages: true` in `pnpm-workspace.yaml`), or `pnpm fetch` + `--offline` (with `pnpm-workspace.yaml` copied first) without cache mounts."
tags: [packaging, caching, dependencies]
x-bp-when: node-js
generated: {by: "process:rules-sweep", at: "2026-12-21T14:54:14.855457Z"}
verified:
  - {by: "process:defect-fix", at: "2026-12-21T04:34:04.720542Z", x-bp-against: "pnpm 12.30.1 docs (deploy.md); npm latest 12.30.1"}
  - {by: "process:rules-sweep", at: "2026-12-21T14:54:14.855457Z", x-bp-against: "pnpm.io@c5a55df (docs read; pnpm behavior observed in sweep, not re-run); Docker Engine 29.9.0, Buildx v0.38.0, Compose v5.6.0"}
sources:
  - {id: "pnpm-deploy", resource: "https://pnpm.io/cli/deploy"}
---

**What.** Do not rely on `RUN corepack enable` (Node.js 25+ removed Corepack).
In the `builder` stage only, set `ENV PNPM_HOME="/pnpm" PATH="/pnpm:$PATH"`,
pin the store path with **both** `pnpm_config_store_dir="/pnpm/store"` (pnpm ≥11)
and `npm_config_store_dir="/pnpm/store"` (pnpm ≤10), install a pinned
`pnpm@<ver>` via `npm install -g`, mount
`--mount=type=cache,id=pnpm-${TARGETARCH:-amd64},target=/pnpm/store,sharing=locked`,
and run `pnpm install --frozen-lockfile`. For monorepos, extract a clean
production tree with `pnpm deploy --filter=<app> --prod /prod/app` (before pnpm
v12.2.0, either set `injectWorkspacePackages: true` in `pnpm-workspace.yaml` or
pass `--legacy`) and use `COPY --parents packages/*/package.json ./` (DOCKER-031).
Never ship `pnpm` in the final stage.

**Why.** Four common failures:
1. `RUN corepack enable` fails outright on `node:25+`.
2. Mounting `target=/pnpm/store` without matching the store env var causes pnpm to write to `/root/.local/share/pnpm/store`, silently bypassing the cache mount — and pnpm 11+/12+ ignores `npm_config_store_dir`, requiring `pnpm_config_store_dir` instead!
3. Before pnpm v12.2.0 (v10–v12.1), `pnpm deploy` fails with `ERR_PNPM_DEPLOY_NONINJECTED_WORKSPACE` unless `injectWorkspacePackages: true` is set or `--legacy` is passed. Since v12.2.0 it no longer requires `injectWorkspacePackages`; `--legacy` (or `forceLegacyDeploy: true`) still selects the older implementation.
4. Copying a monorepo's root `node_modules` drags workspace symlinks and unrelated packages into production; `pnpm deploy --prod` produces a self-contained runtime directory.

**How.**

```dockerfile
# syntax=docker/dockerfile:1
FROM node:24-trixie-slim@sha256:4d00acb4bcc42c454c4eb801526f7ad7f772ea3bd4fd168c5cc2e384abcbb9d4 AS base
WORKDIR /app

FROM base AS build
ARG TARGETARCH
# Set both pnpm_config_store_dir (pnpm >=11) and npm_config_store_dir (pnpm <=10)
ENV PNPM_HOME="/pnpm" \
    PATH="/pnpm:$PATH" \
    pnpm_config_store_dir="/pnpm/store" \
    npm_config_store_dir="/pnpm/store"

RUN --mount=type=cache,id=npm-${TARGETARCH:-amd64},target=/root/.npm \
    npm install -g pnpm@12.30.1

COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
COPY --parents packages/*/package.json ./
RUN --mount=type=cache,id=pnpm-${TARGETARCH:-amd64},target=/pnpm/store,sharing=locked \
    pnpm install --frozen-lockfile

COPY packages/ ./packages/
RUN pnpm --filter=@org/api build \
 && pnpm deploy --filter=@org/api --prod /prod/api

FROM base AS final
ENV NODE_ENV=production
RUN DEBIAN_FRONTEND=noninteractive apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends tini \
 && rm -rf /var/lib/apt/lists/*
RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin app
COPY --from=build --link --chown=10001:10001 /prod/api /app
USER 10001:10001
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["node", "dist/index.js"]
```

*(On pnpm <12.2, add `--legacy` to `pnpm deploy` unless `pnpm-workspace.yaml` sets
`injectWorkspacePackages: true`, plus `syncInjectedDepsAfterScripts: [build]` when
workspace packages build before deploy. Observed in the sweep on pnpm 12.1.0: the
setting in `.npmrc` still failed with `ERR_PNPM_DEPLOY_NONINJECTED_WORKSPACE`; in
`pnpm-workspace.yaml` the deploy succeeded.)*

Keep the pnpm store cache scoped to mutually trusted builds.

Source: https://github.com/pnpm/pnpm.io/blob/c5a55df1900e40db69d377efa85826c23915f2a7/docs/docker.md#L7-L13

> If you use BuildKit cache mounts, keep the pnpm store cache scoped to mutually trusted builds. A store cache that can be written by an untrusted build should not be reused by trusted builds.

When one persistent builder (self-hosted runner, `driver: remote`, Kubernetes
driver) serves both, give untrusted builds a distinct cache `id=` or a separate
builder. Ephemeral hosted runners do not keep cache mounts between jobs
(inferred, not verified).

With `ghcr.io/pnpm/pnpm` and `pnpm runtime set node 24 -g`, mount the cache
somewhere else, such as `/var/cache/pnpm` with `pnpm install --store-dir
/var/cache/pnpm`; the `/pnpm/store` mount above is for npm-installed pnpm on a
`node` base.

Source: https://github.com/pnpm/pnpm.io/blob/c5a55df1900e40db69d377efa85826c23915f2a7/docs/docker.md#L105-L112

> Mounting
> a cache over `/pnpm/store` hides the managed runtime for the duration of the
> `RUN` instruction.

Observed in the sweep on `ghcr.io/pnpm/pnpm:12`: with the mount over
`/pnpm/store`, `node --version` failed `failed to exec ... .pnpm-tools/node/bin/node: No such file or directory`
(exit 127); without it, `v24`. Separately, a project that pins a runtime
(`devEngines.runtime`, a `node@runtime:` dependency) or a pnpm tool links
`node_modules` into the global virtual store, so a final stage that copies only
`node_modules` must also ship that store at the path pnpm installed it to, or not
pin the runtime (docs-backed; not run).

When BuildKit cache mounts are unavailable (e.g., layer-cache-only CI), use
two stages. Build: `COPY pnpm-lock.yaml pnpm-workspace.yaml ./` (plus `COPY patches
patches` and any file `include` names) → `RUN pnpm fetch` → `COPY . .` →
`RUN pnpm install --offline --frozen-lockfile` → build. Prod deps: the same
copies → `RUN pnpm fetch --prod` → `COPY . .` →
`RUN pnpm install --offline --frozen-lockfile --prod`. The final stage copies only
the prod `node_modules` and the build output.

Copy `pnpm-workspace.yaml` before `fetch`: omitting it changes resolution or
fails the frozen install.

Source: https://github.com/pnpm/pnpm.io/blob/c5a55df1900e40db69d377efa85826c23915f2a7/docs/docker.md#L77-L80

> Omitting it can change how dependencies are installed or make a frozen
> install fail.

Observed in the sweep: without the file, the offline frozen install failed
`ERR_PNPM_LOCKFILE_CONFIG_MISMATCH` (`overrides` differed from the lockfile);
with it, the build succeeded. The `patches` and `include` cases are docs-backed,
not run.

**When NOT to apply.** Projects using `npm` (NODE-001) or `bun` (NODE-005). For
Yarn projects, use `/usr/local/share/.cache/yarn` (v1) or `.yarn/cache` (Berry)
with `yarn install --immutable`.
