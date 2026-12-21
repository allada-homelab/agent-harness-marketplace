---
type: Best-Practice Rule
title: Pin a minimum uv version with `[tool.uv] required-version`
description: Pin a minimum uv version with `[tool.uv] required-version`; newer fields are dropped by old binaries with only a warning.
tags: [versioning, reproducibility]
generated: {by: "process:rules-sweep", at: "2026-12-21T11:26:18.927350Z"}
verified:
  - {by: "process:defect-fix", at: "2026-12-21T04:32:52.763213Z", x-bp-against: "setup-uv v10.4.2 (36300bab3f61)"}
  - {by: "process:rules-sweep", at: "2026-12-21T11:26:18.927350Z", x-bp-against: "uv 0.14.0 (5fa93ac02c84)"}
sources:
  - {id: "setup-uv-action", resource: "https://github.com/astral-sh/setup-uv/blob/v10.4.2/action.yml"}
  - {id: "uv-resolution", resource: "https://github.com/astral-sh/uv/blob/5fa93ac02c84eea0a6dd6eb672562b94d79a75a6/docs/concepts/resolution.md"}
  - {id: "uv-config-files", resource: "https://github.com/astral-sh/uv/blob/5fa93ac02c84eea0a6dd6eb672562b94d79a75a6/docs/concepts/configuration-files.md"}
  - {id: "uv-changelog-0-14", resource: "https://github.com/astral-sh/uv/blob/5fa93ac02c84eea0a6dd6eb672562b94d79a75a6/CHANGELOG.md"}
---

**What.** Declare the lowest acceptable uv binary version in
`pyproject.toml` so contributors, CI runners, and production builds
all use a uv new enough to handle the project's config correctly:

```toml
[tool.uv]
required-version = ">=0.5.14"
```

The field was added in uv 0.5.14
([changelog](https://github.com/astral-sh/uv/blob/main/CHANGELOG.md)).
On older uv binaries the field is ignored; on newer ones, uv refuses
to operate if the running binary is below the floor.

**Why.** Without `required-version`, version skew between developers,
CI runners, and production images causes silent resolver-behavior
differences:

1. **Resolver bug fixes change which versions get picked.** uv ships fast — multiple resolver fixes per minor release. A developer on uv 0.7 and a CI runner on uv 0.5 can produce different `uv.lock` outputs from the same `pyproject.toml`. The diff looks like "someone ran `uv lock` and bumped things they didn't intend to" but it's actually two different resolvers disagreeing.
2. **Newer config fields are skipped on old binaries with only a warning.** A project that adopts a `[tool.uv]` field newer than the running binary hits an unknown key, and the project runs without that setting (exit 0), so the warning is easy to miss in CI. Before uv 0.13.14, uv printed ``warning: Failed to parse `pyproject.toml` during settings discovery`` and dropped the settings it reads at that stage. Observed on uv 0.13.8: an `exclude-newer` beside the unknown key stopped taking effect (`iniconfig` locked at 2.3.1 despite a 2020 cutoff). An unknown key in `uv.toml` was a hard error. Since 0.13.14 uv skips only that key, also in the `pip` and `audit` tables, and keeps applying the settings it recognizes. Observed on uv 0.14.0: ``warning: Ignoring unknown setting `tool.uv.not-a-real-setting` in `pyproject.toml` ``, exit 0, and the sibling `exclude-newer` still applied. The failure is downstream — a conflict isn't enforced, a setting has no effect — and hard to trace back to the version skew. `required-version` itself is still enforced in that case, and uv's [configuration-files docs](https://docs.astral.sh/uv/concepts/configuration-files/#settings) recommend it for exactly this.

   Source: https://github.com/astral-sh/uv/blob/5fa93ac02c84eea0a6dd6eb672562b94d79a75a6/docs/concepts/configuration-files.md
   > If your project depends on a setting introduced in a newer release, use
   > [`required-version`](https://docs.astral.sh/uv/reference/settings/#required-version) to prevent older versions of uv from
   > running without it.
3. **Minor releases may break.** uv bumps the minor version for breaking changes ([uv versioning policy](https://docs.astral.sh/uv/reference/policies/versioning/)), including `uv.lock` schema bumps that older uv rejects. The lock's `revision` field rises on backwards-compatible format changes, which can happen within a minor release. An older uv can still read and install such a lock, but since uv 0.14.0 it refuses to rewrite a project or script lock if that would lower the revision (before 0.14.0 it silently dropped the newer fields). Observed on uv 0.14.0 with `revision = 99` in `uv.lock`: `uv sync --frozen` succeeded, and `uv add six` failed with "The lockfile change would downgrade `uv.lock` from revision 99 to revision 5". Fix it by raising `required-version` and the pinned CI uv (UVP-080) to a uv that supports the revision. Don't use the error hint's `uv lock --refresh`: the next newer uv that writes the lock raises the revision again. Source: https://github.com/astral-sh/uv/blob/5fa93ac02c84eea0a6dd6eb672562b94d79a75a6/docs/concepts/resolution.md
   > Older versions of uv can read and install
   > lockfiles with a newer revision. However, older uv version of uv will reject changing a lockfile
   > with a revision they don't recognize, as they may lose fields from the newer version.

   A floor-only range doesn't stop a contributor on a newer minor from writing a lock an older one can't read; pin the uv version CI installs as well, exactly or through `setup-uv`'s `latest-known`, which moves only when `setup-uv` is updated (UVP-080).

`required-version` makes the floor explicit and machine-checkable.
Bump it as you adopt features that require newer uv.

**How.**

```toml
# pyproject.toml — pin the minimum that supports the features you use
[tool.uv]
required-version = ">=0.5.14"      # baseline (this field itself)

# Bump as you adopt newer features:
# required-version = ">=0.6.0"      # OIDC trusted publishing graduated (UVP-027)
# required-version = ">=0.6.10"     # `uv sync --check` (UVP-015)
# required-version = ">=0.6.15"     # `uv export --format pylock.toml` (UVP-062)
# required-version = ">=0.7.0"      # `uv version` manages project version (UVP-053)
# required-version = ">=0.8.0"      # uv_build is the default init backend (UVP-029); --check exits 1 not 2; `uv version` errors outside a project
# required-version = ">=0.9.17"     # relative `exclude-newer` spans (UVP-075)
# required-version = ">=0.10.0"     # add-bounds, extra-build-dependencies, `uv workspace list` stable (UVP-063, UVP-069, UVP-083)
# required-version = ">=0.11.4"     # `uv lock --upgrade-group` (UVP-070); `UV_MALWARE_CHECK=1` in 0.11.16 (UVP-095)
# required-version = ">=0.12.0"     # bare `uv init` creates packaged src/ layout (UVP-005); `prerelease-package` in 0.12.1 (UVP-086)
# required-version = ">=0.13.0"     # Python 3.15 becomes uv's default managed Python (UVP-050)
```

Combine with the GitHub Actions `setup-uv` `version:` input (UVP-080) or
the container image tag ([UV-001](../../../containers-best-practices/references/uv-python/UV-001--uv-binary-install.md))
to make the floor enforced end-to-end:

```yaml
- uses: astral-sh/setup-uv@c771a70e6277c0a99b617c7a806ffedaca235ff9 # v9.0.0
  with:
    version: "0.13.7"             # ≥ required-version (UVP-080)
    enable-cache: true
```

**When NOT to apply.** Throwaway scripts and prototypes where no team
is involved and the only uv binary is your laptop's. Once a project
has *any* second user (a colleague, CI, a Docker build), set
`required-version`.
