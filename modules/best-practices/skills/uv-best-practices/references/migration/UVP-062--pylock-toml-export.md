---
type: Best-Practice Rule
title: Prefer `uv export --format pylock.toml` over `requirements.txt` when downstream supports PEP 751
description: Prefer `uv export --locked --format pylock.toml` over `requirements.txt` when downstream supports PEP 751 (`pip>=26.1`); keep `uv.lock` as the project lock.
tags: [lockfile, compatibility]
x-bp-when: requirements-files
---

**What.** [PEP 751](https://peps.python.org/pep-0751/) defines
`pylock.toml` as a standard, tool-neutral lockfile format. uv supports
exporting to it since 0.6.15:

```bash
uv export --locked --format pylock.toml --no-dev -o pylock.toml
```

When the downstream tool (a CI gate, a deploy step, another package
manager) understands `pylock.toml`, prefer it over `requirements.txt`.
Same "generate, don't commit" rule as [UVP-014](../lockfile/UVP-014--no-requirements-with-lock.md) applies.

`pylock.toml` does **not** replace `uv.lock`. Keep `uv.lock` as the
project's lockfile; export `pylock.toml` only as an interchange
artifact for consumers.

**Why.** `pylock.toml` is a structural upgrade over `requirements.txt`:

1. **Standard TOML, hashes mandatory.** Every entry has a content hash, package source URL, and Python/platform markers. `requirements.txt` has all of this as ad-hoc text the consumer's tool has to parse heuristically; `pylock.toml` is a real schema you can validate.
2. **Multi-Python / multi-platform in one file.** A single `pylock.toml` can express "on Linux+3.12 use these versions, on macOS+3.13 use those." `requirements.txt` requires one file per target or messy marker syntax. For libraries / CLIs distributed across platforms, this is significant.
3. **Tool-neutral by design.** pip 26.1+ installs from `pylock.toml` via `pip install -r pylock.toml` (experimental in pip; pip 25.1 added only the `pip lock` writer, and pip ≤26.0 rejects the file as an invalid requirements file). Other resolvers (Poetry, PDM) are adopting it. uv's own export round-trips correctly. The format is no longer "the uv format" or "the pip format" — it's *the* format, when downstream tooling has caught up.

The blocker in 2026 is still **adoption gaps in deploy targets**:

- AWS Lambda's `pip install -r requirements.txt` path doesn't yet consume `pylock.toml`.
- Google App Engine, Heroku-style PaaS — same.
- Older self-hosted private registries / proxies that read requirements files.

For *those* targets, [UVP-014](../lockfile/UVP-014--no-requirements-with-lock.md) (`requirements.txt`) is still correct.
For modern targets — `pip install` ≥ 26.1, Nix's Python infra, most
new tooling — `pylock.toml` is preferred.

Critically, **do not replace `uv.lock` with `pylock.toml`**. The PEP
intentionally doesn't capture everything uv encodes (per-fork
resolution, conflict markers from UVP-016, source-of-truth metadata
for git deps, workspace member topology). A round-trip
`uv.lock → pylock.toml → uv.lock` is lossy.

**How.**

```yaml
# .github/workflows/deploy.yml — pylock-aware target
- name: Export pylock.toml for deploy
  run: |
    uv export --locked --format pylock.toml \
      --no-dev \
      --no-emit-project \
      -o pylock.toml
- name: Install into deploy artifact via pip ≥26.1
  run: |
    pip install --target ./package -r pylock.toml
```

For platforms still on `requirements.txt`, generate both as needed:

```yaml
- name: Export pylock.toml (preferred)
  run: uv export --locked --format pylock.toml --no-dev -o pylock.toml
- name: Export requirements.txt (fallback for Lambda)
  run: uv export --locked --format requirements.txt --no-hashes --no-dev -o requirements.txt
```

`pylock.toml` from `uv export` always includes hashes. uv 0.13.7
accepts `--no-hashes` with `--format pylock.toml`, but the output
still has every hash, so do not rely on the flag here.

If you must commit a `pylock.toml` (some CI gates), generate it with
`--no-header` (the default header records the `-o` path) and verify
it matches the lockfile on every PR:

```yaml
# committed with: uv export --locked --format pylock.toml --no-dev --no-header -o pylock.toml
- name: Check pylock.toml is current
  run: |
    uv export --locked --format pylock.toml --no-dev --no-header \
      | diff pylock.toml - || \
      { echo "pylock.toml is stale; regenerate with 'uv export'"; exit 1; }
```

**When NOT to apply.** Deploy targets that don't yet understand
`pylock.toml` — Lambda, older PaaS, anything pinned to a pre-26.1
pip. For those, stay on [UVP-014](../lockfile/UVP-014--no-requirements-with-lock.md) (`requirements.txt`) until the
target catches up.
