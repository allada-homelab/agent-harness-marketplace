---
type: Best-Practice Rule
title: "Field numbers are permanent: evolve schemas additively; never renumber or repurpose"
description: "Field numbers are permanent: evolve schemas additively; never renumber, repurpose, or change a field's type; mark removals `reserved`."
tags: [schema, compatibility]
x-bp-when: proto
---

**What.** A published `.proto` is append-only. Field numbers and names are the
wire contract: add new fields with new numbers, keep old numbers meaning
exactly what they always meant, never delete-and-reuse a number or change a
field's type. Reserve removed numbers and names with `reserved`.

**Why.** A consumer built against schema *v1* unmarshals your *v2* messages
using the field numbers it compiled against. If field 5 becomes a `string` when
it was an `int32`, the consumer decodes garbage (wire decoders interpret
wrong-typed fields silently as zero or truncated); if you reuse a removed
number for a different field, old clients see the new field under the old
semantics — the worst kind of compatibility break because it does not error.
Because field-name changes shift JSON names (transcoding/gRPC-Gateway/Connect),
renaming is also a compatibility break for JSON consumers, not just binary ones.

**How.**

In Protobuf Editions 2023/2024 (`GRPC-022`), `reserved` names are bare
identifiers (no quotes); in legacy `syntax = "proto3";`, reserved names are
quoted strings (`reserved "legacy_nick";`):

```proto
edition = "2024";

message User {
  reserved 3, 5;
  reserved legacy_nick;   // Editions: bare identifier (proto3 uses "legacy_nick")

  int64  id    = 1;       // permanent — never repurpose
  string name  = 2;       // permanent
  string email = 4;       // new field gets the next free number
}
```

Enforce mechanically: `buf lint` + `buf breaking` in CI ([GRPC-014](../tooling/GRPC-014--buf-lint-breaking.md))
catch renumbering, type changes, and unreserved removals before they ship.

**When NOT to apply.** Pre-1.0, explicitly-marked unstable APIs (`v1alpha1`,
see [GRPC-036](GRPC-036--versioned-proto-packages.md)) are the usual carve-out — but the discipline still
pays, because consumers ship ahead of your next iteration. If you truly need a
large breaking change, introduce a new package version (`acme.users.v2`), don't
mutate published fields.
