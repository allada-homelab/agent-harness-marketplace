---
type: Best-Practice Rule
title: Validate with `buf.validate` + a protovalidate interceptor; return `INVALID_ARGUMENT`
description: Validate with `buf.validate` + a `protovalidate` unary and stream interceptor (runtime CEL evaluation); return `INVALID_ARGUMENT`, not hand-rolled checks.
tags: [input-validation]
x-bp-when: proto
---

**What.** Express input validation constraints next to the fields in `.proto`
files using `buf.validate` annotations (`import "buf/validate/validate.proto";`)
and enforce them at the server boundary with a `protovalidate` unary and stream
interceptor wired via `grpc.ChainUnaryInterceptor` / `grpc.ChainStreamInterceptor`.
On violation the interceptor rejects the request with `codes.InvalidArgument`
and attached `buf.validate.Violations` detail.

**Why.** Hand-rolled `if req.GetUserId() == "" { ... }` checks in every handler
duplicate the schema, drift when fields are added, and are easy to skip.
`protovalidate` compiles CEL constraint expressions once at startup and
evaluates them at runtime via protobuf reflection — no extra code-generation
plugin is required (unlike legacy `protoc-gen-validate` / PGV), schemas stay
the single source of truth across languages, and invalid requests fail with
structured `INVALID_ARGUMENT` details before handler logic runs.

**How.**

```proto
edition = "2024";

package acme.users.v1;

import "buf/validate/validate.proto";

message GetUserRequest {
  string user_id = 1 [(buf.validate.field).string.min_len = 1];
}
```

```go
import (
    "buf.build/go/protovalidate"
    protovalidate_mw "github.com/grpc-ecosystem/go-grpc-middleware/v2/interceptors/protovalidate"
    "google.golang.org/grpc"
)

validator, err := protovalidate.New() // compiles CEL rules once; reuse across all RPCs
if err != nil {
    return err
}

s := grpc.NewServer(
    grpc.ChainUnaryInterceptor(
        // ... recovery, logging, auth (GRPC-011)
        protovalidate_mw.UnaryServerInterceptor(validator),
    ),
    grpc.ChainStreamInterceptor(
        // ... matching stream interceptors
        protovalidate_mw.StreamServerInterceptor(validator),
    ),
)
```

**When NOT to apply.** Cross-field business rules requiring database lookups
(uniqueness, balance checks, authorization) belong in the handler/domain layer
and return `errdetails.BadRequest` ([GRPC-005](../error-model/GRPC-005--error-details-errorinfo.md)).
Always enforce validation server-side; client-side validation is an optional
fast-fail optimization. Don't keep hand-rolled `Validate()` methods alongside
`protovalidate` — migrate them cleanly.
