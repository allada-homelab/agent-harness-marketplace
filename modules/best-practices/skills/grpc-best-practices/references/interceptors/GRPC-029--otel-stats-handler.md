---
type: Best-Practice Rule
title: Instrument gRPC with OpenTelemetry `StatsHandler`, not deprecated OTel interceptors
description: Instrument `grpc-go` with OpenTelemetry `StatsHandler` (`otelgrpc.NewServerHandler`/`NewClientHandler`), not deprecated OTel interceptors.
tags: [observability, deprecation]
x-bp-when: grpc-go
---

**What.** Wire distributed tracing and RPC metrics on `grpc-go` servers and
clients with `otelgrpc.NewServerHandler()` / `otelgrpc.NewClientHandler()`
passed to `grpc.StatsHandler(...)`, not the deprecated
`otelgrpc.UnaryServerInterceptor` / `StreamServerInterceptor` APIs.

**Why.** The OpenTelemetry Go `otelgrpc` interceptors are deprecated because
interceptors cannot observe transport-level timing, connection/stream lifecycle
events, wire message sizes, or retries accurately — they wrap only handler
execution and miss client retries, header/trailer framing, and stream-close
failures. `grpc.StatsHandler` hooks directly into `grpc-go`'s `stats.Handler`
callbacks for both unary and streaming RPCs in one option, propagates W3C
`traceparent` metadata automatically, and emits semantic-convention spans and
metrics.

**How.**

```go
import (
    "go.opentelemetry.io/contrib/instrumentation/google.golang.org/grpc/otelgrpc"
    "google.golang.org/grpc"
)

// Server
s := grpc.NewServer(
    grpc.StatsHandler(otelgrpc.NewServerHandler()),
    grpc.ChainUnaryInterceptor(/* recovery, logging, auth, validation */),
)

// Client
conn, err := grpc.NewClient(target,
    grpc.WithTransportCredentials(creds),
    grpc.WithStatsHandler(otelgrpc.NewClientHandler()),
)
```

Register a global `otel.SetTracerProvider`, `otel.SetMeterProvider`, and
`otel.SetTextMapPropagator(propagation.NewCompositeTextMapPropagator(propagation.TraceContext{}, propagation.Baggage{}))`
at process startup (or pass explicit options to `NewServerHandler`/`NewClientHandler`).

**When NOT to apply.** Services that do not emit OpenTelemetry telemetry (e.g.
standalone local CLIs) don't need `otelgrpc`. Never mix `otelgrpc` interceptors
and `otelgrpc` `StatsHandler` on the same server or client — that creates
duplicate spans and double-counted metrics.
