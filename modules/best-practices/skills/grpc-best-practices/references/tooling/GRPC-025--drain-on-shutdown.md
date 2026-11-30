---
type: Best-Practice Rule
title: "Drain on shutdown: health `NOT_SERVING` first, then `GracefulStop` with a forced `Stop` deadline"
description: "Drain on shutdown: capture `s.Serve` errors, flip health `NOT_SERVING` first, then `GracefulStop` with a forced `Stop` deadline."
tags: [graceful-shutdown, health-checks]
x-bp-when: server
---

**What.** On `SIGTERM`/`SIGINT`, first capture `s.Serve(lis)` failures on an
error channel so startup/serve errors aren't lost; on shutdown signal, call
`hs.Shutdown()` to mark every service `NOT_SERVING`, then run `s.GracefulStop()`
in a goroutine and call `s.Stop()` if it does not finish within a budget below
the platform's kill grace period.

**Why.** `GracefulStop` blocks until every pending RPC finishes, and a
long-lived stream is a pending RPC. In a run, an open health `Watch` stream
kept `GracefulStop` blocked until the fallback timer called `Stop`. Without a
fallback, the orchestrator sends `SIGKILL` after its grace period (see
[DOCKER-006](../../../containers-best-practices/references/dockerfile/DOCKER-006--pid1-init.md)
and [COMPOSE-042](../../../containers-best-practices/references/compose/COMPOSE-042--stop-grace-period.md)),
dropping in-flight RPCs abruptly. Flipping health first tells load balancers
and health-checking clients ([GRPC-028](../performance/GRPC-028--client-health-checking.md)) to stop
routing new traffic before connections close. Capturing `s.Serve(lis)`'s return
error prevents silent exit when a listener fails at runtime.

**How.** Same signal lifecycle as [GO-020](../../../go-best-practices/references/http/GO-020--http-graceful-shutdown.md):

```go
ctx, stop := signal.NotifyContext(ctx, os.Interrupt, syscall.SIGTERM)
defer stop()

serveErr := make(chan error, 1)
go func() {
    serveErr <- s.Serve(lis)
}()

select {
case err := <-serveErr:
    return err
case <-ctx.Done():
}

hs.Shutdown() // every service reports NOT_SERVING from now on
stopped := make(chan struct{})
go func() {
    s.GracefulStop()
    close(stopped)
}()

select {
case <-stopped:
case <-time.After(20 * time.Second): // under terminationGracePeriodSeconds (default 30s)
    s.Stop() // cancels streams and RPCs still running
}
return nil
```

**When NOT to apply.** A server that nothing health-checks can skip
`hs.Shutdown()`. Long-lived subscription/watch streams will always hit the
forced `Stop` unless your shutdown code signals them to close cleanly right
after `hs.Shutdown()` and before `GracefulStop()`.
