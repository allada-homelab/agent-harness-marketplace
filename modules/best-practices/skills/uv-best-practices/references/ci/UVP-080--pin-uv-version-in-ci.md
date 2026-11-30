---
type: Best-Practice Rule
title: Pin the uv version CI installs; never install latest
description: Pin the uv version CI installs (setup-uv `version:`, an exact `required-version`, or a versioned `ghcr.io/astral-sh/uv` image tag); never install latest.
tags: [pinning, ci, reproducibility]
x-bp-when: ci
---

**What.** Pin the uv binary that CI installs, not only the action that
installs it. On GitHub Actions, set `setup-uv`'s `version:` input. On
GitLab or any image-based CI, use a versioned `ghcr.io/astral-sh/uv`
image tag. The [uv GitHub guide](https://docs.astral.sh/uv/guides/integration/github/#installation)
says: "It is considered best practice to pin to a specific uv version."

**Why.** UVP-030 pins the `setup-uv` action to a SHA, but that action
still installs whatever uv version it resolves. With no `version:`
input, `setup-uv` installs the `required-version` from `uv.toml` or
`pyproject.toml` (the highest match for a range), and the latest uv when
there is none. An unpinned uv changes CI behavior with no diff in the
repository. For example, uv 0.13.0 changed the default Python download
from 3.14 to 3.15, and preview commands such as `uv audit` (UVP-028)
"may change without warning". A pin makes each such change arrive as a
reviewed bump.

**How.**

```yaml
# GitHub Actions
- uses: astral-sh/setup-uv@c771a70e6277c0a99b617c7a806ffedaca235ff9 # v9.0.0
  with:
    version: "0.13.7"
```

```yaml
# GitLab CI
variables:
  UV_VERSION: "0.13.7"
  PYTHON_VERSION: "3.12"
  BASE_LAYER: trixie-slim

uv:
  image: ghcr.io/astral-sh/uv:$UV_VERSION-python$PYTHON_VERSION-$BASE_LAYER
```

An exact `required-version = "==0.13.7"` in `[tool.uv]` (UVP-008) also
pins the `setup-uv` install, and it makes local runs fail on a version
mismatch. A range such as `>=0.13` does not pin: `setup-uv` installs the
highest version that matches.

**When NOT to apply.** A scheduled canary job whose purpose is to test
the project against the newest uv. Keep the main CI jobs pinned.
