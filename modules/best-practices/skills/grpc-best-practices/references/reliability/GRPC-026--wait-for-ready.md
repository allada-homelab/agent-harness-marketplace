---
type: Best-Practice Rule
title: Set wait-for-ready on calls that should outlast a backend restart, always under a deadline
description: Set wait-for-ready (`grpc.WaitForReady(true)`) on calls that should outlast a backend restart, always under a deadline.
tags: [retries, timeouts]
x-bp-when: client
---

**What.** For RPCs that should wait for a backend instead of failing fast
(batch jobs, calls at client startup, internal service-to-service traffic), set
wait-for-ready: `grpc.WaitForReady(true)` per call in `grpc-go`, or
`"waitForReady": true` in the method config. Always pair it with a deadline
([GRPC-007](GRPC-007--rpc-deadlines.md)).

**Why.** By default, an RPC sent while the channel is in `TRANSIENT_FAILURE`
(every address failed to connect) fails immediately, turning a few seconds of
rollout into `UNAVAILABLE` errors. With wait-for-ready the RPC queues until the
channel is `READY` or its deadline passes. In a run: `Unavailable` without it;
`OK` with it once the server came up 0.5 s later; and `DeadlineExceeded`
against an address that never came up with a 200 ms deadline. The deadline is
what bounds the wait.

**How.**

```go
ctx, cancel := context.WithTimeout(parentCtx, 5*time.Second)
defer cancel()

resp, err := client.GetItem(ctx, req, grpc.WaitForReady(true))
```

**When NOT to apply.** User-facing calls that should fail fast and fall back (a
cache lookup, a degraded response): with wait-for-ready they spend the whole
deadline waiting. Never set wait-for-ready without a deadline — an unreachable
backend will block the call forever. It only covers connection state; an RPC
that reaches the server and fails still fails ([GRPC-023](GRPC-023--retry-policy.md) covers
retries).
