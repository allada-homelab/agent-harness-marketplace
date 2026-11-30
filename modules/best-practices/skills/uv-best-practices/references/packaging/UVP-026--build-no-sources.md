---
type: Best-Practice Rule
title: "Pre-publish sanity check: `uv build --no-sources`"
description: Build the distributions you publish with `uv build --no-sources` (it checks `build-system.requires` only), and smoke-install the wheel with `uv run --isolated --no-project --with dist/*.whl` to catch runtime deps that only `[tool.uv.sources]` can find.
tags: [packaging, publishing, testing]
x-bp-when: publish
---

**What.** Build the distributions you publish with `--no-sources`, so
the build ignores `[tool.uv.sources]` the way every other build
frontend (`pypa/build`, pip) does.

```bash
# normal local build: resolves build-system.requires through [tool.uv.sources]
uv build

# the build to publish: pretends [tool.uv.sources] doesn't exist
uv build --no-sources
```

`--no-sources` checks the **build** dependencies
(`[build-system] requires`). It does not check runtime dependencies:
`[project.dependencies]` are written to the wheel as plain
`Requires-Dist` lines and are not resolved by `uv build`. To check
those, install the built wheel in an isolated environment (the smoke
test in UVP-027's workflow).

**Why.** `[tool.uv.sources]` is uv-specific development metadata. uv's
docs: "By default, `uv build` respects `tool.uv.sources` when resolving
build dependencies from the `build-system.requires` section … When
publishing a package, we recommend running `uv build --no-sources` to
ensure that the package builds correctly when `tool.uv.sources` is
disabled, as is the case when using other build tools, like
`pypa/build`."

Concrete failure mode: `[build-system] requires` lists a build plugin
that only `[tool.uv.sources]` can find (a git URL or a sibling path).
`uv build` succeeds locally. The published sdist then fails to build on
every consumer that installs from source, because their frontend looks
the plugin up on the index. Checked with uv 0.13.7: the same project
built with `uv build` (exit 0) and failed with `uv build --no-sources`
(exit 2, "Failed to resolve requirements from `build-system.requires`").

The runtime side is a different gap. A dependency that only
`[tool.uv.sources]` can find (`internal-lib = { git = "ssh://..." }`)
ships as a bare `Requires-Dist: internal-lib`. A consumer's installer
looks that name up on its index and fails, or installs a different
package with the same name (the dependency-confusion vector UVP-025
covers on the consumer side). `uv build --no-sources` still succeeds
here; installing the wheel with
`uv run --isolated --no-project --with dist/*.whl …` fails and shows it.

See the [uv package guide](https://docs.astral.sh/uv/guides/package/#building-your-package).

**How.**

```yaml
# CI release job: the --no-sources build is the one you publish
- name: Build
  run: uv build --no-sources
- name: Smoke test (wheel) — catches source-only runtime dependencies
  run: uv run --isolated --no-project --with dist/*.whl tests/smoke_test.py
```

```yaml
# Or as a separate "release-readiness" check on every PR to main
jobs:
  release-readiness:
    runs-on: ubuntu-24.04
    permissions:
      contents: read
    steps:
      - uses: actions/checkout@<40-char-commit-sha> # v5.0.0
        with: { persist-credentials: false }
      - uses: astral-sh/setup-uv@c771a70e6277c0a99b617c7a806ffedaca235ff9 # v9.0.0
        with:
          version: "0.13.7"
      - name: Build without [tool.uv.sources]
        run: uv build --no-sources
      - name: Install the wheel in isolation
        run: uv run --isolated --no-project --with dist/*.whl tests/smoke_test.py
```

If either step fails, fix the underlying issue rather than bypassing
the check. The fix is typically one of:

- **Convert a git or path dep to a published dep.** Publish `internal-lib` to your private registry and depend on it normally. Document the private index for consumers (UVP-025).
- **Vendor the dep.** For small utilities, copy the code into your package.
- **Make the dep optional.** Move it from `[project.dependencies]` into an optional extra that only consumers who have access to the private index will install.

**When NOT to apply.** Internal-only packages that won't be published
to public PyPI — when your "consumers" are the same team that has
access to the private indexes you've configured. The rule kicks in
the moment a package is published anywhere external consumers can
install from.
