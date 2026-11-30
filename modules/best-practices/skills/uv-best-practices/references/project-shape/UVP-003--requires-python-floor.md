---
type: Best-Practice Rule
title: "`requires-python` is a floor (`\">=3.X\"`), never an upper-bounded range"
description: "`requires-python` is a floor (`\">=3.X\"`); uv ignores dependency upper bounds, and only a single-minor app pin like `==3.13.*` is an exception."
tags: [compatibility, versioning]
---

**What.** Set `requires-python` to a lower bound only:
`requires-python = ">=3.12"`. Don't write `">=3.12,<3.13"` or
`">=3.12,<4.0"`.

**Why.** An upper bound on `requires-python` is *strongly* user-hostile:

- **It does not stop use on a newer Python.** Adding an upper bound to a project that had none does not prevent it from being used on a too-recent Python: instead of failing, a resolver picks an older release without the bound ([uv resolver internals](https://docs.astral.sh/uv/reference/internals/resolver/#requires-python)). Users on the newer Python silently get your stale release instead of your fix.
- **uv ignores it on dependencies.** When your package is someone else's dependency, uv considers only the lower bound of its `requires-python`: `>=3.8, <4` is treated as `>=3.8` ([uv resolution docs](https://docs.astral.sh/uv/concepts/resolution/#universal-resolution)). The cap protects nobody who installs with uv.
- **It rarely buys what people think it does.** People add `<4.0` "for safety", but uv locks one universal resolution for the whole declared `requires-python` range, not just the Python that is running, so the cap makes nothing safer; it only blocks future Pythons for tools that honor it.

The argument *for* an upper bound is sometimes "I haven't tested 3.14
yet." That belongs in a CHANGELOG note or a CI matrix, not in
`requires-python`. See the [Henry Schreiner write-up](https://iscinumpy.dev/post/bound-version-constraints/)
on why upper bounds on Python versions are an antipattern.

**How.**

```toml
[project]
name = "myapp"
requires-python = ">=3.12"          # good
# requires-python = ">=3.12,<3.14"  # bad — caps users
# requires-python = "~=3.12"        # bad — same problem (`~=3.12` means `>=3.12, ==3.*`: caps the major)
```

If you discover your package genuinely doesn't work on a new Python,
release a patch version that *caps the broken dependency*, not
`requires-python`.

**When NOT to apply.** An application (never a library) that deploys
to exactly one Python minor version may pin it, e.g.
`requires-python = "==3.13.*"`. This is the one upper bound uv
honors: it prunes wheels outside the range (e.g. `cp312`, `cp314`)
from `uv.lock` in a post-processing step, without changing the
resolution itself
([uv resolver internals](https://docs.astral.sh/uv/reference/internals/resolver/#requires-python)).
A platform with a hard runtime version (AWS Lambda runtime, App Engine
standard) that you don't want to bake into the project can instead pin
via deploy config / `.python-version` (UVP-050).
