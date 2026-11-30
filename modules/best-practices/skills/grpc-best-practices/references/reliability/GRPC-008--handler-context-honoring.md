---
type: Best-Practice Rule
title: "Handlers honor the context: check `ctx.Err()`, propagate downstream"
description: "Handlers honor the context: check `ctx.Err()`, propagate `ctx` downstream, and return promptly without zombie work."
tags: [cancellation, timeouts]
x-bp-when: server
---

**What.** A handler treats the incoming `ctx` as its deadline budget: check
`ctx.Err()` in loops and blocking waits, propagate `ctx` into every downstream
call (database, HTTP, another RPC), and return promptly when it fires. Return
`status.FromContextError(ctx.Err()).Err()` (or raw `ctx.Err()` if no boundary
interceptor overwrites it) so `grpc-go` emits `DEADLINE_EXCEEDED` / `CANCELLED`.

**Why.** The server received a *remaining* budget; a handler that ignores it
keeps consuming CPU, database connections, and downstream RPCs after the caller
already gave up — "zombie requests" that turn deadline timeouts into resource
exhaustion. Honoring `ctx` is what makes client deadline propagation
([GRPC-007](GRPC-007--rpc-deadlines.md)) stop work end-to-end instead of just making the caller
wait. Be careful with error-mapping interceptors ([GRPC-006](../error-model/GRPC-006--status-translation-boundary.md)):
make sure they preserve `context.Canceled` and `context.DeadlineExceeded`
instead of collapsing them into `codes.Internal`.

**How.**

```go
func (s *svc) Drain(ctx context.Context, req *pb.DrainRequest) (*pb.DrainResponse, error) {
    var processed int64
    for {
        select {
        case <-ctx.Done():
            return nil, status.FromContextError(ctx.Err()).Err()
        case batch, ok := <-s.jobs:
            if !ok {
                return &pb.DrainResponse{Processed: processed}, nil
            }
            if err := s.insert(ctx, batch); err != nil {
                if ctx.Err() != nil {
                    return nil, status.FromContextError(ctx.Err()).Err()
                }
                return nil, err
            }
            processed++
        }
    }
}
```

Downstream calls get the same `ctx`, or one derived with a **shorter**
remaining budget — never longer — e.g. `context.WithTimeout(ctx, 500*time.Millisecond)`.

**When NOT to apply.** Cleanup that must finish after the caller's deadline
(flushing a buffer, committing an audit record, closing a handle) runs in
`context.WithoutCancel(ctx)` paired with its own short `context.WithTimeout` —
see [GO-006](../../../go-best-practices/references/errors/GO-006--return-errors-not-panic.md) and
[GO-008](../../../go-best-practices/references/concurrency/GO-008--goroutine-lifetime-leaks.md) for bounding
cleanup without leaking goroutines.
