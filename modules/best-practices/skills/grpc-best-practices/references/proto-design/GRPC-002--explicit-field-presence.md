---
type: Best-Practice Rule
title: Distinguish "unset" from zero with explicit field presence (`edition = "2024"` or proto3 `optional`)
description: Distinguish "unset" from zero with explicit field presence (`edition = "2024"` default `EXPLICIT` / `Has*()`, or proto3 `optional`).
tags: [schema]
x-bp-when: proto
---

**What.** In `syntax = "proto3";`, plain scalars have implicit presence: a `0`,
`""`, or `false` value and an omitted value look identical on the wire. When
absence is a real state — "no email set" vs empty string, "no limit given" vs
`limit: 0` — use explicit presence: the default (`features.field_presence = EXPLICIT`)
in Protobuf Editions 2023/2024 ([GRPC-022](GRPC-022--protobuf-editions.md)), or `optional`
(`optional int32 limit = 2;`) in proto3 schemas.

**Why.** Services that treat absent and zero as one produce wrong behavior
silently: a client omitting `limit` expecting the server default scans "0
rows"; an absent enum reads as the zero sentinel and code branches wrongly.
Once the ambiguity ships, callers can't recover without a breaking change —
presence has to be in the schema from the first version.

**How.**

In Editions 2023/2024, singular fields already have explicit presence by
default:

```proto
edition = "2024";

message ListUsersRequest {
  int32  limit  = 2; // explicit presence by default
  string cursor = 3; // explicit presence by default
}
```

In legacy `syntax = "proto3";`, add `optional`:

```proto
syntax = "proto3";

message ListUsersRequest {
  optional int32  limit  = 2; // nil / !HasLimit() = "use server default"
  optional string cursor = 3; // nil / !HasCursor() = "start at beginning"
}
```

In Go, check presence using the generated API for your edition:

```go
// Edition 2024 (Go Opaque API default) — or Hybrid API:
if req.HasLimit() {
    limit = req.GetLimit()
}

// Legacy proto3 (Go Open API):
if req.Limit != nil {
    limit = *req.Limit
}
```

**When NOT to apply.** If your domain genuinely has no meaningful "absent"
state (a count that is always set), implicit presence is simpler (`[features.field_presence = IMPLICIT]`
in Editions, or a plain scalar in proto3). Avoid `google.protobuf.*Value`
wrappers in new schemas — explicit scalar presence avoids the extra nested
message allocation on the wire and in memory.
