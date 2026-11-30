---
type: Best-Practice Rule
title: "Legacy plain `pip` builds (strongly prefer migrating to `uv`): isolated `/opt/venv`, two-pass install, and never combine `PIP_NO_CACHE_DIR=1` with a cache mount"
description: "Legacy plain `pip` builds (strongly prefer migrating to `uv`): use an isolated venv on `PATH`, `PIP_DISABLE_PIP_VERSION_CHECK=1`, two-pass bind-mounted `requirements.txt` (`--require-hashes`) → `pip install --no-deps .` + `compileall`, and never set `PIP_NO_CACHE_DIR=1` alongside a pip BuildKit cache mount."
tags: [packaging, caching, dependencies]
x-bp-when: python-pip
---

**What.** **Strongly prefer migrating to `uv`** (10–100× faster installs,
universal hash-pinned `uv.lock`, native `--no-install-project` /
`--no-editable` / `--compile-bytecode`, distroless single-binary copy, zero
`pip`/`setuptools` CVE surface in production). When maintaining a legacy repo
that must stay on `pip`:
1. Share a pinned `FROM python:3.13-slim-trixie@sha256:... AS base` stage.
2. Create an isolated `venv` (`python -m venv /opt/venv`), prepend `ENV PATH="/opt/venv/bin:$PATH" PIP_DISABLE_PIP_VERSION_CHECK=1`, and never run `pip install --upgrade pip` on every build (DOCKER-048).
3. Use a two-pass install: bind-mount `requirements.txt` with `--mount=type=cache,id=pip-${TARGETARCH:-amd64},target=/root/.cache/pip,sharing=locked` for `pip install --require-hashes -r requirements.txt`, then copy source and run `pip install --no-deps . && python -m compileall -q /opt/venv` (omit `--no-build-isolation` unless build backends like `hatchling`/`setuptools` are already installed in `/opt/venv`).
4. **Never** set `ENV PIP_NO_CACHE_DIR=1` (or `--no-cache-dir`) when using a `/root/.cache/pip` BuildKit cache mount — it silently disables the cache mount!
5. Optionally uninstall `pip`/`setuptools`/`wheel` from `/opt/venv` at the end of `builder` before copying `/opt/venv` into `final`.

**Why.** Installing globally into `/usr/local` makes clean multi-stage copies
fragile. Setting `PIP_NO_CACHE_DIR=1` alongside `--mount=type=cache,target=/root/.cache/pip`
is one of the most common silent performance bugs in Python Dockerfiles: pip
ignores the mount and re-downloads every wheel on every rebuild. Unpinned
`requirements.txt` without `--require-hashes` allows transitive updates to
silently break builds.

**How.** See [`examples/python-pip.Dockerfile`](../../examples/python-pip.Dockerfile)
for the complete legacy `pip` template, or migrate to
[`examples/python-uv.Dockerfile`](../../examples/python-uv.Dockerfile) (recommended).

**When NOT to apply.** Any new Python project or repo able to adopt `uv` — use
UV-001 through UV-014 instead.
