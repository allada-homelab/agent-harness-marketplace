---
type: Best-Practice Rule
title: Wrap errors with `%w` to preserve the cause
description: Wrap errors with `%w` (and combine independent errors with `errors.Join`) to preserve the cause for `errors.Is`/`errors.AsType`.
tags: [error-handling]
---

**What.** When returning an error up the call stack, add context and keep the
cause addressable: `fmt.Errorf("load user %d: %w", id, err)`. Use `%w`, not
`%v` or string concatenation, so `errors.Is` and `errors.AsType` still see
the wrapped cause. When combining multiple independent errors, use
`errors.Join` (or multiple `%w` verbs).

**Why.** With `%v` or `fmt.Sprintf("%s: %v", ...)`, the cause is flattened into
text: `errors.Is(err, sql.ErrNoRows)` and typed checks via `errors.AsType`
silently stop matching. The symptom is a handler that "never" catches its own
not-found/retryable error after one refactor added a wrap — a 500 where a 404
or a retry was intended. `%w` and `errors.Join` give you both readable context
in logs *and* a cause tree the runtime can still traverse.

**How.**

```go
func LoadUser(ctx context.Context, db *sql.DB, id int64) (*User, error) {
	var u User
	err := db.QueryRowContext(ctx,
		"SELECT id, name FROM users WHERE id = $1", id,
	).Scan(&u.ID, &u.Name)
	if err != nil {
		return nil, fmt.Errorf("load user %d: %w", id, err)
	}
	return &u, nil
}
```

Combine independent errors while preserving every branch for `errors.Is` /
`errors.AsType`:

```go
if err := errors.Join(primaryErr, cleanupErr); err != nil {
	return err
}
```

**When NOT to apply.** When the inner error must not escape — it carries a
secret, a host-specific path, or internal detail meant for server-side logs
only — wrap with `%v` (or a plain message) so the cause is hidden, and log the
real error inside. Don't wrap an error with no added context
(`fmt.Errorf("%w", err)`) — that's pure noise.
