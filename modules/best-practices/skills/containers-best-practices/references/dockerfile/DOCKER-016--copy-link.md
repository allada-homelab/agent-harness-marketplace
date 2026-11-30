---
type: Best-Practice Rule
title: Prefer `COPY --link` for content that doesn't depend on prior `RUN` mutations
description: Prefer `COPY --link` unless the copy relies on earlier filesystem state (destination symlinks, an existing directory's mode); with `--link`, `--chown` must be numeric.
tags: [caching, build-performance]
x-bp-when: dockerfile
---

**What.** `COPY --link` (and `ADD --link`) lets BuildKit attach the copy's
output as an independent overlay layer rather than as a child of the
previous layer. The result is more cache-stable across base-image
rebases and supports parallel layer fetching. Use it for any `COPY` /
`ADD` whose inputs don't depend on changes made by earlier `RUN` steps
in the same stage.

**Why.** `--link` is a **per-instruction** modifier, not a stage-wide
discipline. Its benefits apply to the specific layer it's set on:

- The linked layer can be re-mounted on a new base without rebuild.
- Multiple linked `COPY` steps can be fetched/extracted in parallel.
- When you bump the base image digest (DOCKER-002), all `--link` layers above the change stay cached; only the base itself needs to be re-pulled.

A later **non-linked** `COPY` invalidates cache for itself and the
instructions below it, but it does **not** retroactively un-link the
`--link` layers above. The "mix linked + non-linked breaks everything"
framing you may see in folklore isn't how BuildKit actually behaves —
the [Dockerfile reference](https://docs.docker.com/reference/dockerfile/#copy---link)
describes `--link` as per-instruction.

**How.**

```dockerfile
# good — all the COPYs are independent of any prior RUN mutation, so all use --link
FROM python:3.13-slim-trixie AS app
WORKDIR /app
COPY --link pyproject.toml uv.lock ./
COPY --link src/ ./src/
COPY --link scripts/ ./scripts/
```

```dockerfile
# also fine — with --link, --chown must be numeric
FROM python:3.13-slim-trixie AS app
WORKDIR /app
RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid 10001 --no-create-home app
COPY --link pyproject.toml uv.lock ./
COPY --link --chown=10001:10001 src/ ./src/
```

The key rule, in the reference's terms: a linked `COPY`/`ADD` is "not
allowed to read any files from the previous state", so it cannot follow a
symlink in the destination path. "If you don't rely on the behavior of
following symlinks in the destination path, using `--link` is always
recommended"
([COPY --link](https://docs.docker.com/reference/dockerfile/#copy---link)).
Two consequences catch people:

- **`--chown` must be numeric.** A linked copy lands in an empty
  filesystem, so user and group names can't be looked up.
  `COPY --link --chown=nobody:nobody` fails the build with
  `user and group names can't be resolved when used with --link, use numeric uid[:gid] instead`.
  Without `--link`, a name needs `/etc/passwd` and `/etc/group` in the
  target, so `scratch` and distroless stages need numeric IDs either way
  ([COPY --chown](https://docs.docker.com/reference/dockerfile/#copy---chown)).
- **Directory modes are overwritten.** "When copying a directory, the
  existing mode is overridden with the new mode from the copied path."
  `COPY --link d/ /tmp/` turned `/tmp` from `1777` into `755`, which
  breaks every non-root writer. Add `--chmod`, or drop `--link` for that
  copy.

**When NOT to apply.**

- The copy relies on earlier filesystem state: a symlink in the destination path, or the mode of an existing directory it copies into (`/tmp`).
- The stage has only one `COPY` step and no base to rebase against (`FROM scratch` with a single artifact) — the optimization has no effect.
- BuildKit isn't enabled (legacy builder ignores `--link`).
