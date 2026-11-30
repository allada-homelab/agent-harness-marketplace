---
type: Best-Practice Rule
title: Scope pre-releases with `prerelease-package`, not a global `prerelease = "allow"`
description: Scope pre-releases with `prerelease-package = { foo = "allow" }`, not a global `prerelease = "allow"`.
tags: [dependencies, pinning]
x-bp-when: uv-settings
x-bp-requires: uv>=0.12.1
---

**What.** When one dependency needs a pre-release, allow it for that
package only with `[tool.uv] prerelease-package = { <name> = "allow" }`.
Don't set the global `prerelease = "allow"`.

**Why.** With `prerelease = "allow"`, uv considers pre-releases for
every package without preferring stable versions first
([pre-release handling](https://docs.astral.sh/uv/concepts/resolution/#pre-release-handling)).
A transitive dependency then locks to its newest alpha or release
candidate, even though nothing in the project asked for it. For example,
a project that depends only on `djangorestframework`, locked with
`prerelease = "allow"` and `exclude-newer = "2023-09-25T00:00:00Z"`,
gets `django` 5.0a1. With the package-scoped setting, it gets `django`
4.2.5. The default, `if-necessary`, already falls back to a pre-release
when no stable version satisfies the constraints.

**How.**

```toml
# pyproject.toml
[tool.uv]
prerelease-package = { foo = "allow" }
```

uv prefers the versions already in `uv.lock`. Narrowing the setting
does not remove pre-releases that the global `allow` already locked.
Re-lock them with `uv lock --upgrade-package <name>`, or with
`uv lock --upgrade`.

**When NOT to apply.** A project that tests against the next release of
its whole stack on purpose, for example a scheduled pre-release CI job.
There, pass `--prerelease allow` on that job's command line instead of
committing it to `[tool.uv]`.
