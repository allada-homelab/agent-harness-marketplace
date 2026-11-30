---
type: Best-Practice Rule
title: Use `bufconn` for fast, port-free in-process gRPC tests
description: Use `bufconn` with `passthrough:///bufnet` for fast, port-free in-process `grpc-go` tests.
tags: [testing]
x-bp-when: grpc-go
---

**What.** In Go unit and integration tests for gRPC handlers, interceptors, and
clients, wire the server and client over `google.golang.org/grpc/test/bufconn`
(an in-memory `net.Listener`) with `grpc.NewClient("passthrough:///bufnet", grpc.WithContextDialer(...))`
instead of binding ephemeral TCP ports on `127.0.0.1:0`.

**Why.** `bufconn` exercises the full real gRPC wire stack — protobuf
serialization, HTTP/2 framing, deadlines, status details, metadata, and
interceptors — without touching the OS network stack, hitting firewall prompts,
colliding on ports, or leaving `TIME_WAIT` sockets across parallel `t.Parallel()`
subtests. Tests run in microseconds instead of milliseconds and stay hermetic
in restricted CI sandboxes.

**How.**

```go
func newTestClient(t *testing.T, svc pb.UserServiceServer) pb.UserServiceClient {
    t.Helper()
    lis := bufconn.Listen(1 << 20) // 1 MiB in-memory pipe

    srv := grpc.NewServer(
        grpc.ChainUnaryInterceptor(/* same interceptors as prod */),
    )
    pb.RegisterUserServiceServer(srv, svc)
    go func() { _ = srv.Serve(lis) }()
    t.Cleanup(func() {
        srv.GracefulStop()
        _ = lis.Close()
    })

    conn, err := grpc.NewClient("passthrough:///bufnet",
        grpc.WithContextDialer(func(ctx context.Context, _ string) (net.Conn, error) {
            return lis.DialContext(ctx)
        }),
        grpc.WithTransportCredentials(insecure.NewCredentials()),
    )
    if err != nil {
        t.Fatalf("new bufconn client: %v", err)
    }
    t.Cleanup(func() { _ = conn.Close() })
    return pb.NewUserServiceClient(conn)
}
```

Note the `passthrough:///` scheme: because `grpc.NewClient` defaults to the
`dns` resolver ([GRPC-027](../performance/GRPC-027--grpc-newclient-over-dial.md)), custom in-memory
dialers need `passthrough:///bufnet` so gRPC does not perform a DNS lookup for
`bufnet`.

**When NOT to apply.** Tests that specifically verify TCP/TLS handshakes, mTLS
cert verification, DNS round-robin load balancing, or kernel socket keepalive
behavior need real loopback listeners (`net.Listen("tcp", "127.0.0.1:0")`).
