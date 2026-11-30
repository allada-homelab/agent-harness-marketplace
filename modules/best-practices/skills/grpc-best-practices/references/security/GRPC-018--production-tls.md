---
type: Best-Practice Rule
title: Run production gRPC over TLS; `insecure.NewCredentials()` is dev-only
description: Run production gRPC over TLS; `insecure.NewCredentials()` is dev-only.
tags: [tls, network]
---

**What.** Every production server sets transport credentials —
`grpc.Creds(credentials.NewTLS(*tls.Config))` with `MinVersion: tls.VersionTLS13`
(or `tls.VersionTLS12` when legacy clients require it), and clients pair it with
`grpc.WithTransportCredentials(credentials.NewTLS(...))`.
`insecure.NewCredentials()` belongs on localhost and in tests, nowhere else.

**Why.** `grpc-go` refuses to create a channel with no credential option at
all — and the fix it suggests in its own error text is
`grpc.WithTransportCredentials(insecure.NewCredentials())`, so the plaintext
path is the one people paste and forget. Everything then crosses the network in
the clear: message bodies *and* the metadata carrying bearer tokens and API
keys, readable by anything on the path. gRPC pushes back where it can —
attaching a `PerRPCCredentials` whose `RequireTransportSecurity()` returns
`true` over an insecure connection fails immediately with
`grpc: the credentials require transport level security`. A credential type
that returns `false` gets no such warning and ships tokens in plaintext.

**How.**

```go
// Server — prefer GetCertificate for live rotation (see GRPC-037)
creds := credentials.NewTLS(&tls.Config{
    MinVersion:     tls.VersionTLS13,
    GetCertificate: certReloader.GetCertificate,
})
s := grpc.NewServer(grpc.Creds(creds))

// Client — system roots, server name verified against target authority
conn, err := grpc.NewClient("users.example.com:443",
    grpc.WithTransportCredentials(credentials.NewTLS(&tls.Config{
        MinVersion: tls.VersionTLS13,
    })))
```

For mTLS, dynamic certificate rotation, and per-RPC bearer authentication, see
[GRPC-037](GRPC-037--per-rpc-credentials-mtls.md).

**When NOT to apply.** Two honest carve-outs. A service mesh (Istio, Linkerd)
that terminates mTLS in a sidecar wants the process itself listening plaintext
on loopback — the mesh owns the crypto and workload identity, and
double-encrypting hides it. Same for a TLS-terminating load balancer on a
segment you actually control. State both trade-offs explicitly: you moved the
security boundary to the sidecar or proxy. "It's an internal network," with no
mesh and no terminating proxy, is an excuse, not an exception.
