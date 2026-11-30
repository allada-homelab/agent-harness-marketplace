---
type: Best-Practice Rule
title: Translate internal errors to gRPC status only at the service boundary
description: Translate internal errors to gRPC status only at the service boundary; preserve context/domain errors, log unknown causes with `slog.ErrorContext`, and return generic `INTERNAL`.
tags: [error-handling, logging]
x-bp-when: server
---

**What.** The service boundary is where plain domain/infrastructure errors
become gRPC status errors. Don't let raw database errors, SQL queries, stack
traces, or internal type names escape to clients. Preserve context cancellation
and deadline errors (`context.Canceled`, `context.DeadlineExceeded`), map known
domain errors to canonical codes ([GRPC-004](GRPC-004--canonical-status-codes.md)), log unexpected causes
server-side with `slog.ErrorContext`, and return `codes.Internal` with a
generic message for unknown failures.

**Why.** A leaked SQL error or raw stack is a debugging gift to anyone probing
your service — and often exposes PII (a row value appears in the error text).
Blindly mapping *every* `err != nil` to `codes.Internal` is equally broken: it
turns expected `ErrNotFound` domain errors and client cancellations/deadlines
([GRPC-008](../reliability/GRPC-008--handler-context-honoring.md)) into false 5xx/Internal alerts.
Translating at the boundary keeps the rest of the codebase free of gRPC types —
the gRPC analog of [GO-006](../../../go-best-practices/references/errors/GO-006--return-errors-not-panic.md)'s
boundary discipline.

**How.**

```go
func (s *usersSvc) GetUser(ctx context.Context, req *pb.GetUserRequest) (*pb.GetUserResponse, error) {
    u, err := s.repo.Find(ctx, req.GetUserId())
    if err != nil {
        switch {
        case errors.Is(err, context.Canceled), errors.Is(err, context.DeadlineExceeded):
            return nil, status.FromContextError(err).Err()
        case errors.Is(err, domain.ErrUserNotFound):
            return nil, status.Error(codes.NotFound, "user not found")
        default:
            slog.ErrorContext(ctx, "get user failed", "user_id", req.GetUserId(), "err", err)
            return nil, status.Error(codes.Internal, "internal error")
        }
    }
    return &pb.GetUserResponse{User: u.ToProto()}, nil
}
```

When many RPCs share the same domain-to-status mapping, centralize it in a
small helper or boundary interceptor so handlers never forget to preserve
context errors or redact unknown causes.

**When NOT to apply.** Inside domain packages, repositories, or in-process
helpers: returning `status.Error` there couples business logic to gRPC
transport. In a local dev environment you control, returning richer internal
error messages can be toggled behind a dev flag, but keep the mapping in one
boundary layer so production behavior is uniform.
