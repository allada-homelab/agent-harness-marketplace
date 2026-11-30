---
type: Best-Practice Rule
title: Recover panics in a server interceptor; grpc-go has none built in
description: Recover panics in unary and stream server interceptors (`grpc-go` has none built in) and log with `slog.ErrorContext` so one bad handler cannot crash the process.
tags: [error-handling, logging]
x-bp-when: grpc-go
---

**What.** Install a panic recovery interceptor for both unary and streaming
RPCs (via `grpc.ChainUnaryInterceptor` / `grpc.ChainStreamInterceptor`,
outermost per [GRPC-011](GRPC-011--interceptor-ordering.md)) so a panicking handler logs the panic and
stack with `slog.ErrorContext` and returns `codes.Internal` while the server
keeps serving.

**Why.** Unlike `net/http`, an uncaught panic in a `grpc-go` handler crashes
the entire process: the serving goroutine panics and `grpc-go` does not recover
it. One malformed input that nil-derefs any handler takes down every other
in-flight RPC on the pod. Recovery at the interceptor is the gRPC analog of
[GO-006](../../../go-best-practices/references/errors/GO-006--return-errors-not-panic.md)'s process-boundary
discipline, at the right unit (per-RPC, not per-process).

**How.**

Use `go-grpc-middleware/v2/interceptors/recovery` (or a small custom
interceptor) wired through `ChainUnaryInterceptor` and `ChainStreamInterceptor`:

```go
recoveryOpts := []recovery.Option{
    recovery.WithRecoveryHandlerContext(func(ctx context.Context, p any) error {
        slog.ErrorContext(ctx, "grpc handler panic",
            "panic", p,
            "stack", string(debug.Stack()),
        )
        return status.Error(codes.Internal, "internal error")
    }),
}

s := grpc.NewServer(
    grpc.ChainUnaryInterceptor(
        recovery.UnaryServerInterceptor(recoveryOpts...),
        // ... logging, auth, validation (GRPC-011)
    ),
    grpc.ChainStreamInterceptor(
        recovery.StreamServerInterceptor(recoveryOpts...),
        // ... matching stream interceptors
    ),
)
```

**When NOT to apply.** Recovery is a safety net, not a license to panic — a
codebase that relies on recovery hides bugs
([GO-006](../../../go-best-practices/references/errors/GO-006--return-errors-not-panic.md) still applies
inside handlers). Always register the stream recovery interceptor too: unary
recovery does not protect streaming handlers.
