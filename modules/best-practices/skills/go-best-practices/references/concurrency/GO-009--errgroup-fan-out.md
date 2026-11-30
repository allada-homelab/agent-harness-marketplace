---
type: Best-Practice Rule
title: Use `golang.org/x/sync/errgroup` for fan-out that cancels on first error
description: Use `golang.org/x/sync/errgroup` for fan-out that cancels on first error, and never shadow `ctx` with `errgroup.WithContext`.
tags: [concurrency, error-handling, cancellation]
---

**What.** `errgroup.Group.Wait()` returns the first non-nil error from any
goroutine while still waiting for all of them; `errgroup.WithContext` derives a
child context canceled as soon as any goroutine returns a non-nil error. Name
the derived context distinctly (`g, gctx := errgroup.WithContext(ctx)`) — never
shadow the caller's `ctx`.

**Why.** Hand-rolled `WaitGroup` + channel error plumbing has three recurring
bugs: it deadlocks when an error path forgets to send or reads a channel nobody
writes, it blocks forever reading a non-closed channel, and it *doesn't stop the
other goroutines* — siblings keep doing wasted work after the first failure.
`errgroup` encodes "first error cancels siblings" as the default, so siblings
checking `gctx` (GO-007/GO-008) stop early instead of burning time and upstream
quota. The shadowing trap (`g, ctx := errgroup.WithContext(ctx)`) is subtle:
`errgroup` cancels `gctx` the moment `g.Wait()` returns, **even when every
goroutine succeeded**, so any code after `g.Wait()` that reuses a shadowed
`ctx` immediately fails with `context.Canceled`.

**How.**

```go
import "golang.org/x/sync/errgroup"

g, gctx := errgroup.WithContext(ctx) // distinct name: gctx is canceled when g.Wait() returns
g.SetLimit(8)                        // bound concurrency when fanning out over dynamic inputs
g.Go(func() error { return fetch(gctx, a) })
g.Go(func() error { return fetch(gctx, b) })
if err := g.Wait(); err != nil {
	return fmt.Errorf("fan-out failed: %w", err)
}
// ctx is still live here for subsequent work; gctx is already canceled.
```

**When NOT to apply.** When you want *all* results regardless of errors
(partial-success semantics) — `errgroup.WithContext` aborts sibling contexts on
the first error; use a plain `errgroup.Group` without `WithContext` or a
`sync.WaitGroup` (GO-031) if you must collect every result. A group runs every
`Go` call at once unless you call `g.SetLimit(n)` before the first `Go`, after
which `Go` blocks until a slot frees and `TryGo` starts the function only if
one is free ([errgroup docs](https://pkg.go.dev/golang.org/x/sync/errgroup#Group.SetLimit)).
For a trivial loop with no error path or I/O, a plain loop is simpler than any
group.
