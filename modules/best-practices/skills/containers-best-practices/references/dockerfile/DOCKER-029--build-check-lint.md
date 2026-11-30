---
type: Best-Practice Rule
title: Run `docker build --check` as a Dockerfile lint step in CI
description: Run `docker build --check` as a Dockerfile lint step in CI (Buildx ≥0.15, Dockerfile ≥1.8); it exits non-zero on violations, `# check=error=true` (with a full-version syntax pin) fails ordinary builds too, and `skip=` names are case-sensitive.
tags: [linting, ci]
x-bp-when: dockerfile
---

**What.** Build checks (Buildx ≥0.15, Dockerfile frontend ≥1.8) are a built-in linter that audits a
Dockerfile against a curated rule set (best-practices, deprecations,
security smells) without actually executing the build. Run it on every
PR:

```bash
docker buildx build --check .
# or, with the classic frontend
docker build --check .
```

`--check` exits non-zero when it finds a violation, so it gates CI on its
own. To make an ordinary *build* (no `--check`) fail on violations too,
set `# check=error=true` in the Dockerfile, or pass it as a build
argument — it is a build-arg, not an environment variable:

```bash
docker buildx build --build-arg BUILDKIT_DOCKERFILE_CHECK=error=true .
```

Cite: [Build checks](https://docs.docker.com/build/checks/),
[Build checks reference](https://docs.docker.com/reference/build-checks/).

**Why.** Several rules already in this skill are *automatically*
caught by `--check`:

- `JSONArgsRecommended` — flags shell-form `ENTRYPOINT`/`CMD` (DOCKER-013).
- `LegacyKeyValueFormat` — flags the space-separated `ENV key value` / `ARG key value` form. The bundled frontend in BuildKit 0.34 flags `LABEL key value` too.
- `MaintainerDeprecated` — flags `MAINTAINER` (DOCKER-022).
- `SecretsUsedInArgOrEnv` — flags secret-shaped `ARG`/`ENV` names (SEC-014).
- `UndefinedVar` — catches typo'd `${VAR}` references.
- `WorkdirRelativePath` — catches `WORKDIR` without leading `/` (DOCKER-012-adjacent).
- `ConsistentInstructionCasing`, `NoEmptyContinuation`, `StageNameCasing` — style.
- `ReservedStageName`, `MultipleInstructionsDisallowed`, `DuplicateStageName` — correctness.
- `CopyIgnoredFile` — flags a `COPY` whose source is excluded by `.dockerignore`: exactly the "explicitly `COPY .env`" leak that SEC-012/SEC-015 guard against, now caught mechanically at build time.
- `ExposeInvalidFormat` / `ExposeProtoCasing` — malformed or wrong-cased `EXPOSE` (DOCKER-025-adjacent).
- `RedundantTargetPlatform`, `FromPlatformFlagConstDisallowed` — `--platform` smells in `FROM` that defeat multi-platform builds.
- `UndefinedArgInFrom` — a `${VAR}` in a `FROM` line referencing an `ARG` that was never declared.
- `InvalidDefaultArgInFrom` — a global `ARG` used in `FROM` with no default, so the build only works when `--build-arg` is passed (`ARG TAG` / `FROM busybox:${TAG}`). Give it a default that makes a valid image reference.
- `FromAsCasing` — `FROM … as name` with mismatched keyword casing (style).

`--check` runs in seconds (no build) and provides a uniform PR-time
signal. Treating Dockerfile lint as "run if you remember" misses the
issues until they bite at runtime; wiring it as a required check
catches them at review time alongside the rest of the linters.

The frontend evolves: new rules land in `docker/dockerfile` minor
releases, and `# syntax=docker/dockerfile:1` (DOCKER-027) already tracks
the latest. Pinning an older minor silently runs fewer checks.

**How.** Local dev — run before pushing:

```bash
docker buildx build --check .
```

GitHub Actions — fail the workflow on any finding (`--check` exits
non-zero on violations):

```yaml
- uses: docker/setup-buildx-action@f87e5991a6d7451dcb8d9637bfbc97413f497069 # v4.4.1
- name: Dockerfile lint
  run: docker buildx build --check .
```

To fail regular builds as well, put the directive at the top of the
Dockerfile:

```dockerfile
# syntax=docker/dockerfile:1.28.0
# check=error=true
```

With `error=true`, pin the syntax to a full version (DOCKER-027) rather
than `:1`. The reference recommends this because otherwise "your build may
start to fail when new checks are added in the future versions"
([check](https://docs.docker.com/reference/dockerfile/#check)).

`# check=skip=<RuleName>[,<RuleName>...]` disables checks for the **whole
file** — there is no per-instruction form — so document the reason next
to it. Check names are case-sensitive Pascal case: the reference calls
`#check=skip=jsonargsrecommended` invalid, and a build with it still
reported `JSONArgsRecommended`, with no error about the bad name:

```dockerfile
# syntax=docker/dockerfile:1
# check=skip=JSONArgsRecommended

FROM alpine
# intentional shell form; documented exception
ENTRYPOINT /entrypoint.sh
```

Experimental checks are off by default; enable them with
`# check=experimental=all` (or the same value in the build-arg). Combine
parameters with `;`: `# check=skip=JSONArgsRecommended;error=true`.
`experimental=` takes precedence over `skip=`: with
`skip=all;experimental=all`, the experimental checks still run
([Build checks](https://docs.docker.com/build/checks/#experimental-checks)).

**When NOT to apply.**

- Repositories using the legacy (non-BuildKit) builder — `--check` is BuildKit-only. Migrate (SEC-002) before adopting.
- Vendored / generated Dockerfiles you don't own — flag findings as informational rather than blocking, since you can't fix upstream.
- Throwaway local-only Dockerfiles — the check is cheap, but the gating story applies to shared / CI builds.
