---
type: Best-Practice Rule
title: Standardize service logging on `log/slog` with `*Context`, typed attributes, and JSON in production
description: Standardize service logging on `log/slog` (`*Context` methods, typed `slog.Attr`, JSON handler in prod); never `log.Printf` or `fmt.Println` in services.
tags: [logging, observability]
x-bp-when: binary
---

**What.** Use the standard library's `log/slog` for structured logging in
services: configure `slog.NewJSONHandler` in production (and `TextHandler` for
local human terminals), call the context-aware methods (`InfoContext`,
`WarnContext`, `ErrorContext`), and pass strongly typed attributes
(`slog.String`, `slog.Int`, `slog.Any("err", err)`) rather than `fmt.Sprintf`
format strings. Never use `log.Printf` or `fmt.Println` in production services.

**Why.** Unstructured `log.Printf("failed for user %d: %v", id, err)` output
forces fragile regexes in log aggregators, breaks on newlines or spaces in
user input (log injection), and cannot carry trace/request IDs from `ctx`.
`log/slog` ships in the standard library with zero external dependencies,
low-allocation typed attributes (`slog.Attr`), safe JSON escaping, and a
`slog.Handler` interface (tested with `slogtest`, GO-023) that injects
`trace_id` / `request_id` automatically from `ctx`.

**How.**

```go
logger := slog.New(slog.NewJSONHandler(os.Stdout, &slog.HandlerOptions{
	Level: slog.LevelInfo,
}))
slog.SetDefault(logger)

// In handlers/services — always pass ctx and structured key-value pairs:
logger.ErrorContext(ctx, "load user failed",
	slog.Int64("user_id", userID),
	slog.Any("err", err),
)
```

Inject `*slog.Logger` into service structs (or enrich via `logger.With(...)`)
so tests can pass a discard or buffer-backed logger instead of mutating global
state.

**When NOT to apply.** Reusable libraries should generally return wrapped
errors (GO-004) rather than logging directly; if a library must emit diagnostic
logs, accept an optional `*slog.Logger` (defaulting to `slog.DiscardHandler`
on Go 1.24+). Short-lived CLI tools writing human-readable output to stdout
should use `fmt.Fprintln` for user output and `fmt.Fprintln(os.Stderr, ...)`
for errors; reserve `slog` for structured operational diagnostics.
