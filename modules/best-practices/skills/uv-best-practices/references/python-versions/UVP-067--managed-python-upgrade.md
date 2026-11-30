---
type: Best-Practice Rule
title: Keep managed interpreters patched with `uv python upgrade`
description: Upgrade uv first, then keep managed interpreters patched with `uv python upgrade`; venvs created with an explicit patch are not auto-upgraded.
tags: [supply-chain, versioning]
x-bp-requires: uv>=0.10.0
---

**What.** `uv python upgrade` (stable since uv 0.10.0) upgrades a managed
CPython install to the latest patch within its minor version and
**auto-upgrades the virtual environments** that use it through the
minor-version link. Two kinds of venv are not upgraded
([docs](https://docs.astral.sh/uv/concepts/python-versions/#upgrading-python-versions)):

- one created with an explicit patch, e.g. `uv venv -p 3.12.15`;
- one created from a canonicalized interpreter path, where another
  tool resolved the `cpython-3.12-…` minor-version link to the
  patch directory behind it.

**Why.** A managed Python installed on first `uv python install`/`pin`
stays at whatever patch was current then. CPython security fixes ship in
patch releases (3.12.5 → 3.12.6 for a CVE), so without upgrading, a
developer machine silently runs a vulnerable interpreter. The
upgrade-plus-venv-auto-upgrade makes it one command instead of a manual
reinstall-and-recreate.

The patches a uv binary can install are fixed at its release: "The
available Python versions are frozen for each uv release. To install
new Python versions, you may need to upgrade uv"
([docs](https://docs.astral.sh/uv/concepts/python-versions/#installing-a-python-version)).
A pinned uv (`required-version`, the `setup-uv` `version` input, a
`ghcr.io/astral-sh/uv:<version>` image) therefore caps the patch
`uv python upgrade` can deliver. The uv 0.13.5 release notes give the
same order for its CPython security builds: "After upgrading uv, run
`uv python upgrade`."

**How.** Upgrade uv first, then the interpreters:

```bash
uv self update             # or bump the pinned uv version
uv python upgrade 3.12     # bump 3.12.x to the latest 3.12 patch
uv python upgrade          # all managed versions
```

Recreate any venv that was created with an explicit patch; it stays
on the old one.

**When NOT to apply.** System Python (not uv-managed) — `uv python
upgrade` doesn't touch it. Compliance environments that must control the
exact installed patch should manage the installer separately and set
`UV_PYTHON_DOWNLOADS=never` (UVP-052).
