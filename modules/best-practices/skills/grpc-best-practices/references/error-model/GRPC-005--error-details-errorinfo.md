---
type: Best-Practice Rule
title: Add machine-readable detail with `google.rpc.ErrorInfo`/`status.WithDetails`
description: Add machine-readable detail (`google.rpc.ErrorInfo`, `BadRequest`) via `status.WithDetails` (checking its error) so clients branch on data, not message strings.
tags: [error-handling]
---

**What.** When a client must branch programmatically — refresh a token, change
scope, retry with a backoff hint, or highlight invalid form fields — attach
structured detail via `google.rpc.ErrorInfo` (fields: `reason`, `domain`,
`metadata`) or `google.rpc.BadRequest` with `status.New(...).WithDetails(...)`.
Reserve the human message for logs and UI, and always check the error returned
by `WithDetails`.

**Why.** The code alone (`PERMISSION_DENIED`) doesn't tell a program *why* or
*what to do*; parsing the human message string for behavior is brittle
(localization, drift, non-contract text). Encoding the reason as data — e.g.
`reason: "SCOPE_UPGRADE_REQUIRED"` with the offending scope in `metadata` —
lets a client branch on a stable, typed value. Silently ignoring the error from
`WithDetails` can return a nil `*status.Status` (which panics on `st.Err()`) if
a detail message fails to marshal.

**How.**

```go
st := status.New(codes.PermissionDenied, "scope not allowed")
if detailed, err := st.WithDetails(&errdetails.ErrorInfo{
    Reason:   "SCOPE_UPGRADE_REQUIRED",
    Domain:   "iam.example.com",
    Metadata: map[string]string{"required_scope": "users:write"},
}); err == nil {
    st = detailed
} else {
    slog.ErrorContext(ctx, "attach error details failed", "err", err)
}
return nil, st.Err()
```

Client reads it back with `status.Convert(err)` and ranges over `st.Details()`,
which yields already-unmarshalled detail messages to type-assert:

```go
st := status.Convert(err)
for _, d := range st.Details() {
    if info, ok := d.(*errdetails.ErrorInfo); ok {
        // branch on info.GetReason() / info.GetMetadata()
    }
}
```

For a request rejected on several fields by a hand-written check (one the
`buf.validate` interceptor of [GRPC-013](../interceptors/GRPC-013--protovalidate-interceptor.md) cannot
express: cross-field rules, uniqueness against the database), return
`INVALID_ARGUMENT` with one `errdetails.BadRequest` that lists every bad field:

```go
st := status.New(codes.InvalidArgument, "invalid request")
if detailed, err := st.WithDetails(&errdetails.BadRequest{
    FieldViolations: []*errdetails.BadRequest_FieldViolation{
        {Field: "email", Description: "must contain @"},
        {Field: "address.zip", Description: "must be 5 digits"},
    },
}); err == nil {
    st = detailed
} else {
    slog.ErrorContext(ctx, "attach bad request details failed", "err", err)
}
return nil, st.Err()
```

`Field` is the dot-separated path of the proto field. Include at most one
`BadRequest` ([AIP-193](https://google.aip.dev/193): "Each type of detail
payload must be included at most once"); the [GRPC-013](../interceptors/GRPC-013--protovalidate-interceptor.md)
interceptor already attaches `buf.validate.Violations`, so don't duplicate it.

**When NOT to apply.** Terminal, self-explanatory errors (`NOT_FOUND` where the
client only reports "missing") don't need extra detail payloads — add
`ErrorInfo` or `BadRequest` the moment a client must branch programmatically.
Always check the error returned by `WithDetails` so a marshaling failure never
dereferences a nil status.
