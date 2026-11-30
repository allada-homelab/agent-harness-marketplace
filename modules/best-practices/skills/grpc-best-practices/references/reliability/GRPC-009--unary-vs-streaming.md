---
type: Best-Practice Rule
title: Choose unary vs streaming honestly; batch instead of fine-grained streams
description: "Choose unary vs streaming honestly: a paginated or `repeated` unary message beats a stream of thousands of tiny messages."
tags: [performance]
x-bp-when: streaming
---

**What.** Pick the RPC type by the *shape* of the data flow, not fashion:
unary (one request, one response) for a single answer; unary with a `repeated`
field or pagination ([GRPC-021](../proto-design/GRPC-021--list-pagination.md)) when you can
batch; streaming only for genuinely continuing, ordered, or large flows (a live
feed, incremental progress, a multi-hundred-MB transfer).

**Why.** Streaming costs on both sides — flow control, cancellation/reconnect
semantics, load-balancer pinning, and testability are all harder — and a stream
carrying thousands of tiny single-field messages pays per-message framing
overhead and forfeits batching, often running **slower** than one packed
message. The wire-level max message size (4 MiB default,
[GRPC-017](../performance/GRPC-017--message-size-limits.md)) is an argument for streaming genuinely
large payloads, not for splitting small collections.

**How.**

```proto
// Default: unary — one answer, paginated per GRPC-021
rpc ListUsers(ListUsersRequest) returns (ListUsersResponse);

message ListUsersResponse {
  repeated User users           = 1;
  string        next_page_token = 2;
}

// Streaming: only when the continuing or large nature is the point
rpc SubscribeUsers(SubscribeUsersRequest) returns (stream UserEvent);
```

**When NOT to apply.** The mirror-image mistake is forcing a live feed or a
multi-hundred-MB download into unary — that hits the message-size ceiling and
spikes memory on both ends. Use server streaming for large/continuous payloads,
and bound it with `stream.Context()` ([GRPC-010](GRPC-010--server-stream-cancellation.md)) when you do.
