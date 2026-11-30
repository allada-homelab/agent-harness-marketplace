---
type: Best-Practice Rule
title: Bound every goroutine's lifetime; a goroutine without a stop path is a leak
description: Bound every goroutine's lifetime with a cancelable `ctx` and wait for exit (`WaitGroup`/`errgroup`/channel) — a goroutine without both is a leak.
tags: [concurrency, cancellation]
---

**What.** When you start a goroutine, you must be able to stop it *and* wait
for it to exit: pass a cancelable `ctx` derived from the caller, and track
completion with a `sync.WaitGroup` (`wg.Go` per GO-031), `errgroup`, or a
`done` channel that you wait on before returning. Never fire `go func() { ...
}()` fire-and-forget inside a request path. In containers, bound worker pools
explicitly and rely on Go 1.25+ container-aware `GOMAXPROCS` + deploy-time
`GOMEMLIMIT` (see
[GOC-005](../../../containers-best-practices/references/go/GOC-005--gomaxprocs-gomemlimit.md)).

**Why.** Unbounded goroutines accumulate per request — each holds its stack and
often a reference to request-scoped state. Under load you get goroutine counts
and RSS climbing (visible in the pprof goroutine profile), log interleaving
from half-dead workers still touching the context after the request returned,
and — in the worst case — a server that does real work per abandoned request
long after the client left. Returning on `<-ctx.Done()` without waiting for the
goroutine to exit still leaks the goroutine if `work(ctx)` ignores cancellation
or is blocked on an unbuffered send.

**How.**

```go
func runJob(ctx context.Context, job Job) error {
	ctx, cancel := context.WithCancel(ctx)
	var wg sync.WaitGroup
	defer func() {
		cancel()  // signal the goroutine to stop
		wg.Wait() // wait until it has actually exited
	}()

	resultCh := make(chan error, 1) // buffered so the worker never blocks on exit
	wg.Go(func() {
		resultCh <- work(ctx, job)
	})

	select {
	case err := <-resultCh:
		return err
	case <-ctx.Done():
		return ctx.Err()
	}
}
```

Fan-out that should cancel as a group uses `errgroup` (GO-009) instead of
hand-rolled channels.

**When NOT to apply.** Truly fire-and-forget still needs a bound in practice:
send metrics/telemetry through a buffered channel drained by one goroutine
owned at process startup (bounded by process lifetime and drained on shutdown),
rather than one goroutine per request that may never flush before the process
exits.
