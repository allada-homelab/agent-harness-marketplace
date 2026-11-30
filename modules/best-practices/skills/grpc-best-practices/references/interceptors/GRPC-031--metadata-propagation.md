---
type: Best-Practice Rule
title: Use `metadata.AppendToOutgoingContext` and never mutate `FromIncomingContext`
description: Use `metadata.AppendToOutgoingContext` (never `NewOutgoingContext` wiping trace/auth headers) and never mutate the map from `metadata.FromIncomingContext`.
tags: [auth, observability]
x-bp-when: grpc-go
---

**What.** Attach outbound gRPC headers with
`metadata.AppendToOutgoingContext(ctx, key, val)` — never
`metadata.NewOutgoingContext`, which overwrites all existing outgoing metadata.
When reading incoming metadata with `metadata.FromIncomingContext(ctx)`, treat
the returned `metadata.MD` map as read-only; call `.Copy()` before mutating it.
Use lowercase ASCII keys, and suffix binary header keys with `-bin`.

**Why.** `metadata.NewOutgoingContext` replaces the entire outgoing metadata
map on `ctx`, silently wiping trace propagation headers (`traceparent`),
authorization tokens, or tenancy headers attached by upstream middleware or
interceptors. Mutating the map returned by `metadata.FromIncomingContext` races
with concurrent readers (interceptors, logging, tracing) sharing the same `ctx`
pointer and triggers `-race` failures. Non-lowercase keys are normalized on
write via `metadata.Pairs`/`MD.Append`, but direct map indexing with mixed case
(`md["Authorization"]`) silently misses the header (`md.Get("authorization")`
lowercases the lookup).

**How.**

```go
// Outbound: append without clobbering existing headers (traceparent, auth, etc.)
ctx = metadata.AppendToOutgoingContext(ctx,
    "x-request-id", reqID,
    "x-tenant-id", tenantID,
)

// Inbound: read via Get (case-insensitive); copy before mutating
if md, ok := metadata.FromIncomingContext(ctx); ok {
    vals := md.Get("x-request-id") // always lowercase internally
    if len(vals) > 0 {
        reqID = vals[0]
    }
    // If you need to modify a copy:
    cloned := md.Copy()
    cloned.Delete("authorization")
}
```

**When NOT to apply.** `metadata.NewOutgoingContext` is appropriate only at a
deliberate trust-boundary scrub where you explicitly intend to strip all prior
outgoing metadata before forwarding to an untrusted downstream service — and
even then, comment that intent explicitly.
