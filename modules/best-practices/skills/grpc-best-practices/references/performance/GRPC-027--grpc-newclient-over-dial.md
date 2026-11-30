---
type: Best-Practice Rule
title: Create channels with `grpc.NewClient`, not `grpc.Dial` or `DialContext`
description: Create channels with `grpc.NewClient`; `grpc.Dial`/`DialContext` are deprecated and default to `passthrough`, breaking DNS-based `round_robin`.
tags: [deprecation, network]
x-bp-when: grpc-go
---

**What.** Build the client with `grpc.NewClient(target, opts...)`. It does no
I/O at creation and connects on first use. Replace `grpc.WithBlock`,
`WithTimeout` and `FailOnNonTempDialError` with a per-call deadline
([GRPC-007](../reliability/GRPC-007--rpc-deadlines.md)) and, where the first call must outlast
a slow start, wait-for-ready ([GRPC-026](../reliability/GRPC-026--wait-for-ready.md)).

**Why.** `Dial` and `DialContext` are marked "Deprecated: use NewClient
instead. Will be supported throughout 1.x." They also resolve differently:
`NewClient` defaults to the `dns` resolver, the two older calls to
`passthrough`, which hands the target string to the dialer unresolved. Checked
live on `grpc-go` v1.85.0 with `svc.example.com` resolving to two backends and
a `round_robin` service config: 20 RPCs through `NewClient` went 10/10; through
`grpc.Dial("svc.example.com:5000")` all 20 went to the first address, and
`grpc.Dial("dns:///svc.example.com:5000")` split them again. Code that was
load-balanced behind a headless Service or multi-A record stops being so after
a copy-paste of an old `Dial` call.

Source: <https://pkg.go.dev/google.golang.org/grpc#NewClient>

> One subtle difference between NewClient and Dial and DialContext is that the former uses "dns" as the default name resolver, while the latter use "passthrough" for backward compatibility.
> — grpc-go v1.85.0 `clientconn.go`

**How.**

```go
conn, err := grpc.NewClient("dns:///users.example.com:50051",
    grpc.WithTransportCredentials(creds),
    grpc.WithDefaultServiceConfig(`{"loadBalancingConfig":[{"round_robin":{}}]}`),
)
if err != nil {
    return err
}
defer conn.Close()
```

**When NOT to apply.** Existing `Dial` code keeps working through 1.x; migrate
it deliberately and test the resolver change. A custom dialer that expects the
raw target string (such as `bufconn`, [GRPC-034](../tooling/GRPC-034--bufconn-tests.md)) needs
`passthrough:///host:port` as the target with `NewClient`. `NewClient` requires
`grpc-go` 1.63 or newer.
