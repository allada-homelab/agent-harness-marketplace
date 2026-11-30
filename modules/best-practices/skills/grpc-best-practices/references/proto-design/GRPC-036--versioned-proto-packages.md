---
type: Best-Practice Rule
title: Use versioned proto packages matching the directory layout
description: Use versioned proto packages (`<org>.<domain>.v1`) matching the directory layout.
tags: [schema, versioning]
x-bp-when: proto
---

**What.** Put every `.proto` file in a versioned package of the form
`<org>.<domain>.v1` (or `<domain>.v1` for single-org repos), matching its
filesystem directory under the buf module root (`proto/acme/users/v1/users.proto`
-> `package acme.users.v1;`). Use `v1alpha1` / `v1beta1` for pre-GA APIs and
bump to `v2` only when a genuinely breaking change is required.

**Why.** Unversioned packages (`package users;`) paint you into a corner:
once a breaking change is unavoidable, you cannot serve old and new schemas
side by side in the same binary without package collisions in Go, Java, Python,
and the protobuf global descriptor registry. Mismatched directory and package
paths also break `buf lint`'s `PACKAGE_DIRECTORY_MATCH` and `PACKAGE_VERSION_SUFFIX`
rules, confuse import resolution across modules, and produce ugly or colliding
`go_package` paths.

**How.**

```text
proto/
└── acme/
    └── users/
        └── v1/
            └── users.proto
```

```proto
edition = "2024";

package acme.users.v1;

option go_package = "example.com/acme/gen/acme/users/v1;usersv1";

service UserService {
  rpc GetUser(GetUserRequest) returns (GetUserResponse);
}
```

`buf lint` (`STANDARD`, see [GRPC-014](../tooling/GRPC-014--buf-lint-breaking.md)) enforces
`PACKAGE_VERSION_SUFFIX`, `PACKAGE_DIRECTORY_MATCH`, and
`PACKAGE_SAME_GO_PACKAGE` automatically.

**When NOT to apply.** Existing published schemas already in an unversioned
package cannot be renamed in place without breaking every wire path (the gRPC
HTTP/2 `:path` is `/<package>.<Service>/<Method>`). Introduce a versioned
package when you create the next major API or a new service rather than
breaking live traffic.
