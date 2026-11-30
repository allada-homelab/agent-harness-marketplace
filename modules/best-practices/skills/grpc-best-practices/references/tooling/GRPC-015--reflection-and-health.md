---
type: Best-Practice Rule
title: Enable server reflection in dev for grpcurl/grpcui; wire health checking (`grpc.health.v1`) for production probes
description: Enable server reflection in dev for `grpcurl`/`grpcui`; wire `grpc.health.v1` (overall `""` and named services) and prefer Kubernetes native `grpc:` probes.
tags: [health-checks, kubernetes]
x-bp-when: server
---

**What.** Production servers register the standard health service
(`grpc.health.v1`) and set serving status for both the overall server `""` and
each named service (required by client-side health checking,
[GRPC-028](../performance/GRPC-028--client-health-checking.md)). In Kubernetes 1.24+, use native `grpc:`
readiness/liveness probes rather than bundling `grpc-health-probe` into minimal
container images. Register server reflection only in dev or on an internal
admin port so `grpcurl`/`grpcui` can inspect methods without `.proto` files.

**Why.** Load balancers, Kubernetes probes, and health-checking clients rely on
`grpc.health.v1` because an open TCP port doesn't tell you whether dependencies
are ready or the pod is draining. On scratch/distroless Go containers
([GOC-004](../../../containers-best-practices/references/go/GOC-004--distroless-static-base.md)), native
Kubernetes `grpc:` probes avoid shipping a second static binary or shell inside
the image. Reflection is dev ergonomics, not a production signal — exposing it
publicly leaks every service, method, and message schema.

**How.**

```go
import (
    "google.golang.org/grpc/health"
    "google.golang.org/grpc/health/grpc_health_v1"
    "google.golang.org/grpc/reflection"
)

hs := health.NewServer()
hs.SetServingStatus("", grpc_health_v1.HealthCheckResponse_SERVING)
hs.SetServingStatus(pb.UserService_ServiceDesc.ServiceName, grpc_health_v1.HealthCheckResponse_SERVING)
grpc_health_v1.RegisterHealthServer(s, hs)

if dev {
    reflection.Register(s) // grpcurl -plaintext localhost:50051 list
}
```

Kubernetes native gRPC readiness probe (no extra probe binary needed in the
image):

```yaml
readinessProbe:
  grpc:
    port: 50051
    service: acme.users.v1.UserService # omit to probe "" (overall server)
  initialDelaySeconds: 5
  periodSeconds: 10
```

Outside Kubernetes (e.g. Docker Compose or bare metal), use `grpc-health-probe -addr=:50051`
or a tiny health subcommand in your own binary ([GOC-004](../../../containers-best-practices/references/go/GOC-004--distroless-static-base.md)).

**When NOT to apply.** Never enable reflection on an internet-exposed public
port without gating it behind an env flag or internal admin listener. Health
checking is unnecessary for services nobody probes or load-balances (one-shot
CLI tools, batch jobs).
