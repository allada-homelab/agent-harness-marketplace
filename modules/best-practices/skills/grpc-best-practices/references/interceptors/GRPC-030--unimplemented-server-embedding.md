---
type: Best-Practice Rule
title: Embed `Unimplemented<Service>Server` (never `Unsafe*`) in `grpc-go` servers
description: Embed `Unimplemented<Service>Server` (never `Unsafe*`) in `grpc-go` servers for forward compatibility.
tags: [compatibility]
x-bp-when: grpc-go
---

**What.** Every `grpc-go` service implementation struct must embed
`pb.Unimplemented<Service>Server` — never `pb.Unsafe<Service>Server` — so the
server satisfies the generated service interface safely across schema additions.

**Why.** `protoc-gen-go-grpc` requires embedding `Unimplemented<Service>Server`
by default for forward compatibility: when a new RPC method is added to the
`.proto` file and code is regenerated, existing servers still compile and
cleanly return `codes.Unimplemented` for the not-yet-implemented method.
Embedding `Unsafe<Service>Server` opts out of that guarantee — any missing
method causes a **nil-method panic** at runtime or breaks every downstream
service package on proto regeneration without the safe default stub.

**How.**

```go
type usersServer struct {
    pb.UnimplementedUserServiceServer // forward-compatible default stubs
    repo UserRepository
}

func (s *usersServer) GetUser(ctx context.Context, req *pb.GetUserRequest) (*pb.GetUserResponse, error) {
    // ...
}
```

If you want a compile-time check that a server implements a specific subset of
methods during refactoring, check a small consumer-defined interface in tests
rather than switching to `Unsafe*`.

**When NOT to apply.** Only in a dedicated, single-repo code-owned server
where the team explicitly wants adding a `.proto` RPC to break the build at
compile time *and* guarantees no external consumers embed the struct — even
then, a unit test asserting all expected methods are implemented gives the same
check without sacrificing forward compatibility.
