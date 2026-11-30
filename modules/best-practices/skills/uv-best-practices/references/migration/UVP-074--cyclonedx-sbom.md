---
type: Best-Practice Rule
title: Generate a CycloneDX SBOM with `uv export --format cyclonedx1.5`
description: Generate a CycloneDX SBOM with `uv export --locked --format cyclonedx1.5`.
tags: [supply-chain]
x-bp-when: publish
x-bp-requires: "uv>=0.9.11 (preview: sbom-export)"
---

**What.** Since uv 0.9.11, `uv export --format cyclonedx1.5` emits a
CycloneDX v1.5 Software Bill of Materials from the resolved lockfile.
It is still **experimental** in uv 0.13.7: without
`--preview-features sbom-export` it warns that the format "may change
without warning". This is
distinct from `pylock.toml` (UVP-062): a lockfile is for *reproducible
installs*; an SBOM is for *attestation and audit* (CVE scanning, license
inventory, SBOM-aware deploy gates).

**Why.** Supply-chain compliance regimes (SLSA, CRA, US EO 14028)
increasingly require a build-time SBOM. Generating it from `uv.lock` is
the most accurate source — it covers the full resolved graph including
exact transitive versions — and being first-party it doesn't depend on a
separate scanner that might misparse uv's lock format.

**How.**

```bash
uv export --locked --format cyclonedx1.5 --preview-features sbom-export --no-dev -o sbom.json   # CI artifact
```

**When NOT to apply.** Projects with no supply-chain compliance
requirement and no consumer for the artifact — generating an SBOM nobody
reads just adds CI time.
