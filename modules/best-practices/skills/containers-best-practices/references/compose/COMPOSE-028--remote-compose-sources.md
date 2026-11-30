---
type: Best-Practice Rule
title: Pin remote compose sources by digest, review the resolved model, and require Compose ≥2.40.2
description: "Treat remote compose sources (`include: oci://`, `extends`, `-f oci://`) as code: pin by `@sha256:` digest, review the fully resolved `docker compose config`, audit the transitive chain, host on a registry you control — and require Compose ≥2.40.2 (or v5) for CVE-2025-62725."
tags: [supply-chain, pinning]
x-bp-when: compose
x-bp-requires: compose>=2.40.2
---

**What.** Pin a Compose version of at least 2.40.2 (every v5 release
postdates the fix) before using the `include:` directive (COMPOSE-019)
with OCI-artifact sources, or running a remote application with
`docker compose -f oci://...`.

**Why.** CVE-2025-62725 (CVSS 8.9): a path-traversal via the **layer
annotations** of *any* remote OCI compose artifact Compose resolves —
`include: oci://`, `-f oci://`, or an artifact that itself extends
another — let a malicious
remote compose model write files outside the project directory — e.g.
overwrite `~/.ssh/authorized_keys` — and it triggered even on a read-only
command like `docker compose ps` or `config`. Pulling a poisoned shared
compose module was enough; no `up` required. Fixed in Compose v2.40.2.

The version floor closes one bug, not the trust problem. Docker's
Compose trust model treats compose files as trusted input: "Compose does
not confine reads to the project directory. Treat a Compose project as
code you run, not data you inspect." A remote `include:` or `extends:`
can mount host paths, add capabilities or publish ports, and a tag can
be repointed after you reviewed it.

Cite: [GHSA-gv8h-7v7w-r22q](https://github.com/docker/compose/security/advisories/GHSA-gv8h-7v7w-r22q),
[Compose trust model](https://docs.docker.com/compose/trust-model/).

**How.**

```bash
docker compose version        # ensure >= v2.40.2 (or any v5.x)
```

Pin the Compose/CLI version in CI images and developer setup, then
treat remote sources with the same supply-chain caution as base images
(SEC-010, SEC-021):

1. **Pin by digest.** Reference `include:`, `extends:` and `-f oci://`
   sources by `@sha256:` digest, not by tag, and review a digest bump
   like a code change.
2. **Review the resolved model before `up`.** Read the full
   `docker compose config` output, nested includes and extends included,
   and audit every transitive remote reference, not just the top-level
   file.
3. **Don't run unverified remote configurations in CI**, and don't
   auto-accept Compose's confirmation prompts for remote includes,
   interpolation variables and environment values.
4. **Host shared artifacts on a registry your organization controls**,
   and restrict who can push to it.

```yaml
include:
  - oci://registry.example.com/platform/observability@sha256:<digest>
```

**When NOT to apply.** Stacks that only `include:` **local** files are
not exposed to this specific vector — but the fix is free and the version
floor is worth adopting regardless, since `ps`/`config` were enough to
trigger it.
