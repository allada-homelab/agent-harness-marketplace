---
type: Best-Practice Rule
title: Reserve enum `0` for a `_UNSPECIFIED` sentinel; never put a real value there
description: Reserve enum `0` for a `_UNSPECIFIED` sentinel; never put a real value there.
tags: [schema, compatibility]
x-bp-when: proto
---

**What.** Both proto3 and open enums in Editions require an enum's first value
to be `0`, and an unset enum field decodes as `0`. Reserve `0` as a sentinel
meaning "not set" — `<ENUM_NAME>_UNSPECIFIED = 0` — never a meaningful member.
Prefix every value name with the enum name.

**Why.** This is [GRPC-002](GRPC-002--explicit-field-presence.md)'s presence problem in enum form. Put
`STATUS_ACTIVE = 0` in and "the caller never set status" and "the caller chose
ACTIVE" are indistinguishable on the wire under implicit presence. Every
consumer inherits a default it cannot opt out of: an update marks dormant rows
active, a filter meaning "any status" silently narrows to one. Fixing it later
means renumbering — a [GRPC-001](GRPC-001--field-number-permanence.md) breaking change. Two of buf's
`STANDARD` lint rules exist for exactly this: `ENUM_ZERO_VALUE_SUFFIX` (the
zero value must end in `_UNSPECIFIED`) and `ENUM_VALUE_PREFIX` (value names
carry the enum's name because C++ scoping rules place enum values in the
enclosing scope). [GRPC-014](../tooling/GRPC-014--buf-lint-breaking.md)'s CI gate catches both
mechanically.

**How.**

```proto
enum OrderStatus {
  ORDER_STATUS_UNSPECIFIED = 0; // sentinel: caller sent nothing
  ORDER_STATUS_PENDING     = 1;
  ORDER_STATUS_SHIPPED     = 2;
  ORDER_STATUS_CANCELLED   = 3;
}

message UpdateOrderRequest {
  string      order_id = 1;
  OrderStatus status   = 2; // UNSPECIFIED = leave unchanged
}
```

Handle the sentinel explicitly — `if req.GetStatus() == pb.OrderStatus_ORDER_STATUS_UNSPECIFIED { ... }`
— rather than letting it fall through a `switch` into whatever the first case
happens to do.

**When NOT to apply.** Effectively never for a published schema. The only
shape that argues against it is an enum whose zero value genuinely is the
correct universal default *and* where absence never needs distinguishing — and
that holds far less often than it feels like, because it has to stay true for
every future consumer, not just today's. Open enums (Go, C++) already preserve
unrecognized non-zero values received from newer peers.
