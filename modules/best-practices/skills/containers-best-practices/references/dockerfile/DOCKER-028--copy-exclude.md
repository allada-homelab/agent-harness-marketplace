---
type: Best-Practice Rule
title: Use `COPY --exclude` to filter unwanted files from multi-file copies
description: Use `COPY --exclude=<pattern>` (Dockerfile ≥1.19) to filter unwanted files from multi-file copies instead of `COPY` + `RUN rm` or multi-COPY workarounds.
tags: [image-size]
x-bp-when: dockerfile
---

**What.** BuildKit's [`COPY --exclude=<pattern>`](https://docs.docker.com/reference/dockerfile/#copy---exclude)
(stable since Dockerfile syntax 1.19, which `docker/dockerfile:1`
includes — earlier it was `-labs` only) lets a single `COPY` instruction exclude
matching files. Repeat the flag to exclude multiple patterns. Replaces
awkward "copy then `rm`" or "split into many narrow COPYs" workarounds.

**Why.** Before `--exclude`, two ugly options existed for "copy this
directory but skip these few files":

1. **Multiple `COPY` instructions** naming each subpath you want
   included. Verbose, fragile when new files appear, and produces an
   extra layer per instruction (each one is a cache key).
2. **`COPY` followed by `RUN rm`** — copies the unwanted file *into a
   layer*, then deletes it in a later layer. The file is still
   recoverable from the prior layer (`docker save` / `docker history`),
   which makes this a security footgun for secrets and a bloat footgun
   for large junk files.

`.dockerignore` works for the implicit `COPY . .` case but not when you
want to mostly include a subtree with a few targeted exceptions.
`--exclude` is the surgical tool: included files land in the layer,
excluded files never touch it.

Cross-link [DOCKER-004](DOCKER-004--copy-scope-dockerignore.md).
DOCKER-004 says "be specific about `COPY`"; `--exclude` is how you stay
specific without exploding into a dozen narrow copies.

**How.** Replace patterns like:

```dockerfile
# bad — file lands in layer 1, gets deleted in layer 2 but still occupies space
COPY src/ /app/src/
RUN rm -rf /app/src/test_fixtures /app/src/scratch.py
```

```dockerfile
# bad — every new top-level file in src/ needs another COPY line
COPY src/main.py src/cli.py src/utils.py /app/src/
```

with:

```dockerfile
# syntax=docker/dockerfile:1
COPY --exclude=test_fixtures --exclude=scratch.py src/ /app/src/
```

Excludes glob: `*` matches within a single path segment; `**` matches
multiple segments. `--exclude=**/__pycache__` cleanly skips bytecode
caches everywhere under the source. Multiple `--exclude=` flags AND
together (file is excluded if it matches *any* pattern).

```dockerfile
# real-world example: ship the package, skip tests + caches + sample data
COPY --exclude=**/__pycache__ \
     --exclude=**/tests \
     --exclude=**/*.pyc \
     --exclude=examples \
     src/ /app/src/
```

`ADD --exclude=` works the same way for the rare cases where `ADD` is
appropriate (SEC-017 covers when it isn't).

**When NOT to apply.**

- Frontends older than 1.19 (a pinned `# syntax=docker/dockerfile:1.18` or earlier) — the flag is unknown and the build fails. Pin a current `# syntax=docker/dockerfile:1` (DOCKER-027) or fall back to `.dockerignore` + narrow copies.
- When the exclusion is *project-wide* (build-context level) — that's `.dockerignore`'s job. Use `--exclude` for instruction-local filtering, not global rules.
- When the set of excluded files is large and unstable — at some threshold, an explicit allow-list (`COPY src/main.py src/cli.py /app/`) is clearer than a long exclude list.
