---
name: grpc-best-practices
description: Use when working with gRPC — .proto files and Protobuf Editions / proto3 schema design, buf or protoc generation, protovalidate, grpc-go / grpcio / grpclib servers and clients, google.rpc status codes and rich errors, deadlines, retries, streaming RPCs, interceptors, otelgrpc StatsHandler, TLS / mTLS credentials, server reflection and grpcurl, health checking, channelz, grpc.NewClient, keepalive, message-size limits, or Connect / gRPC-Web gateways. Covers the GRPC- rule family; protocol rules apply to any language and code examples use grpc-go. For the Go language itself, see go-best-practices.
user-invocable: false
---

# gRPC best practices

A curated rule set for designing and operating gRPC APIs. Each rule
has a stable ID and a one-line summary. Full **What / Why / How /
When-not-to-apply** entries live in `./references/`.

Protocol-level rules apply to any gRPC implementation; code examples
are `grpc-go`. Language-level Go concerns (errors, contexts, tooling)
live in [`go-best-practices`](../go-best-practices/SKILL.md);
container packaging lives in
[`containers-best-practices`](../containers-best-practices/SKILL.md).

## Start here — read `./references/`, not just the rule index

The rule index below is a **map, not the full guidance** — one-line
summaries omit critical flags, wire footguns, and exceptions.

1. Run the `## Applicability` checks below to see which tags apply to the repo.
2. Scan the relevant section(s) for rule IDs that match the task.
3. For each rule you intend to apply or flag, open the corresponding
   `./references/` file and read the full **What / Why / How / When
   NOT to apply** entry — never guess APIs or caveats from the summary.
4. Cite the stable `GRPC-NNN` ID when explaining a change.

## When to apply this skill

Activate when any of these are true:

- A `.proto` file, `buf.yaml`, `buf.gen.yaml`, `buf.lock`, or generated `*.pb.go` / gRPC stub file is in context.
- The user is building or reviewing a gRPC service, client, or browser gateway: schema design, Protobuf Editions, status codes, deadlines, retries, streaming, interceptors, `otelgrpc`, TLS/mTLS, health checks, or reflection.
- The user mentions gRPC tooling: `buf`, `protoc`, `protovalidate`, `grpcurl`, `grpcui`, `grpc-health-probe`, `grpcdebug`, `channelz`, `bufconn`, or Connect / gRPC-Web.
- The user references a `GRPC-` rule ID.

## Coverage

Topics the rule index covers, for matching against the task at hand:

- **Proto design** — additive evolution & `reserved`, explicit field presence, Editions 2024, dedicated request/response pairs, enum `_UNSPECIFIED`, `Timestamp`/`Duration`/`FieldMask`, cursor pagination, versioned packages.
- **Error model** — canonical `google.rpc.Code`, `ErrorInfo` / `BadRequest` details, service-boundary error translation.
- **Reliability & streaming** — client deadlines (`status.Code`), context propagation, unary vs streaming, stream cancellation, service-config `retryPolicy`, wait-for-ready, stream `Send`/`Recv` safety and draining.
- **Interceptors & RPC plumbing** — interceptor chain ordering, panic recovery, `buf.validate` / `protovalidate`, OpenTelemetry `StatsHandler`, `Unimplemented*Server`, safe `metadata` handling.
- **Security** — production TLS, per-RPC bearer auth, mTLS, dynamic cert rotation (`GetCertificate`).
- **Tooling & operations** — `buf` lint/breaking/gen CI gates, reflection & K8s native `grpc.health.v1`, `channelz`, graceful shutdown drain, `bufconn` tests, Connect / gRPC-Web / Envoy transcoding.
- **Performance & connections** — shared channels & keepalive, message-size limits, `grpc.NewClient`, client-side health checking, `MaxConnectionAge` & `MaxConcurrentStreams`.

## Applicability

| Tag | Applies when | Detect |
|---|---|---|
| `proto` | The repo defines or manages `.proto` schemas / `buf` config | `git ls-files -- '*.proto' 'buf.yaml' 'buf.gen.yaml' \| grep -q .` |
| `server` | The repo implements a gRPC server | `git grep -qE 'grpc\.NewServer\|Register[A-Za-z0-9_]+Server\|grpc\.server\('` |
| `client` | The repo dials or calls a gRPC service | `git grep -qE 'grpc\.NewClient\|grpc\.Dial\|grpc\.insecure_channel\|grpc\.secure_channel'` |
| `streaming` | The repo defines or consumes streaming RPCs | `git grep -qE '\([[:space:]]*stream[[:space:]]+\|ServerStreamingServer\|ClientStreamingServer\|BidiStreamingServer\|\.Recv\('` |
| `grpc-go` | The repo uses `google.golang.org/grpc` in Go | `git grep -q 'google\.golang\.org/grpc' -- go.mod` |
| `multi-backend` | A client balances across multiple backends (`round_robin` / `dns:///`) | `git grep -qE 'round_robin\|dns:///\|healthCheckConfig'` |

Rules were last checked on 2026-11-30 against `grpc-go` v1.85, `buf` v1.75 / Protobuf Editions 2024, `protovalidate`, and OpenTelemetry `otelgrpc`.

## Rules — Proto design

See [`references/proto-design.md`](./references/proto-design.md).

- **GRPC-001** — Field numbers are permanent: evolve schemas additively; never renumber, repurpose, or change a field's type; mark removals `reserved`. _(when: proto)_
- **GRPC-002** — Distinguish "unset" from zero with explicit field presence (`edition = "2024"` default `EXPLICIT` / `Has*()`, or proto3 `optional`). _(when: proto)_
- **GRPC-003** — Dedicated `XxxRequest`/`XxxResponse` pair per RPC; messages are nouns, RPCs are verb+noun. _(when: proto)_
- **GRPC-019** — Reserve enum `0` for a `_UNSPECIFIED` sentinel; never put a real value there. _(when: proto)_
- **GRPC-020** — Model time with `google.protobuf.Timestamp`/`Duration`, not raw `int64` or strings; guard `nil` before `AsTime()`. _(when: proto)_
- **GRPC-021** — Paginate unbounded `List` RPCs with `page_size`/`page_token`/`next_page_token`. _(when: proto)_
- **GRPC-022** — Write new schemas in protobuf editions (`edition = "2024"`), pinned to the newest edition every plugin and runtime in the build supports. _(when: proto)_ _(requires protoc>=32 or buf>=1.68)_
- **GRPC-036** — Use versioned proto packages (`<org>.<domain>.v1`) matching the directory layout. _(when: proto)_

## Rules — Error model

See [`references/error-model.md`](./references/error-model.md).

- **GRPC-004** — Return canonical `google.rpc.Code` values mapped from your domain; never invent codes or leak HTTP/transport assumptions.
- **GRPC-005** — Add machine-readable detail (`google.rpc.ErrorInfo`, `BadRequest`) via `status.WithDetails` (checking its error) so clients branch on data, not message strings.
- **GRPC-006** — Translate internal errors to gRPC status only at the service boundary; preserve context/domain errors, log unknown causes with `slog.ErrorContext`, and return generic `INTERNAL`. _(when: server)_

## Rules — Reliability and streaming

See [`references/reliability.md`](./references/reliability.md).

- **GRPC-007** — Clients set a deadline on every RPC (`context.WithTimeout`) and check `status.Code(err) == codes.DeadlineExceeded`, not `errors.Is(err, context.DeadlineExceeded)`. _(when: client)_
- **GRPC-008** — Handlers honor the context: check `ctx.Err()`, propagate `ctx` downstream, and return promptly without zombie work. _(when: server)_
- **GRPC-009** — Choose unary vs streaming honestly: a paginated or `repeated` unary message beats a stream of thousands of tiny messages. _(when: streaming)_
- **GRPC-010** — Server streams must stop on client cancel: bound work by `stream.Context()`, handle send errors, and return on `Done`. _(when: streaming)_
- **GRPC-023** — Retry through a per-method `retryPolicy` in the service config, not hand-written loops; list codes beyond `UNAVAILABLE` only for idempotent methods. _(when: client)_
- **GRPC-026** — Set wait-for-ready (`grpc.WaitForReady(true)`) on calls that should outlast a backend restart, always under a deadline. _(when: client)_
- **GRPC-033** — Never call `Send` concurrently or `Recv` concurrently on the same stream, and always drain or cancel client streams to avoid leaking HTTP/2 slots. _(when: streaming)_

## Rules — Interceptors and RPC plumbing

See [`references/interceptors.md`](./references/interceptors.md).

- **GRPC-011** — Cross-cutting concerns live in unary and stream interceptors, ordered outside-in: recovery, logging (outside auth), auth, validation. _(when: server)_
- **GRPC-012** — Recover panics in unary and stream server interceptors (`grpc-go` has none built in) and log with `slog.ErrorContext` so one bad handler cannot crash the process. _(when: grpc-go)_
- **GRPC-013** — Validate with `buf.validate` + a `protovalidate` unary and stream interceptor (runtime CEL evaluation); return `INVALID_ARGUMENT`, not hand-rolled checks. _(when: proto)_
- **GRPC-029** — Instrument `grpc-go` with OpenTelemetry `StatsHandler` (`otelgrpc.NewServerHandler`/`NewClientHandler`), not deprecated OTel interceptors. _(when: grpc-go)_
- **GRPC-030** — Embed `Unimplemented<Service>Server` (never `Unsafe*`) in `grpc-go` servers for forward compatibility. _(when: grpc-go)_
- **GRPC-031** — Use `metadata.AppendToOutgoingContext` (never `NewOutgoingContext` wiping trace/auth headers) and never mutate the map from `metadata.FromIncomingContext`. _(when: grpc-go)_

## Rules — Security

See [`references/security.md`](./references/security.md).

- **GRPC-018** — Run production gRPC over TLS; `insecure.NewCredentials()` is dev-only.
- **GRPC-037** — Pass per-RPC auth via `PerRPCCredentials` (`Authorization: Bearer`), use mTLS for workload identity, and rotate certs dynamically via `tls.Config.GetCertificate`.

## Rules — Tooling and operations

See [`references/tooling.md`](./references/tooling.md).

- **GRPC-014** — Manage schemas with `buf` (`buf.yaml`, `buf.gen.yaml`, `buf.lock`); gate CI on `buf lint`, `buf breaking --against` (with `fetch-depth: 0`), and zero generation drift. _(when: proto)_
- **GRPC-015** — Enable server reflection in dev for `grpcurl`/`grpcui`; wire `grpc.health.v1` (overall `""` and named services) and prefer Kubernetes native `grpc:` probes. _(when: server)_
- **GRPC-024** — Serve `channelz` on an internal admin port and inspect it with `grpcdebug`; never on the public port. _(when: grpc-go)_ _(requires grpc-go>=1.12 (preview: channelz))_
- **GRPC-025** — Drain on shutdown: capture `s.Serve` errors, flip health `NOT_SERVING` first, then `GracefulStop` with a forced `Stop` deadline. _(when: server)_
- **GRPC-034** — Use `bufconn` with `passthrough:///bufnet` for fast, port-free in-process `grpc-go` tests. _(when: grpc-go)_
- **GRPC-035** — Expose browser and HTTP/1.1 APIs via Connect (`connectrpc.com`), gRPC-Web, or Envoy/gRPC-Gateway — never raw HTTP/2 gRPC to browsers.

## Rules — Performance and connections

See [`references/performance.md`](./references/performance.md).

- **GRPC-016** — Reuse one client connection per backend process (HTTP/2 multiplexes); never dial per call; configure keepalive matching server `MinTime`. _(when: client)_
- **GRPC-017** — Set `MaxRecvMsgSize`/`MaxSendMsgSize` deliberately; the 4 MiB default fails loudly — stream or batch instead of unbounded limits.
- **GRPC-027** — Create channels with `grpc.NewClient`; `grpc.Dial`/`DialContext` are deprecated and default to `passthrough`, breaking DNS-based `round_robin`. _(when: grpc-go)_
- **GRPC-028** — Turn on client-side health checking with `healthCheckConfig` in the service config and blank-import `google.golang.org/grpc/health`, or the config is ignored. _(when: multi-backend)_
- **GRPC-032** — Set server `MaxConnectionAge` (with `MaxConnectionAgeGrace`) for L4/Kubernetes pod rebalancing and bound `MaxConcurrentStreams`. _(when: server)_
