---
type: Best-Practice Rule
title: Use `COPY --chown` and `COPY --chmod` instead of follow-up `RUN chown` / `RUN chmod`
description: Use `COPY --chown=<uid>:<gid>` (numeric IDs with `--link`) and `COPY --chmod=0755` instead of follow-up `RUN chown`/`RUN chmod`, which duplicate copied files on overlayfs.
tags: [permissions, image-size]
x-bp-when: dockerfile
---

**What.** Set non-root file ownership and permissions during `COPY` with
`COPY --chown=10001:10001` (using numeric IDs whenever `--link` is also passed,
DOCKER-016) and `COPY --chmod=0755` for executable scripts, instead of `COPY`
followed by `RUN chown -R` or `RUN chmod +x`.

**Why.** On overlayfs, every `RUN` creates a new layer, and changing ownership
or mode bits on files from an earlier layer triggers a **copy-up** of every
touched file into the new layer. Running `RUN chown -R` on a 200 MB
`/app/.venv` or `/app/node_modules` silently duplicates the entire directory —
doubling image size for zero functional gain. For scripts, `COPY --chmod=0755`
also prevents broken execute bits when contributors check out the repo on
Windows.

**How.**

```dockerfile
# bad — duplicates every file in /app/.venv and entrypoint.sh into a second layer
COPY --from=builder /app/.venv /app/.venv
RUN chown -R 10001:10001 /app/.venv
COPY entrypoint.sh /usr/local/bin/entrypoint
RUN chmod +x /usr/local/bin/entrypoint

# good — sets ownership and mode bits at copy time, zero duplication
COPY --from=builder --link --chown=10001:10001 /app/.venv /app/.venv
COPY --link --chown=10001:10001 --chmod=0755 entrypoint.sh /usr/local/bin/entrypoint
```

**When NOT to apply.** Directories created inside the same `RUN` that sets
their ownership (`RUN mkdir -p /var/lib/app && chown 10001:10001 /var/lib/app`
does not copy up anything from a prior layer), or files generated dynamically
inside a single `RUN` step.
