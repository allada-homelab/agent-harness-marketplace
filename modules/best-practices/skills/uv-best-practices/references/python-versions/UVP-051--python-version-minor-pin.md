---
type: Best-Practice Rule
title: Pin the *minor* version in `.python-version` (`3.12`), not the *patch* (`3.12.7`)
description: Pin the *minor* version in `.python-version` (`3.12`), not the patch or a uv-only request format.
tags: [versioning, pinning]
---

**What.** Write `3.12` in `.python-version`, not `3.12.7`. uv will
auto-select a patch release within the pinned minor.

**Why.** Two opposite failures from the wrong pinning level:

1. **Pinning the patch (`3.12.7`)** — every security release of CPython (which happen monthly) leaves your project on an older, vulnerable Python until someone manually bumps `.python-version`. The pin is *too tight*; you've opted out of free security updates.
2. **Pinning the major only (`3`)** — uv could legitimately pick Python 3.10 or 3.14. Resolution differs across minors (different stdlib, different syntax support); your lockfile becomes ambiguous. The pin is *too loose*.

Pinning the minor (`3.12`) is the sweet spot: patch upgrades flow
in transparently, and the resolution stays stable across patches.
uv's docs draw the same line: "uv allows transparently upgrading
Python versions to the latest patch release ... uv does not allow
transparently upgrading across minor Python versions ... because
changing minor versions can affect dependency resolution"
([docs](https://docs.astral.sh/uv/concepts/python-versions/#upgrading-python-versions)).

**How.** Each block below is the whole `.python-version` file. Keep
annotations out of it: uv rejects a trailing comment ("Ignoring
unsupported Python request `3.12  # good` in version file") and falls
back to another interpreter. A `#` comment on its own line is fine.

Good — minor pin:

```
3.12
```

Bad — too tight, freezes security:

```
3.12.7
```

Bad — platform-specific, breaks on macOS:

```
cpython-3.12.7-linux-x86_64-gnu
```

The same goes for any uv-only request format (`cpython@3.12`, a
specifier such as `>=3.12`): uv accepts it, but the docs recommend a
plain version number "for interoperability with other tools" such as
pyenv and `actions/setup-python`
([docs](https://docs.astral.sh/uv/concepts/python-versions/#python-version-files)).

For exact reproducibility (e.g. in deploys where you genuinely
need the patch pinned), do it via your deploy infrastructure (Docker
base image pinned to `python:3.12.7-slim@sha256:...`), not via
`.python-version`. `uv.lock` records `requires-python`, not an
interpreter patch.

**When NOT to apply.** Two cases:

1. **Pre-release Python testing.** When testing against `3.14.0rc1`, you may need the full version string to disambiguate from `3.14.0rc2`. Use the full string, then drop back to `3.14` once it ships stable.
2. **Compliance-driven pinning.** Some regulated environments require exact patch pinning for traceability. Do it in deploy config (`Dockerfile`, infra-as-code), not in `.python-version`.
