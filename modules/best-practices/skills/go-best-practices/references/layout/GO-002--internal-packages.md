---
type: Best-Practice Rule
title: Put private implementation under `internal/`
description: Put private implementation under `internal/`; only public API lives above it.
tags: [packaging]
---

**What.** Packages that must not be imported from outside belong under an
`internal/` directory. Go enforces the boundary at compile time: code under
`internal/` is importable only by packages rooted at its parent directory.
Keep the public, importable API above `internal/`.

**Why.** Without `internal/`, "don't import this" is only a naming convention —
every package in your module (and any consumer who vendors or forks it) can
reach into the implementation. That turns a normal refactor of internals into
a public API break, and it silently grows your supported surface for zero
benefit. The compiler converts the convention into a hard, cheap boundary.

**How.**

```
acme.com/widget/
├── widget.go        # public API — clients import this package
└── internal/
    ├── store/       # importable only from acme.com/widget/ and below
    └── client/
```

**When NOT to apply.** Libraries that intentionally expose sub-packages keep
them public — `internal/` is for things that would break if someone depended
on them. `cmd/*` binaries have nobody importing them, so `internal/` buys
little there. Private repos still get value: the boundary outlives the repo
(open-source later, or another team starts consuming the package path).
