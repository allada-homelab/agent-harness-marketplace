---
type: Best-Practice Rule
title: Dedicated `XxxRequest`/`XxxResponse` pair per RPC; messages are nouns, RPCs are verb+noun
description: Dedicated `XxxRequest`/`XxxResponse` pair per RPC; messages are nouns, RPCs are verb+noun.
tags: [schema]
x-bp-when: proto
---

**What.** Give each RPC its own request and response message
(`GetUserRequest`/`GetUserResponse`) even when two RPCs currently share a
shape or when a response is currently empty. Name messages as nouns and RPCs as
`verb + noun` (`GetUser`, `ListUsers`). Keep message names package-scoped to
avoid collisions.

**Why.** A shared message — or `google.protobuf.Empty` — freezes two RPCs'
evolution together or leaves no room to add fields later: adding a field for
RPC *A* forces it onto RPC *B*'s wire, deleting a field ships breakage to both
consumers at once, and adding metadata to an `Empty` response is a breaking
change. A dedicated pair is the standard handshake that keeps each RPC
independently evolvable.

**How.**

```proto
service UserService {
  rpc GetUser(GetUserRequest) returns (GetUserResponse);
  rpc ListUsers(ListUsersRequest) returns (ListUsersResponse);
  rpc DeleteUser(DeleteUserRequest) returns (DeleteUserResponse);
}

message GetUserRequest     { string user_id = 1; }
message GetUserResponse    { User user = 1; }
message DeleteUserRequest  { string user_id = 1; }
message DeleteUserResponse {} // dedicated empty message — can grow additively later
```

**When NOT to apply.** Standard protocol-defined services (`grpc.health.v1`,
reflection) dictate their own message names. Everywhere you own the contract,
dedicate a request/response pair per RPC so future fields stay additive.
