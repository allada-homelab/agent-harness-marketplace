---
type: Best-Practice Rule
title: Set server `MaxConnectionAge` for L4/Kubernetes rebalancing and bound `MaxConcurrentStreams`
description: Set server `MaxConnectionAge` (with `MaxConnectionAgeGrace`) for L4/Kubernetes pod rebalancing and bound `MaxConcurrentStreams`.
tags: [kubernetes, network, resource-limits]
x-bp-when: server
---

**What.** Configure `grpc.KeepaliveParams(keepalive.ServerParameters{MaxConnectionAge: ..., MaxConnectionAgeGrace: ...})`
on servers behind L4 load balancers or Kubernetes ClusterIP services so
long-lived HTTP/2 connections gracefully rotate (`GOAWAY`) and re-resolve onto
newly scaled pods, and set an explicit `grpc.MaxConcurrentStreams(n)` cap per
connection.

**Why.** HTTP/2 multiplexes all RPCs onto one persistent TCP connection
([GRPC-016](GRPC-016--client-connection-reuse.md)). Behind a standard Kubernetes ClusterIP Service or L4
TCP load balancer, when you scale from 2 pods to 10 pods during a traffic
spike, existing clients stay pinned to the original 2 pods forever because they
never open a new TCP connection. Setting `MaxConnectionAge` (with ±10% built-in
jitter in `grpc-go`) causes the server to send a graceful `GOAWAY` after that
window so clients reconnect across the full backend pool without dropping
in-flight RPCs (which finish within `MaxConnectionAgeGrace`). Bounding
`MaxConcurrentStreams` stops a single misbehaving client from opening thousands
of concurrent streams on one connection and exhausting server memory/goroutines.

**How.**

```go
s := grpc.NewServer(
    grpc.Creds(serverCreds),
    grpc.MaxConcurrentStreams(256), // bound per-connection concurrency
    grpc.KeepaliveParams(keepalive.ServerParameters{
        MaxConnectionIdle:     5 * time.Minute,
        MaxConnectionAge:      15 * time.Minute, // grpc-go adds ±10% jitter automatically
        MaxConnectionAgeGrace: 30 * time.Second, // let in-flight RPCs finish after GOAWAY
        Time:                  2 * time.Minute,
        Timeout:               20 * time.Second,
    }),
)
```

**When NOT to apply.** Services behind an L7 HTTP/2-aware proxy or mesh (Envoy,
Istio, Linkerd) or using client-side `dns:///` + `round_robin`
([GRPC-027](GRPC-027--grpc-newclient-over-dial.md)) already distribute per-RPC across pods — `MaxConnectionAge`
is still harmless as a leak/skew backstop, just use a longer window (e.g.
30–60 minutes) so long-lived streams aren't churned unnecessarily.
