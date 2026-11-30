---
type: Best-Practice Rule
title: Use `testing/synctest` for deterministic concurrent and time-based tests
description: Use `testing/synctest` (`synctest.Test` + `synctest.Wait`) for deterministic time and concurrency tests.
tags: [testing, concurrency]
x-bp-requires: go>=1.25
---

**What.** Test timeouts, retries, TTL caches, debouncers, and goroutine
coordination inside `synctest.Test(t, func(t *testing.T) { ... })`, using
`synctest.Wait()` to synchronize until every goroutine in the bubble is
durably blocked. Never write `time.Sleep` polling loops or flaky wall-clock
timeouts in unit tests.

**Why.** Wall-clock tests face a lose-lose trade-off: short sleeps flake on
loaded CI runners (especially under `-race`, GO-018), while generous sleeps
turn a unit test suite into a multi-minute wait. `testing/synctest` runs the
test function in an isolated "bubble" with a fake clock: whenever all
goroutines in the bubble are durably blocked (sleeping, waiting on bubble
channels, timers, or contexts), the fake clock jumps immediately to the next
scheduled event. A 30-second retry/expiry test finishes in microseconds with
zero flakes and also fails automatically if the test leaks a goroutine inside
the bubble.

**How.**

```go
import (
	"context"
	"testing"
	"testing/synctest"
	"time"
)

func TestCacheExpiry(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		ctx, cancel := context.WithTimeout(t.Context(), 5*time.Second)
		defer cancel()

		cache := NewCache(ctx, 2*time.Second)
		cache.Set("k", "v")

		time.Sleep(2*time.Second - time.Nanosecond)
		synctest.Wait()
		if _, ok := cache.Get("k"); !ok {
			t.Fatal("entry expired early")
		}

		time.Sleep(time.Nanosecond)
		synctest.Wait()
		if _, ok := cache.Get("k"); ok {
			t.Fatal("entry did not expire on deadline")
		}
	})
}
```

**When NOT to apply.** Real network I/O, external databases, or OS subprocesses
are *not* durably blocked from the bubble's perspective — keep those in
integration tests (or pair `synctest.Test` with in-memory `net.Pipe`
connections, which are bubble-aware). Every goroutine started inside a
`synctest.Test` bubble must exit before the test function returns, or the
test panics.
