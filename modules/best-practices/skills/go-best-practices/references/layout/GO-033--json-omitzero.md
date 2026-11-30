---
type: Best-Practice Rule
title: Use `omitzero` instead of `omitempty` for struct and `time.Time` JSON fields
description: Use `omitzero` instead of `omitempty` for struct and `time.Time` JSON fields.
tags: [compatibility]
x-bp-requires: go>=1.24
---

**What.** Tag optional struct-typed and `time.Time` fields with
`json:"field,omitzero"` instead of `json:"field,omitempty"`. For custom
types that define non-trivial emptiness, implement `IsZero() bool` so
`encoding/json` honors it automatically.

**Why.** `encoding/json`'s `omitempty` never considers a non-pointer struct
empty — a zero `time.Time` tagged `json:"deleted_at,omitempty"` still
serializes as `"deleted_at":"0001-01-01T00:00:00Z"`, and an unset nested
struct serializes as `{}`. For years the workaround was turning value fields
into pointers (`*time.Time`, `*Address`), adding nil-check boilerplate and
heap allocations solely to make JSON omission work. Go 1.24 added `omitzero`,
which omits any zero value — including structs, `time.Time` (via its
`IsZero() bool` method), and custom types implementing `IsZero() bool` —
without pointers.

**How.**

```go
type Event struct {
	ID        string    `json:"id"`
	DeletedAt time.Time `json:"deleted_at,omitzero"` // omitted when time.Time{}.IsZero()
	Meta      Metadata  `json:"meta,omitzero"`       // omitted when Metadata{} is all zero
}
```

Combine `omitempty,omitzero` when you want both empty slices/maps (`[]T{}`
with `len == 0`, which `omitempty` drops) and zero values (`nil` or zero
structs, which `omitzero` drops) omitted.

**When NOT to apply.** Empty non-nil slices and maps (`[]string{}`) are *not*
zero values, so `omitzero` alone still marshals them as `[]` or `{}` — keep
`omitempty` when you specifically want an allocated empty collection omitted.
On modules targeting Go < 1.24, `omitzero` is silently ignored as an unknown
tag option; keep pointer fields until the `go` directive reaches `1.24`.
