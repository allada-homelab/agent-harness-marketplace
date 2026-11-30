---
type: Best-Practice Rule
title: Pass `context.Context` as the first parameter of blocking/I-O functions; never store it in a struct
description: Pass `context.Context` as the first parameter of blocking/I-O functions; never store it in a struct field; use `context.WithoutCancel` + timeout for detached cleanup.
tags: [cancellation, timeouts]
---

**What.** Any function that blocks, hits the network, or touches the filesystem
takes `ctx context.Context` as its *first* parameter. Context is a flow value
passed down the call graph; it must never be stored in a struct field, global,
or one-off created per object and reused. When post-request work (such as
asynchronous audit logging) must outlive the request's cancellation while
keeping its trace/request values, derive `context.WithoutCancel(ctx)` and
immediately pair it with a bounded `context.WithTimeout`.

**Why.** Storing ctx on a struct decouples cancellation from the flow that owns
it. Two concurrent callers sharing one struct share one context — the faster or
the goroutine that exits cancels the other's work mid-flight, and the struct
outliving the request pins a stale deadline into every later call. The failure
is silent: calls appear to work until concurrent paths start hitting
`ctx.Err()`. `go vet` won't catch it — its `lostcancel` analyzer only flags a
`cancel` func that is never called — which is why the third-party `containedctx`
linter exists.

**How.**

```go
func (s *Server) Run(ctx context.Context) error { ... } // good: flow value

// Detached bounded cleanup that keeps trace/log values from ctx:
flushCtx, cancel := context.WithTimeout(context.WithoutCancel(ctx), 2*time.Second)
defer cancel()
_ = audit.Flush(flushCtx)

// WRONG — context stored, cancellation decoupled from the flow
type Worker struct {
	ctx context.Context
}
```

Context is a value type — copying and passing it down as a parameter is *how*
propagation works; the prohibition is on long-term storage in state.

**When NOT to apply.** A background worker that owns its lifecycle may create
one `context.WithCancel` in its `Start`/`Run` method — but it still passes that
ctx down as a parameter rather than reading it from a field. Use `t.Context()`
in tests (GO-024); reserve `context.Background()` / `context.TODO()` for
`main`, top-level wiring, and post-cancellation cleanup.
