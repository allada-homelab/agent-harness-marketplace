---
type: Best-Practice Rule
title: Write new schemas in protobuf editions, pinned to the newest edition every generator in the build supports
description: Write new schemas in protobuf editions (`edition = "2024"`), pinned to the newest edition every plugin and runtime in the build supports.
tags: [schema, versioning, compatibility]
x-bp-when: proto
x-bp-requires: protoc>=32 or buf>=1.68
---

**What.** New `.proto` files start with `edition = "2024";` instead of
`syntax = "proto3";`. Editions are the protobuf language versions that replace
proto2 and proto3. Behavior comes from named features
(`features.field_presence`, `features.enum_type`, `features.utf8_validation`),
each with a default per edition that a file or field can override. Choose the
edition by your toolchain, not by the newest release: `protoc` or `buf`, *and
every language plugin and runtime you generate for*, must support it.

**Why.** Editions remove proto3's main trap by default. Singular fields have
explicit presence (`field_presence` defaults to `EXPLICIT` in 2023 and 2024,
`IMPLICIT` in proto3), so "unset" versus zero ([GRPC-002](GRPC-002--explicit-field-presence.md)) works
without remembering `optional`. Editions also change the generated code, not
only the schema syntax: in Go, Edition 2024 makes the Opaque API the default,
so `&pb.GetItemRequest{Id: ...}` no longer compiles and callers use builders,
getters, and `Has*()` methods (`pb.GetItemRequest_builder{...}.Build()`,
`req.GetId()`, `req.HasId()`). Verify every plugin in your matrix before
bumping editions (for instance, Edition 2026 shipped in `protoc` 36.0 and `buf`
1.75.0 ahead of stable `protoc-gen-go` and `grpcio-tools` support, which still
cap at Edition 2024).

**How.**

```proto
edition = "2024";

package acme.items.v1;

option go_package = "example.com/acme/gen/items/v1;itemsv1";

message GetItemRequest {
  string id = 1;                                            // explicit presence by default
  int32 page_size = 2 [features.field_presence = IMPLICIT]; // opt into zero == unset where appropriate
}
```

To convert an existing proto3 file without breaking wire semantics, use
Prototiller, which adds the explicit feature overrides that preserve proto3
behavior.

**When NOT to apply.** Existing proto3 files can stay as they are: every
toolchain still supports proto3, and converting a published file changes the
generated Go API (Open -> Opaque) for every consumer. If any generator in your
matrix (language plugin, gRPC plugin, gateway, or validation plugin) lacks
Edition 2024 support, use `edition = "2023";` or `syntax = "proto3";` until
every plugin in the build supports the target edition.
