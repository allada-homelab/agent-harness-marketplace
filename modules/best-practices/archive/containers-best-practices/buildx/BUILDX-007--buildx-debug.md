---
type: Best-Practice Rule
title: Use `docker buildx debug build` for interactive step-through of failing builds
description: Use `docker buildx debug build` (still experimental) — or `docker buildx dap build` (out of experimental since buildx v0.33.0) for editor integration — for interactive step-through of failing builds; replaces the `RUN sleep 999` + `docker exec` hack.
tags: [dev-environment, editor-integration]
x-bp-when: dockerfile
x-bp-requires: buildx>=0.12 (preview)
---

**What.** `docker buildx debug build` runs the build under an
interactive debugger; it is still an **experimental** command (enable
with `BUILDX_EXPERIMENTAL=1`). For editor-integrated debugging,
`docker buildx dap build` — no longer behind the experimental flag since
buildx v0.33.0 — speaks the Debug Adapter Protocol so VS Code and other
DAP clients can drive the step-through. When a step fails, you get a shell
*inside the failing step's environment* — same filesystem, same env
vars, same uid — so you can poke at the state that caused the failure
without rebuilding from scratch.

```bash
docker buildx debug --invoke /bin/sh build .
```

Cite: [docker buildx debug reference](https://docs.docker.com/reference/cli/docker/buildx/debug/),
[docker buildx dap build reference](https://docs.docker.com/reference/cli/docker/buildx/dap/build/),
[buildx v0.33.0 release](https://github.com/docker/buildx/releases/tag/v0.33.0).

**Why.** Before buildx debug, the canonical "I need to see what's
inside a failing build" hack was:

```dockerfile
# bad — wedge a sleep + exec into the failing step, then docker exec into it
RUN <thing-that-fails> || sleep 999
```

Then `docker exec -it <containerid> sh` to look around. Several
problems with this:

- Requires editing the Dockerfile (commit, push, hope you remember to
  revert).
- The sleeping container ties up a build slot.
- `docker exec` doesn't necessarily give you the same env as the `RUN`
  step (different PATH, different CWD, different uid depending on
  `USER`).
- Doesn't work for `COPY`/`ADD` failures — those don't run a shell.

`buildx debug build` solves all of these. It rebuilds up to (but not
through) the failing step, drops you into a shell at exactly the
filesystem and environment state the failing step would have seen, and
exits cleanly when you're done. No Dockerfile edits, no orphaned
containers.

It's also useful for *exploration*, not just failure — `buildx debug
build --invoke /bin/sh --on=success .` opens a shell at the end of a
successful build so you can verify the final filesystem state without
running the image.

**How.** Common workflows:

```bash
# Default: shell drops in on the first failing step
docker buildx debug --invoke /bin/sh build .

# Stop at a specific stage's end (useful when iterating mid-build)
docker buildx debug --invoke /bin/sh build --target builder .

# Open a shell on success too (for post-build poking)
docker buildx debug --invoke /bin/sh --on=error --on=success build .

# Use bash if it's installed in the image you're debugging
docker buildx debug --invoke /bin/bash build .
```

Inside the debug shell, useful commands:

- `cat /etc/passwd` — confirm which user the step ran as.
- `env` — see the full environment the step had.
- `ls -la` / `pwd` — verify CWD and visible files.
- `exit` — leaves the debugger. The build does **not** continue;
  buildx debug always halts at the inspected step.

To inspect a build that already failed (without re-running it),
buildx debug also supports replaying from a build's debug state — see
the reference doc for the full set of subcommands (`tree`, `list`,
`continue`).

**When NOT to apply.**

- Builds that work fine — there's no failure to inspect. (`--on=success` is occasionally useful for exploration, but daily.)
- buildx <0.12 — `debug build` doesn't exist; fall back to the `sleep 999` hack until you can upgrade.
- CI pipelines — `debug build` is interactive by definition. For non-interactive build diagnostics, prefer `--progress=plain` to see full step output.
