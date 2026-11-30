---
type: Best-Practice Rule
title: Match with `errors.Is` / `errors.AsType`, never `==`
description: Match with `errors.Is` / `errors.AsType`, never `==` (fall back to `errors.As` on Go < 1.26).
tags: [error-handling]
x-bp-requires: go>=1.26
---

**What.** Test for a specific error *value* (sentinel) with
`errors.Is(err, sentinel)` and for a specific error *type* with
`errors.AsType[E](err)`, whose type argument names the target type and which
returns the match and a bool. Comparing `err == sentinel` only works when the
function you called returned exactly that value, unwrapped.

**Why.** The moment any layer adds context with `%w` (GO-004) — which is the
recommended pattern everywhere — `==` starts returning false for the same
logical condition, silently. `errors.Is`/`errors.AsType` walk the whole wrap
chain. A typical break shows up as "404 handling stopped working" right after
someone "improved" error messages, and nobody notices until a user hits the
wrong branch. `errors.AsType` also eliminates the `var target *T` declaration
and type-mismatch mistakes that `errors.As(err, &target)` invited (the Go
docs say "For most uses, prefer AsType").

**How.**

```go
if errors.Is(err, sql.ErrNoRows) {
	return nil, errNotFound // callers map this to 404 / NotFound
}

if netErr, ok := errors.AsType[*net.OpError](err); ok {
	// typed extraction — e.g. retry on transient network errors
	slog.WarnContext(ctx, "network op failed", "op", netErr.Op, "err", netErr)
}
```

`errors.AsType` walks the wrap chain (following `Unwrap`) and returns the
first error whose type matches `E`. Prefer it over a type switch on the raw
`err`, which only ever sees the outermost wrapper. On Go < 1.26, use
`var netErr *net.OpError; if errors.As(err, &netErr) { ... }`. Keep
`errors.As` for a target interface that does not implement `error`, which
`AsType`'s `[E error]` constraint cannot express.

**When NOT to apply.** Direct `==` on errors you produced yourself in the same
scope and returned unwrapped is fine (rare). For *sentinel-style* errors that
will be wrapped elsewhere, prefer `errors.Is(err, sentinel)` even locally so
the comparison survives later rewraps.
