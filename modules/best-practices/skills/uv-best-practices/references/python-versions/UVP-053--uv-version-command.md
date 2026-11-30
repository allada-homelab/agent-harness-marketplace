---
type: Best-Practice Rule
title: "`uv version` manages the project version (uv 0.7+); use `uv self version` for the binary"
description: "`uv version` manages the project version (uv 0.7+); use `uv self version` for the binary."
tags: [versioning]
---

**What.** As of uv 0.7.0, `uv version` reports and modifies the
**project's** version field in `pyproject.toml`. The previous
behavior — printing the uv binary's own version — moved to
`uv self version`. Since uv 0.8.0, running `uv version` *outside* a
project is a **hard error** — the 0.7.x fallback (print the binary
version with a deprecation warning) was removed, so any script that
relied on it now fails outright rather than misbehaving quietly.

```bash
uv version                       # prints project version (e.g. "0.3.4")
uv version 1.0.0                 # sets project version to 1.0.0
uv version --bump patch          # 0.3.4 → 0.3.5
uv version --bump minor          # 0.3.4 → 0.4.0
uv version --bump major          # 0.3.4 → 1.0.0

uv self version                  # prints uv binary version
uv self update                   # updates the binary
```

**Why.** Pre-0.7 scripts, Makefiles, and CI steps that used
`uv version` to print or assert the uv binary version silently broke
on the upgrade. The command kept working but started producing the
*project* version instead — same exit code, different output. Two
real failure modes:

1. **CI version-gate breaks silently.** A script that did `[[ "$(uv version)" =~ "0.5" ]] || exit 1` (intended to verify uv ≥ 0.5) now compares against the project's version, almost certainly passing or failing for the wrong reason. The gate provides false confidence.
2. **Makefile / release scripts overwrite the project version.** A Makefile snippet `uv version > VERSION` previously wrote the uv binary version into a `VERSION` file. After 0.7 it writes the *project* version — same command, completely different semantics. If the project version was already what you wanted in `VERSION`, the bug is invisible until you upgrade uv across releases and notice the file stopped updating.

The fix is two-fold:
- Replace any "check uv binary" usage with `uv self version`.
- Pin a uv floor via `[tool.uv] required-version = ">=0.7.0"` (UVP-008) so the meaning of `uv version` is unambiguous for everyone who touches the project.

**How.**

```bash
# release workflow — bump the project version, tag, build, publish
uv version --bump minor          # writes new version to pyproject.toml
new_version="$(uv version --short)"
git add pyproject.toml uv.lock
git commit -m "Release v${new_version}"
git tag "v${new_version}"
uv build --no-sources            # UVP-026
uv publish

# verify the uv binary is recent enough (CI guard)
uv self version                  # e.g. "uv 0.13.7"
```

For projects using `[project] dynamic = ["version"]` (e.g.
`setuptools-scm` or `hatch-vcs` reading git tags), `uv version` cannot
rewrite a static field — setting via `uv version 1.0.0` errors with a
message explaining that the project uses dynamic versioning; bump the
underlying tag or dynamic source instead.

**When NOT to apply.** Two cases:

1. **Pre-0.7 uv binaries**, where `uv version` is still the binary version. Those installs should upgrade; until then, treat `uv version` as the binary command and use a different mechanism (read `pyproject.toml`) for the project version.
2. **Dynamic version projects.** Where the version is computed from git or another source, `uv version --bump` doesn't apply; bump the source (the tag, the file) instead.
