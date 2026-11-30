---
type: Best-Practice Rule
title: Authenticate per-RPC with `PerRPCCredentials`, use mTLS for workload identity, and rotate certs dynamically
description: "Pass per-RPC auth via `PerRPCCredentials` (`Authorization: Bearer`), use mTLS for workload identity, and rotate certs dynamically via `tls.Config.GetCertificate`."
tags: [auth, tls]
---

**What.** Pass per-RPC caller tokens via `grpc.WithPerRPCCredentials` emitting
`authorization: Bearer <token>` with `RequireTransportSecurity() == true`
(never hand-packing tokens in every call site). For service-to-service
identity, enable mutual TLS (`ClientAuth: tls.RequireAndVerifyClientCert` +
`ClientCAs`). Always load rotating certificates via `tls.Config.GetCertificate`
(server) and `tls.Config.GetClientCertificate` (client) instead of static
`NewServerTLSFromFile`, which only reads disk once at startup.

**Why.** `credentials.NewServerTLSFromFile` reads the cert/key pair once at
boot — when cert-manager, Vault, or SPIFFE rotates a short-lived certificate on
disk, the server keeps presenting the expired cert until the pod restarts and
triggers an outage. Similarly, attaching bearer tokens manually at each call
site leaks credentials over plaintext if a channel is misconfigured and omits
tokens on newly added RPCs; `PerRPCCredentials` with
`RequireTransportSecurity() == true` makes plaintext token leakage impossible
at dial time.

**How.**

```go
// Per-RPC bearer token credential (refuses plaintext channels automatically)
type bearerToken struct {
    getToken func(ctx context.Context) (string, error)
}

func (b bearerToken) GetRequestMetadata(ctx context.Context, _ ...string) (map[string]string, error) {
    tok, err := b.getToken(ctx)
    if err != nil {
        return nil, err
    }
    return map[string]string{"authorization": "Bearer " + tok}, nil
}

func (bearerToken) RequireTransportSecurity() bool { return true }
```

```go
// Server mTLS with dynamic certificate reload
serverCreds := credentials.NewTLS(&tls.Config{
    MinVersion:     tls.VersionTLS13,
    ClientAuth:     tls.RequireAndVerifyClientCert,
    ClientCAs:      caPool,
    GetCertificate: reloader.GetCertificate, // reads current atomic.Pointer[tls.Certificate]
})

// Client mTLS + per-RPC auth
clientCreds := credentials.NewTLS(&tls.Config{
    MinVersion:           tls.VersionTLS13,
    RootCAs:              caPool,
    GetClientCertificate: reloader.GetClientCertificate,
})
conn, err := grpc.NewClient("users.example.com:443",
    grpc.WithTransportCredentials(clientCreds),
    grpc.WithPerRPCCredentials(bearerToken{getToken: tokenSource.Token}),
)
```

Verify caller identity and scopes server-side inside the auth interceptor
([GRPC-011](../interceptors/GRPC-011--interceptor-ordering.md)), returning `codes.Unauthenticated` for
missing/invalid tokens and `codes.PermissionDenied` for insufficient scopes
([GRPC-004](../error-model/GRPC-004--canonical-status-codes.md)).

**When NOT to apply.** Public unauthenticated read-only RPCs don't need
`PerRPCCredentials`, and services running behind an mTLS service mesh
(Istio/Linkerd) delegate workload-certificate rotation to the sidecar
([GRPC-018](GRPC-018--production-tls.md)). Even behind a mesh, keep end-user JWT/bearer
verification in the server auth interceptor so user-level authorization is
enforced at the service boundary.
