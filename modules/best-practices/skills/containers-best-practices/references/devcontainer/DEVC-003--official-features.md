---
type: Best-Practice Rule
title: Use official `features` for common tooling
description: Use official `features` for common tooling instead of hand-rolling; always write the major tag (`:1` pins the feature major; untagged means `:latest`, which can be a newer major), the `version` option is the tool version; avoid deprecated legacy, GitHub-release and renamed Feature IDs.
tags: [pinning, dev-environment]
x-bp-when: devcontainer
---

**What.** Use [`ghcr.io/devcontainers/features/*`](https://containers.dev/features)
for common tooling (git, docker-outside-of-docker, node, python, terraform,
aws-cli, etc.) instead of hand-rolling install commands in the Dockerfile.

**Why.** Features are versioned, tested across base images, support arm64
and amd64, and integrate cleanly with the dev container lifecycle. Some
also skip the install if the requested version is already present (e.g.
the `python` feature).

**How.**

```jsonc
{
  "image": "mcr.microsoft.com/devcontainers/base:ubuntu-22.04",
  "features": {
    "ghcr.io/devcontainers/features/docker-outside-of-docker:1": {},
    "ghcr.io/devcontainers/features/python:1": { "version": "3.12" },
    "ghcr.io/devcontainers/features/terraform:1": { "version": "1.7" }
  }
}
```

Pin both: the `:1` in the feature reference pins the *feature's* major
version, and the `"version"` option is the *tool/language* version the
feature installs (the `python` feature's default is `os-provided`).
`devcontainer-lock.json` (DEVC-021) pins the exact feature digest.

**Always write the major tag.** A Feature reference with no tag gets
`:latest` added implicitly, and `:latest` can be a newer major than the
one you tested. Checked with devcontainer CLI 0.89.0
(`devcontainer features info manifest`): untagged
`ghcr.io/devcontainers/features/node` resolved to the same digest as
`node:2`, not `node:1`.

**Don't reference deprecated identifiers:**

- The legacy short IDs `fish`, `maven`, `gradle`, `homebrew` and
  `jupyterlab`. The spec schema marks all five deprecated: `fish` and
  `homebrew` as "Legacy feature not supported", the other three as
  "Legacy feature will be removed in the future".
- GitHub-release Feature references. The spec says they "are not
  supported and the presence of this property may be considered a fatal
  error or ignored", and the lockfile does not record them.
- Renamed IDs, e.g. `docker-from-docker` (now `docker-outside-of-docker`).
  A rename republishes the Feature under its old ID through `legacyIds`,
  so the old reference still resolves today (`docker-from-docker:1` did
  under CLI 0.89.0). It is still deprecated and may stop resolving, so
  switch to the current ID.

Cite: [Features spec — `:latest` added if omitted](https://github.com/devcontainers/spec/blob/c95ffeed1d059abfe9ffbe79762dc2fa4e7c2421/docs/specs/devcontainer-features.md?plain=1#L193),
[GitHub-release IDs not supported](https://github.com/devcontainers/spec/blob/c95ffeed1d059abfe9ffbe79762dc2fa4e7c2421/docs/specs/devcontainer-features.md?plain=1#L53),
[renaming a Feature with `legacyIds`](https://github.com/devcontainers/spec/blob/c95ffeed1d059abfe9ffbe79762dc2fa4e7c2421/docs/specs/features-legacyIds-deprecated-properties.md?plain=1#L17-L52),
[spec schema — legacy Feature IDs](https://github.com/devcontainers/spec/blob/c95ffeed1d059abfe9ffbe79762dc2fa4e7c2421/schemas/devContainer.base.schema.json#L23-L42),
[lockfile — GitHub-release Features not recorded](https://github.com/devcontainers/spec/blob/c95ffeed1d059abfe9ffbe79762dc2fa4e7c2421/docs/specs/devcontainer-lockfile.md?plain=1#L32),
[python feature options](https://github.com/devcontainers/features/blob/47406487f9b4965e4f9865f20b86805b1e2d5c0f/src/python/devcontainer-feature.json#L4-L21),
[skip-if-present in python install.sh](https://github.com/devcontainers/features/blob/47406487f9b4965e4f9865f20b86805b1e2d5c0f/src/python/install.sh#L488-L492).

**When NOT to apply.** Tooling not covered by an existing feature, or when
you need an unusual configuration that a feature doesn't expose. Then bake
it into a custom Dockerfile (DEVC-002).
