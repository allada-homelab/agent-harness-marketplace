---
type: Best-Practice Rule
title: Paginate unbounded `List` RPCs with `page_size`/`page_token`/`next_page_token`
description: Paginate unbounded `List` RPCs with `page_size`/`page_token`/`next_page_token`.
tags: [schema, performance]
x-bp-when: proto
---

**What.** Any `List` RPC over a collection that can grow takes `int32 page_size`
and `string page_token` in its request and returns `string next_page_token` in
its response — the AIP-158 shape. An empty `next_page_token` is the *only*
signal that the collection is exhausted. Tokens are opaque cursors the server
mints and the client echoes back verbatim, never user-parseable offsets.

**Why.** An unpaginated `List` works right up until the table grows, then trips
the receiver's 4 MiB message cap ([GRPC-017](../performance/GRPC-017--message-size-limits.md)) and
fails in production on a payload shape no test produced — and retrofitting
pagination at that point is a breaking change for every existing caller. Offset
pagination isn't the fix either: `LIMIT n OFFSET k` re-scans `k` rows on every
page, and any insert or delete between requests shifts the window so callers
silently skip or duplicate rows. An opaque cursor encodes the server's real
position (a sort key or resume token), keeping queries O(page) and stable under
concurrent writes while letting you change the encoding later without breaking
clients.

**How.**

```proto
message ListOrdersRequest {
  string customer_id = 1;
  int32  page_size   = 2; // 0 = server default; server clamps to its own max
  string page_token  = 3; // empty = first page
}

message ListOrdersResponse {
  repeated Order orders          = 1;
  string         next_page_token = 2; // empty = end of collection
}
```

Use a dedicated request/response pair per RPC ([GRPC-003](GRPC-003--request-response-pairs.md)) —
pagination fields are exactly what leak across RPCs when messages are shared.
Always clamp `page_size` server-side against a documented maximum; treating the
client's number as authoritative just moves the unbounded-response bug up one
level.

**When NOT to apply.** Collections bounded by construction — one entry per enum
member, a user's handful of API keys — don't need it; a `repeated` field in one
response is simpler ([GRPC-009](../reliability/GRPC-009--unary-vs-streaming.md)). Pagination is for
client-driven paging, not continuous feeds: when the client wants everything as
fast as the server can produce it, server streaming ([GRPC-009](../reliability/GRPC-009--unary-vs-streaming.md)/[GRPC-010](../reliability/GRPC-010--server-stream-cancellation.md))
is the right tool.
