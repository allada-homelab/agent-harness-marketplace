---
type: Best-Practice Rule
title: Use `sync.WaitGroup.Go` instead of manual `Add(1)` / `defer Done()`
description: Use `sync.WaitGroup.Go` instead of manual `wg.Add(1)` / `defer wg.Done()`.
tags: [concurrency]
x-bp-requires: go>=1.25
---

**What.** Spawn WaitGroup-tracked goroutines with `wg.Go(func() { ... })`
instead of writing `wg.Add(1)` before `go func()` and `defer wg.Done()` inside
it.

**Why.** Manual `wg.Add(1)` / `defer wg.Done()` causes three classic bugs:
calling `wg.Add(1)` *inside* the goroutine races with `wg.Wait()`, forgetting
`defer wg.Done()` on an early return or panic deadlocks `wg.Wait()` forever,
and mismatched counts panic with `negative WaitGroup counter`. `wg.Go`
increments the counter synchronously before starting the goroutine and
guarantees `Done()` runs when the closure returns — eliminating all three
failure modes in less code.

**How.**

```go
var wg sync.WaitGroup
for _, task := range tasks {
	wg.Go(func() {
		process(ctx, task)
	})
}
wg.Wait()
```

Note that Go 1.22+ gives each loop iteration its own `task` variable, so
capturing `task` inside `wg.Go` is safe without `task := task`.

**When NOT to apply.** When goroutines return errors that should cancel
siblings, use `errgroup.WithContext` (GO-009) instead of a raw `WaitGroup`.
When a goroutine panics inside `wg.Go`, the panic still crashes the process
unless recovered inside the closure (GO-006). On Go < 1.25, keep `wg.Add(1)`
immediately before `go func() { defer wg.Done(); ... }()`.
