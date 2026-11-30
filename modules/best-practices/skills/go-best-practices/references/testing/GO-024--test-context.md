---
type: Best-Practice Rule
title: Pass `t.Context()` to whatever a test starts that takes a context
description: Pass `t.Context()` to whatever a test starts that takes a context; it is canceled just before `t.Cleanup` runs.
tags: [testing, cancellation]
x-bp-requires: go>=1.24
---

**What.** In tests, pass `t.Context()` instead of `context.Background()`
or a hand-written `context.WithCancel` plus `defer cancel()`. In a
`t.Cleanup` function, wait for the goroutines that use it to exit.

**Why.** A goroutine that a test starts with `context.Background()` gets no
stop signal, so it keeps running after the test returns and can interfere
with later tests. `t.Context()` returns a context that is canceled just
before `t.Cleanup`-registered functions are called. A cleanup can therefore
wait on a worker that has already been told to stop (`ctx.Err()` is already
`context.Canceled` inside the cleanup). This also removes cancel boilerplate
from every test.

**How.**

```go
func TestWorker(t *testing.T) {
	ctx := t.Context()
	var wg sync.WaitGroup
	wg.Go(func() { // Go 1.25+ (GO-031); use wg.Add(1)/defer wg.Done() on Go 1.24
		worker(ctx) // returns when ctx is done
	})
	t.Cleanup(wg.Wait) // ctx is already canceled here
	// ... exercise the worker ...
}
```

**When NOT to apply.** Work that runs *inside* a cleanup function must not
use `t.Context()`, because it is already canceled there — use
`context.Background()` with a short timeout. For a shorter deadline inside the
test body, derive one from `t.Context()`
(`context.WithTimeout(t.Context(), time.Second)`). Benchmarks and fuzz tests
have the same methods: `b.Context()`, `f.Context()`.
