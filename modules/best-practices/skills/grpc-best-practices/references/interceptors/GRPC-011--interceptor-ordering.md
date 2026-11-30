---
type: Best-Practice Rule
title: Cross-cutting concerns (recovery, logging, auth, validation) live in interceptors, with deliberate ordering
description: "Cross-cutting concerns live in unary and stream interceptors, ordered outside-in: recovery, logging (outside auth), auth, validation."
tags: [observability, auth]
x-bp-when: server
---

**What.** Panic recovery, structured request logging, authentication/authorization,
rate limiting, and schema validation live in server interceptors — not copy-pasted
blocks in each handler. Wire them with `grpc.ChainUnaryInterceptor` and
`grpc.ChainStreamInterceptor`, ordered outside-in: **recovery -> logging -> auth -> validation -> handler**.
Use `StatsHandler` ([GRPC-029](GRPC-029--otel-stats-handler.md)) for OpenTelemetry tracing and metrics.

**Why.** Copy-pasted concern code drifts — one handler forgets auth and ships
an unauthenticated RPC; another skips logging and breaks audit trails. Order
matters because chains run outside-in: recovery must wrap everything inside
it; logging must sit *outside* auth so rejected `UNAUTHENTICATED` and
`PERMISSION_DENIED` attempts are still logged (putting logging inside auth
makes brute-force and misconfigured-token failures invisible); auth must run
before validation and handler logic so unauthenticated callers cannot probe
business rules.

**How.**

```go
s := grpc.NewServer(
    grpc.StatsHandler(otelgrpc.NewServerHandler()), // tracing & metrics (GRPC-029)
    grpc.ChainUnaryInterceptor(
        recovery.UnaryServerInterceptor(recoveryOpts...),     // 1. outermost: catch all panics
        logging.UnaryServerInterceptor(slogLogger, logOpts...), // 2. log every call, including auth rejects
        auth.UnaryServerInterceptor(authFunc),                // 3. authn/authz before validation
        protovalidate_mw.UnaryServerInterceptor(validator),   // 4. validate request closest to handler
    ),
    grpc.ChainStreamInterceptor(
        recovery.StreamServerInterceptor(recoveryOpts...),
        logging.StreamServerInterceptor(slogLogger, logOpts...),
        auth.StreamServerInterceptor(authFunc),
        protovalidate_mw.StreamServerInterceptor(validator),
    ),
)
```

Register both the unary and stream chains — unary interceptors do not cover
streaming RPCs.

**When NOT to apply.** Per-RPC business logic that only one handler understands
stays in the handler. Interceptors run on every request's hot path — keep them
fast and side-effect-free on success; expensive work (JWKS fetches, remote
policy lookups) needs caching or a dedicated service boundary.
