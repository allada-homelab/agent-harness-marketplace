---
type: gotcha
title: docker buildx build --check does not build examples
description: "docker buildx build --check passes Dockerfiles that never build: it only lints. Verify container examples in an isolated builder against a fixture, because a pass proves nothing about a build."
tags: [testing, skills]
generated: {by: okf-wiki/unknown, at: 2026-11-30T02:57:23Z}
verified:
  - {by: okf-wiki/unknown, at: 2026-11-30T02:57:23Z, commit: b5873f5603ff}
  - {by: okf-wiki/deepseek, at: 2026-12-06T17:32:17Z, commit: 4b976bf801a0}
sources:
  - {id: s1, resource: https://github.com/allada-homelab/agent-harness-marketplace/pull/214, title: "best-practices 0.15.0 review: 11 container examples passed --check, 2 failed real builds"}
  - {id: s2, resource: https://github.com/allada-homelab/agent-harness-marketplace/pull/214, title: "Live builds on Docker Engine 29.9.0, Buildx 0.38.0, 2026-11-29"}
---

# docker buildx build --check does not build examples

## Symptom

A container example or rule snippet that "passes `--check`" still fails when built. The pip example `pip install --no-deps --no-build-isolation .` and the bun example `bun test` both broke on real builds.[^s1]

## What fails

`--check` lints the Dockerfile and builds nothing. All 11 containers-best-practices examples passed `--check`; built against minimal fixtures with real lockfiles, 2 failed. The pip example raised `BackendUnavailable: Cannot import 'hatchling.build'` (a Python 3.13 venv has no build backend). The bun example's `bun test` exited 1 with "No tests found!". Rule snippets fail too: `uv sync --locked --no-dev` with only manifests bind-mounted tries to build the project, and `pnpm deploy --prod` on pnpm 10 errors `ERR_PNPM_DEPLOY_NONINJECTED_WORKSPACE`.[^s2]

## Warm cache hides failures

A Go build that runs `go mod download` into a cache mount, then compiles with `--network=none`, passes while the cache mount exists. Once `docker buildx prune` drops the cache mount but the layer stays CACHED, it fails with "network is unreachable".[^s2]

## What works

Create an isolated builder: `docker buildx create --name <n> --driver docker-container`. Build each example against a fixture with `--builder <n>`. Replay cache-mount-dependent steps after `docker buildx prune --builder <n> --filter type=exec.cachemount -f` plus a source edit. Remove the builder with `docker buildx rm -f <n>`. Never prune cache mounts on the default builder; that cache is the user's shared state.

## Why

`--check` answers whether the Dockerfile is well-formed, not whether it builds. A warm default builder keeps layers and cache mounts a clean run would not have, so a pass there proves little. Same lesson as `research-run-preview-verdicts-need-live-check`: a claimed check is not a run.

## Verify

- `modules/best-practices/skills/containers-best-practices/references/dockerfile/DOCKER-029--build-check-lint.md` :: `docker buildx build --check`
