---
type: Best-Practice Rule
title: Reuse one client connection per backend; never dial per call; set keepalive
description: Reuse one client connection per backend process (HTTP/2 multiplexes); never dial per call; configure keepalive matching server `MinTime`.
tags: [performance, network]
x-bp-when: client
---

**What.** Create one `grpc.ClientConn` per backend at startup and share it
across all requests — HTTP/2 multiplexes many concurrent RPCs over the same
connection(s). Don't build a new connection per call. Enable keepalive so a
connection carrying RPCs detects a dead peer instead of hanging, at an interval
the server's keepalive policy accepts.

**Why.** Each dial costs a TCP + TLS handshake and a fresh HTTP/2 connection —
per-call connection building multiplies latency, certificate verification, and
socket churn. Without keepalive, a long-lived stream to a dead pod, or one an
idle-timeout proxy silently dropped, hangs instead of failing over, which looks
like a random service blip. One shared connection treats HTTP/2's multiplexing
as the feature it is.

**How.**

```go
conn, err := grpc.NewClient("users.example.com:443",
    grpc.WithTransportCredentials(creds), // production TLS/mTLS (GRPC-018, GRPC-037)
    grpc.WithKeepaliveParams(keepalive.ClientParameters{
        Time:    5 * time.Minute, // matches grpc-go server default EnforcementPolicy.MinTime
        Timeout: 20 * time.Second,
        // PermitWithoutStream stays false: a default server answers idle pings with GOAWAY.
    }),
)
if err != nil {
    return err
}
defer conn.Close()

client := pb.NewUserServiceClient(conn) // same conn shared by every request handler
```

grpc.io advises clients "to avoid enabling keepalive without calls" and not to
go "much below one minute"; a server rejects pings more frequent than its
`keepalive.EnforcementPolicy.MinTime` (5 minutes by default) with GOAWAY
`too_many_pings`. Go shorter only when the server lowers `MinTime` to match
(<https://grpc.io/docs/guides/keepalive/>).

**When NOT to apply.** Short-lived CLI tools dial once per run anyway — reuse
within the run. Each distinct backend address gets its own connection: "shared"
means one per `(client process, backend)`, not one global connection for
everything. Ultra-high-throughput callers that saturate a single TCP flow's
HTTP/2 window may use a small bounded channel pool, but start with one shared
`ClientConn`.
