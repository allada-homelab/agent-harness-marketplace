---
type: Best-Practice Rule
title: Pin dependency hashes and verify them in CI
description: Pin dependency hashes (`uv lock`, or `--generate-hashes` for pip) and verify them with `uv sync --locked` / `--require-hashes` in CI to blunt substitution attacks.
tags: [supply-chain, pinning, ci]
---

**What.** Pin cryptographic hashes for your dependencies — `uv lock`
records them automatically; pip needs `--generate-hashes` — and verify
them at install time (`uv sync --locked`, or pip `--require-hashes`) in
CI and production builds. Use `--locked`, not `--frozen`: `--frozen`
skips the up-to-date check, so dependency changes not yet locked are
silently left out (see UVP-032).

**Why.** PyPI supply-chain attacks (typosquatting, dependency confusion,
compromised maintainer accounts) have risen. Hash verification ensures
the artifact you install is bit-for-bit the one you locked, so a tampered
or substituted package on the index fails the install instead of shipping
silently. This pairs with PY-077 (CVE scanning): hashes stop
*substitution*, pip-audit/`uv audit` catch *known-vulnerable* pinned
versions.

**How.**

```bash
# uv: the lockfile carries hashes; verify on install
uv sync --locked                 # CI / production; fails if uv.lock is stale

# pip alternative
pip install --require-hashes -r requirements.txt   # generated with --generate-hashes
```

Commit the lockfile; use the `--locked`/require-hashes form in CI, not just
locally.

**When NOT to apply.** Throwaway scripts and local experiments don't need
it. For any deployed service or published artifact, pin and verify.
