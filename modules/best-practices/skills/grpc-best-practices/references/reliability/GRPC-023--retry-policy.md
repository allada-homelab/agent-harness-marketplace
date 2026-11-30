---
type: Best-Practice Rule
title: Retry through a per-method `retryPolicy` in the service config, with codes that are safe for that method
description: Retry through a per-method `retryPolicy` in the service config, not hand-written loops; list codes beyond `UNAVAILABLE` only for idempotent methods.
tags: [retries]
x-bp-when: client
---

**What.** Configure client retries in the gRPC service config, per method:
`methodConfig[].retryPolicy` with `maxAttempts`, `initialBackoff`,
`maxBackoff`, `backoffMultiplier` and `retryableStatusCodes`. `UNAVAILABLE`
is the usual code. Add others (`ABORTED`, `INTERNAL`) only for methods that are
safe to run twice. Don't wrap stubs in hand-written retry loops.

**Why.** Without a policy, gRPC retries only "transparently": when it is
certain the server never processed the RPC. So a backend restart reaches every
caller as `UNAVAILABLE`. In a run against a server that failed its first two
calls with `UNAVAILABLE`, the call returned `Unavailable` after 1 attempt with
no policy, and `OK` after 3 with the policy below. Which codes are safe is your
decision: "gRPC retries do not provide a mechanism to specifically mark a
method as idempotent" (gRFC A6). A retried non-idempotent method (a charge, a
create) can apply twice when the first attempt failed after the server acted. A
hand-written loop also misses what built-in retry does: exponential backoff
with ±20% jitter, `retryThrottling`, server pushback, and no retries after the
RPC is committed (once response headers arrive).

**How.**

```go
const serviceConfig = `{
  "methodConfig": [{
    "name": [{"service": "acme.items.v1.ItemService", "method": "GetItem"}],
    "retryPolicy": {
      "maxAttempts": 4,
      "initialBackoff": "0.1s",
      "maxBackoff": "1s",
      "backoffMultiplier": 2,
      "retryableStatusCodes": ["UNAVAILABLE"]
    }
  }]
}`

conn, err := grpc.NewClient(target,
    grpc.WithTransportCredentials(creds),
    grpc.WithDefaultServiceConfig(serviceConfig))
```

`WithDefaultServiceConfig` applies only when the name resolver supplies no
valid service config. One published through DNS or xDS replaces it.

**When NOT to apply.** Methods with side effects and no idempotency key stay
out of the policy, or list only codes that mean the request was not processed.
Retries amplify load during an outage, so high-fan-in clients should also set
`retryThrottling`. Clients cap `maxAttempts` at 5, and the call deadline
([GRPC-007](GRPC-007--rpc-deadlines.md)) applies across all attempts.
