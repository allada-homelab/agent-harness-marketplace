---
type: Best-Practice Rule
title: Augment build dependencies with `extra-build-dependencies` instead of `no-build-isolation-package`
description: Add missing build dependencies with `[tool.uv.extra-build-dependencies]` instead of `no-build-isolation-package`.
tags: [dependencies, compatibility]
x-bp-when: uv-settings
x-bp-requires: uv>=0.10.0
---

**What.** When a source distribution fails to build because its build
backend needs a package it does not declare (`cython`, `torch`), add
that package to the build's isolated environment with
`[tool.uv.extra-build-dependencies]` rather than disabling build
isolation for it with `no-build-isolation-package`.

**Why.** The uv docs recommend "augmenting the build dependencies
rather than disabling build isolation entirely, as the latter approach
requires that the build dependencies are installed in the project
environment _prior_ to installing the package itself, which can lead to
more complex installation steps, the inclusion of extraneous packages
in the project environment, and difficulty in reproducing the project
environment in other contexts"
([build isolation docs](https://docs.astral.sh/uv/concepts/projects/config/#build-isolation)).
With `no-build-isolation-package`, `cython` and `setuptools` become
runtime dependencies of your project only so that one package can be
built.

**How.**

```toml
[project]
dependencies = ["cchardet", "deepspeed", "torch"]

[tool.uv.extra-build-dependencies]
cchardet = ["cython"]
# build against the same torch the project installs
deepspeed = [{ requirement = "torch", match-runtime = true }]
```

**When NOT to apply.** Projects below uv 0.10.0, where
`extra-build-dependencies` is a preview feature. Packages whose build
must see the project environment itself rather than a pinned build
dependency; disable isolation for those and declare their build
dependencies explicitly.
