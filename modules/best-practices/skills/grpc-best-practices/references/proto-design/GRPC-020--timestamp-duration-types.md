---
type: Best-Practice Rule
title: Model time with `google.protobuf.Timestamp`/`Duration`, not raw `int64` or strings
description: Model time with `google.protobuf.Timestamp`/`Duration`, not raw `int64` or strings; guard `nil` before `AsTime()`.
tags: [schema]
x-bp-when: proto
---

**What.** An instant is `google.protobuf.Timestamp`; a span is
`google.protobuf.Duration`; the set of fields a partial update touches is
`google.protobuf.FieldMask`. Import these from `google/protobuf/*.proto`
instead of inventing `int64 created_at` or `string expires_in`. Always check
for `nil` (and `IsValid()`) before calling `.AsTime()` or `.AsDuration()` in Go.

**Why.** `int64 created_at` carries no unit — seconds or milliseconds is a
comment at best, and the classic cross-team integration bug is one side writing
millis into a field the other reads as seconds. Dates land in 1970 or the year
53000 and nothing errors, because both are valid `int64`s; there's no timezone
semantics either. The well-known types put the unit in the type (seconds +
nanos since UTC epoch), come with generated helpers (`timestamppb`,
`durationpb`), and map canonically to RFC 3339 (`2026-08-16T01:30:15.010Z`) and
seconds strings (`"3.000000001s"`) in JSON gateways.

One sharp Go footgun: calling `(*timestamppb.Timestamp)(nil).AsTime()` does
**not** panic and does **not** return `time.Time{}` (zero time) — it returns
`time.Unix(0, 0).UTC()` (`1970-01-01T00:00:00Z`), silently turning an omitted
timestamp into the Unix epoch. Always guard presence before converting.

**How.**

```proto
import "google/protobuf/duration.proto";
import "google/protobuf/field_mask.proto";
import "google/protobuf/timestamp.proto";

message Session {
  string                    id         = 1;
  google.protobuf.Timestamp created_at = 2;
  google.protobuf.Duration  ttl        = 3;
}

message UpdateSessionRequest {
  Session                   session     = 1;
  google.protobuf.FieldMask update_mask = 2; // which fields to write
}
```

```go
s.SetCreatedAt(timestamppb.New(time.Now().UTC())) // or s.CreatedAt = ... in Open API

var created time.Time
if ts := s.GetCreatedAt(); ts != nil && ts.IsValid() {
    created = ts.AsTime()
}
```

**When NOT to apply.** An existing wire contract already speaking epoch ints is
a real reason not to churn — add the well-known type as a *new* field and
deprecate the old one rather than changing a field's type ([GRPC-001](GRPC-001--field-number-permanence.md)).
A `Timestamp` is a nested message (tag + length prefix + two fields vs a single
scalar), so on a measured hot path shipping millions of tiny messages per
second an explicit unit-suffixed scalar (`int64 timestamp_unix_nanos`) can be
justified — measure first before giving up type safety.
