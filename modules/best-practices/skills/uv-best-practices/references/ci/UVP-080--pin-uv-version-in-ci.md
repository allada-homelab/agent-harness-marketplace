---
type: Best-Practice Rule
title: Make the uv version CI installs reproducible; never install bare latest
description: "Make the uv version CI installs reproducible: `setup-uv` pinned by SHA with `version: latest-known` and `require-checksums: true`, or an exact version; never bare `latest`."
tags: [pinning, ci, reproducibility]
x-bp-when: ci
generated: {by: "process:defect-fix", at: "2026-12-21T04:31:58.619497Z"}
verified:
  - {by: "process:defect-fix", at: "2026-12-21T04:31:58.619497Z", x-bp-against: "astral-sh/setup-uv v10.4.2 (action.yml, README, docs); uv 0.14.0 GitHub integration guide"}
sources:
  - {id: "setup-uv", resource: "https://github.com/astral-sh/setup-uv/tree/v10.4.2"}
  - {id: "uv-github-guide", resource: "https://docs.astral.sh/uv/guides/integration/github/"}
---

**What.** Make the uv binary that CI installs reproducible, not only the
action that installs it. On GitHub Actions, pin `astral-sh/setup-uv` to a
commit SHA (UVP-030) and set `version: latest-known` with
`require-checksums: true`. `latest-known` installs the newest uv version
whose checksum is bundled in the pinned action, so the uv version changes
only when you bump the action SHA. `require-checksums: true` fails the
install when no bundled (or explicit `checksum`) checksum exists for the
runner's platform; it needs `setup-uv` v10.4.0 or later, so upgrade an
older action first. The [uv GitHub guide](https://docs.astral.sh/uv/guides/integration/github/#installation)
says: "For most users, we recommend setting `version: latest-known` to
install the newest uv release for which the pinned action has a bundled
checksum." To hold uv at one release regardless of action bumps, set
`version: "<x.y.z>"` instead. On GitLab or any image-based CI, use a
versioned `ghcr.io/astral-sh/uv` image tag.

**Why.** UVP-030 pins the `setup-uv` action to a SHA, but with no
`version:` input the action installs the `required-version` from
`uv.toml` or `pyproject.toml` (the highest match for a range), and the
latest uv when there is none. `version: latest` resolves at run time, so
CI behavior changes with no diff in the repository. For example, uv
0.13.0 changed the default Python download from 3.14 to 3.15, and
preview commands such as `uv audit` (UVP-028) "may change without
warning". `latest-known` resolves locally from the pinned action's
bundled checksum table, so each uv change arrives with a reviewed
action bump, and the checksum is verified rather than fetched from the
same place as the binary.

**How.**

```yaml
# GitHub Actions
- uses: astral-sh/setup-uv@36300bab3f61b84e19f32b6bd26b7897f3c7e951 # v10.4.2
  with:
    version: latest-known
    require-checksums: true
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
pins the `setup-uv` install when `version:` is unset, and it makes local
runs fail on a version mismatch. A range such as `>=0.13` does not pin:
`setup-uv` installs the highest version that matches.

**When NOT to apply.** A scheduled canary job whose purpose is to test
the project against the newest uv (`version: latest`). Keep the main CI
jobs reproducible. A project that must hold uv at an exact release across
action bumps pins `version: "<x.y.z>"` with `require-checksums: true`
instead.
