---
type: Best-Practice Rule
title: Name the package after its directory; no `util`/`common` grab-bags
description: Name the package after its directory; no `util`/`common`/`helpers` grab-bags.
tags: [code-review]
---

**What.** A package's name is the last segment of its import path — name it
after the directory it lives in, and name the directory for what the package
*does*. Never create export-surface grab-bags called `util`, `common`,
`helpers`, or `misc`.

**Why.** Go code is read through the selector: `users.Store` tells a reader
what `Store` is because `users` narrows the noun. A `util.Wrapper(...)` call
carries no meaning and the package accumulates unrelated code — every refactor
splits its home between the grab-bag and the real destination, and new
contributors drop things in without a second thought. Cheap names make the
surface area unbounded.

**How.**

```go
// directory store/, file store.go
package store

func New(db *sql.DB) *Store { ... }
```

```go
// WRONG — a grab-bag gives readers no signal
package util

func Wrapper(s string) string { ... }
func StripHTMLTags(s string) string { ... }   // unrelated concern, parked here
```

If you can't name the package after a responsibility, split it until you can.

**When NOT to apply.** One local file with unexported helpers inside an
existing package (e.g. `stringutil.go` with only lowercase funcs) is normal
and fine — the rule targets *exported* grab-bag packages. It does not mean
every helper must become its own package; it means the package boundary should
carry meaning.
