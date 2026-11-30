---
type: Best-Practice Rule
title: Bound lockfile platform scope with `environments` / `required-environments`
description: Bound lockfile platform scope with `environments` / `required-environments`; markers disjoint, macOS baseline with `==`, libc via `minimum-libc-version`.
tags: [lockfile, compatibility]
x-bp-when: uv-settings
---

**What.** Two `[tool.uv]` settings shape which platform/Python
combinations appear in `uv.lock`: `environments` *restricts* the lock to
the listed PEP 508 markers (shrink it), while `required-environments`
*guarantees* wheels are resolved for the listed platforms even if the
current machine doesn't need them (catch gaps early).

**Why.** Without `environments`, uv builds a universal lock spanning
every platform in `requires-python`'s range — bloat for a service that
only ships on Linux x86-64. Without `required-environments`, a Linux CI
job won't notice that a wheel-only dependency (no sdist, like PyTorch)
has no macOS-arm64 wheel until someone deploys there and the install
fails, instead of CI catching it.

Three traps in writing the markers
([uv resolution docs](https://docs.astral.sh/uv/concepts/resolution/#required-environments)):

1. **`environments` entries must be disjoint.** `sys_platform == 'darwin'` and `sys_platform == 'linux'` are fine; `sys_platform == 'darwin'` and `python_version >= '3.9'` overlap, and `uv lock` fails with `error: Supported environments must be disjoint`.
2. **Pin a macOS baseline with `==`, not a range.** In `required-environments`, a `platform_release >= '24.0.0'` range can be satisfied by a wheel that supports only a newer macOS. Use `platform_release == '24.0.0'` (Darwin 24 = macOS 15) to require coverage at the baseline; wheels for newer releases are still kept in the lock.
3. **Markers can't express libc.** To require Linux wheels that run on an older glibc or on musl, add `minimum-libc-version` (`uv>=0.12.17 (preview: minimum-libc-version)`) alongside a `required-environments` entry per Linux architecture. A libc you omit is not required. Without `preview-features = ["minimum-libc-version"]`, `uv lock` warns that the setting is experimental.

**How.**

```toml
# restrict (service that only runs on Linux)
[tool.uv]
environments = ["sys_platform == 'linux'"]

# or guarantee specific targets always resolve
[tool.uv]
required-environments = [
  "sys_platform == 'darwin' and platform_machine == 'arm64'",
  "sys_platform == 'linux' and platform_machine == 'x86_64'",
]

# and require Linux wheels that run on glibc 2.31 (preview)
[tool.uv]
preview-features = ["minimum-libc-version"]
required-environments = [
  "sys_platform == 'linux' and platform_machine == 'x86_64'",
  "sys_platform == 'linux' and platform_machine == 'aarch64'",
]
minimum-libc-version = { glibc = "2.31" }
```

**When NOT to apply.** Don't set `environments` on a *published library*
— contributors on any platform need a universal lock. Use it for
apps/services with a known deploy target; reach for `required-environments`
when CI and production run on different platforms.
