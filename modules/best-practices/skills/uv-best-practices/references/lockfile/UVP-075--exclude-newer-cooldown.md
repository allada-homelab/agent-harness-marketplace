---
type: Best-Practice Rule
title: Set a relative `exclude-newer` as a resolver-side release cooldown
description: Set a relative `exclude-newer` (`"7 days"`) as a resolver-side release cooldown, match the Dependabot/Renovate cooldown to it, and opt out an index that has no upload times per index.
tags: [supply-chain, lockfile]
x-bp-requires: uv>=0.9.17
generated: {by: "process:rules-sweep", at: "2026-12-21T11:26:18.713066Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T11:26:18.713066Z", x-bp-against: "uv 0.14.0 (5fa93ac02c84)"}
sources:
  - {id: "uv-resolution", resource: "https://github.com/astral-sh/uv/blob/5fa93ac02c84eea0a6dd6eb672562b94d79a75a6/docs/concepts/resolution.md"}
  - {id: "uv-changelog-0-14", resource: "https://github.com/astral-sh/uv/blob/5fa93ac02c84eea0a6dd6eb672562b94d79a75a6/CHANGELOG.md"}
---

**What.** Set `[tool.uv] exclude-newer` to a relative duration
(`"7 days"`, `"1 week"`, or ISO 8601 `"P7D"`) so `uv lock` ignores any
distribution uploaded within that window. uv records the window in
`uv.lock` as `exclude-newer-span`, not as a computed date, so the lock
stays valid as time passes. Use `exclude-newer-package` to exempt a
single package (for example, an urgent security fix) without dropping
the cooldown for everything else.

**Why.** Malicious and broken releases are usually caught and yanked
within hours to days of upload. Hijacked-maintainer releases such as
`ultralytics` 8.3.41 (December 2024) were live for roughly a day.
A bot cooldown (REPO-002) only delays *the PR the bot opens*. A
developer running `uv add` or `uv lock --upgrade` by hand still
resolves to a release minutes old. `exclude-newer` puts the same
cooldown in the resolver, so every path to a new version honours it.
A fixed date (`"2026-09-01T00:00:00Z"`) does the same job but has to be bumped
by hand, so it becomes a stale cap nobody remembers to move.

The two cooldowns must match. If the bot's is shorter, it opens
upgrade PRs to versions that `uv lock` cannot select yet. uv's
[Dependabot](https://docs.astral.sh/uv/guides/integration/dependabot/#dependency-cooldown)
and [Renovate](https://docs.astral.sh/uv/guides/integration/renovate/#dependency-cooldown)
guides recommend setting the bot's cooldown to the same window.

**How.**

```toml
# pyproject.toml
[tool.uv]
exclude-newer = "7 days"
# Escape hatch for a single urgent upgrade; remove once it ages past the window.
exclude-newer-package = { cryptography = "2026-10-03T00:00:00Z" }
```

An absolute `exclude-newer` or `exclude-newer-package` value in
`pyproject.toml` or `uv.toml` must be an RFC 3339 timestamp with a UTC
offset, such as `2026-10-03T00:00:00Z`. A bare date (`"2026-09-01"`) or an
offset-less datetime was read in the system time zone, so the cutoff
differed between machines and CI. Since uv 0.14.0 uv warns about such a
value and the warning's hint gives the equivalent `Z` timestamp that
keeps the current cutoff; `--preview-features local-date-exclude-newer`
turns the warning into an error, and upstream says a future uv will error
on it. Dates on the command line and in `UV_EXCLUDE_NEWER` are unaffected.
Observed on uv 0.14.0: `exclude-newer = "2026-09-01"` in `[tool.uv]` printed
"The `exclude-newer` value `2026-09-01` in your configuration has no UTC
offset" with the hint "Use `2026-09-02T04:00:00Z` to keep this cutoff"
(the hint reflects the machine's time zone) and `uv lock` still exited 0.
Source: https://github.com/astral-sh/uv/blob/5fa93ac02c84eea0a6dd6eb672562b94d79a75a6/docs/concepts/resolution.md
> In configuration files, uv warns when a date or datetime in `exclude-newer` or
> `exclude-newer-package` has no UTC offset. The cutoff depends on the system time zone, so uv
> suggests an equivalent UTC timestamp you can use to keep the cutoff consistent across machines.

To exempt a package from the cooldown entirely, use `false` instead of
a date (uv>=0.9.25): `exclude-newer-package = { cryptography = false }`.

Match the bot to the window. For `exclude-newer = "7 days"`, set
Dependabot's `cooldown.default-days: 7` (REPO-002), or Renovate's
`minimumReleaseAge: "1 week"`:

```json5
// renovate.json5
{
  packageRules: [{ matchDatasources: ["pypi"], minimumReleaseAge: "1 week" }],
}
```

A global `exclude-newer` needs the PEP 700 `upload-time` field on every
file. A file from an index that does not provide it is treated as
unavailable
([reproducible resolutions](https://docs.astral.sh/uv/concepts/resolution/#reproducible-resolutions)).
PyPI provides it; many private indexes do not. Opt such an index out,
or give it its own window. This per-index setting is
`uv>=0.11.5 (preview: index-exclude-newer)`: uv 0.13.7 prints
"Setting `exclude-newer` on configured indexes is experimental" when a
package resolves through that index, unless you pass
`--preview-features index-exclude-newer`.

```toml
[[tool.uv.index]]
name = "internal"
url = "https://internal.example.com/simple"
exclude-newer = false   # or its own window, e.g. "1 day"
```

What uv writes to the lockfile (uv 0.13.7):

```toml
[options]
exclude-newer = "0001-01-01T00:00:00Z" # This has no effect and is included for backwards compatibility when using relative exclude-newer values.
exclude-newer-span = "P7D"
```

`uv lock --check` passes against that lock while the setting is
unchanged. Changing the setting (for example to an absolute date)
makes `--check` fail with "Resolving despite existing lockfile due to
removal of exclude newer span", so the lockfile gate (UVP-015) catches
a config edit that wasn't re-locked.

**When NOT to apply.** When a project has to adopt same-day releases
(for example, it is the first consumer of a sibling package published
from the same CI run). Exempt that package with `exclude-newer-package`
rather than dropping the cooldown. For a trusted private index that
does not publish upload times, opt that index out with
`[[tool.uv.index]] exclude-newer = false` instead of dropping the
global cooldown.
