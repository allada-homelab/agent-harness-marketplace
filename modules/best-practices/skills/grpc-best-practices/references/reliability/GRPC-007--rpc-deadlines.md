---
type: Best-Practice Rule
title: Clients set a deadline on every RPC
description: Clients set a deadline on every RPC (`context.WithTimeout`) and check `status.Code(err) == codes.DeadlineExceeded`, not `errors.Is(err, context.DeadlineExceeded)`.
tags: [timeouts]
x-bp-when: client
---

**What.** Every gRPC call runs under a deadline. Derive a timed context from
the caller's context (`context.WithTimeout` / `context.WithDeadline`), defer
`cancel()`, and pass it to the call. When checking whether a client call timed
out, inspect `status.Code(err) == codes.DeadlineExceeded` — never
`errors.Is(err, context.DeadlineExceeded)`.

**Why.** Without a deadline, a hung peer leaves the call blocked indefinitely —
the caller's goroutine and stream slot never unwind, and the caller's own
callers queue behind it. In a chain of three services each blocking on the next
with no deadline, one slow leaf causes latency tails, goroutine leaks, and
cascading outages. On the error-handling side, `grpc-go` wraps client RPC
failures in `*status.Error` (not the raw `context.DeadlineExceeded` sentinel),
so `errors.Is(err, context.DeadlineExceeded)` returns **`false`** on a timed-out
gRPC call — silently skipping timeout handling, metrics, or fallback logic.

**How.**

```go
ctx, cancel := context.WithTimeout(parentCtx, 2*time.Second)
defer cancel()

resp, err := client.GetUser(ctx, req)
if err != nil {
    if status.Code(err) == codes.DeadlineExceeded {
        // call exceeded its budget — record metric, fall back, or return status error
        return nil, err
    }
    return nil, err
}
```

The deadline propagates automatically to the server over the wire via the
`grpc-timeout` header, and the server enforces the remaining budget. The same
timed context bounds streaming RPCs (`client.Watch(ctx, req)`).

**When NOT to apply.** Intentionally long-lived streams (subscriptions, watch
feeds) use a long per-session budget or cancellation via parent context plus
keepalive ([GRPC-016](../performance/GRPC-016--client-connection-reuse.md)) rather than a short RPC
timeout. For every unary RPC and bounded stream, prefer a finite deadline over
none.
