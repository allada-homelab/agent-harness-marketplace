---
type: Best-Practice Rule
title: Return canonical `google.rpc.Code` values mapped from your domain; never invent codes
description: Return canonical `google.rpc.Code` values mapped from your domain; never invent codes or leak HTTP/transport assumptions.
tags: [error-handling]
---

**What.** Errors use the canonical codes from `google.rpc.Code` (16 error codes
plus `OK`) — `NOT_FOUND`, `INVALID_ARGUMENT`, `PERMISSION_DENIED`,
`UNAUTHENTICATED`, `RESOURCE_EXHAUSTED`, `UNAVAILABLE`, `DEADLINE_EXCEEDED`,
`INTERNAL`, etc. — returned via `status.Error(codes.X, "message")`. Map your
domain conditions onto them; never invent custom numeric codes and never return
HTTP-flavored payloads (`"404 Not Found"` as text) or transport-specific codes.

**Why.** Clients write handling logic against the *code*: retry on
`UNAVAILABLE`/`DEADLINE_EXCEEDED`, refresh credentials on `UNAUTHENTICATED`,
bail on `INTERNAL`. Ad-hoc codes and HTTP-looking strings break automation — a
client seeing `"HTTP 404"` as message text can't branch, retries misfire, and
an `INTERNAL`-worth crash surfaced as `NOT_FOUND` misroutes load. The canonical
set also maps cleanly to HTTP statuses for Connect, gRPC-Gateway, and Envoy
transcoding ([GRPC-035](../tooling/GRPC-035--browser-http1-gateway.md)).

**How.**

| Domain condition | Canonical code (`codes.*`) | Typical client behavior |
|---|---|---|
| Entity does not exist | `codes.NotFound` | Do not retry; surface missing resource |
| Malformed / invalid input | `codes.InvalidArgument` | Fix request; do not retry |
| Missing or expired credentials | `codes.Unauthenticated` | Refresh token / re-authenticate |
| Valid identity, forbidden action | `codes.PermissionDenied` | Do not retry; request access/scope |
| State conflict / duplicate | `codes.AlreadyExists` / `codes.FailedPrecondition` | Re-read state before retrying |
| Quota or rate limit hit | `codes.ResourceExhausted` | Back off; respect retry hint |
| Transient backend outage | `codes.Unavailable` | Retry via `retryPolicy` ([GRPC-023](../reliability/GRPC-023--retry-policy.md)) |
| Caller cancelled / timed out | `context.Canceled` / `context.DeadlineExceeded` | Mapped automatically by `grpc-go` |
| Unexpected server failure | `codes.Internal` | Log/alert; do not leak internals |

```go
// grpc-go — return canonical status codes at the service boundary
if errors.Is(err, domain.ErrUserNotFound) {
    return nil, status.Error(codes.NotFound, "user not found")
}
```

**When NOT to apply.** Choosing *which* canonical code fits an edge case is
judgment (`RESOURCE_EXHAUSTED` vs `UNAVAILABLE`, `FAILED_PRECONDITION` vs
`INVALID_ARGUMENT`); the rule is that the code is one of the 16 canonical
values and reflects the client's actual recovery behavior. Never invent
out-of-range status codes.
