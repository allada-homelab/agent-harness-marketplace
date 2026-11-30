---
type: Best-Practice Rule
title: Return errors; don't `panic` or `os.Exit` in reusable code
description: Return errors, don't `panic`/`os.Exit` in reusable code; recover only at a process boundary.
tags: [error-handling]
---

**What.** Packages signal failure by returning an error. Reserve `panic` for
programmer errors (broken invariants, impossible states) and recover it only at
the outermost process boundary. `os.Exit` runs no deferred cleanup and should
never appear inside a library.

**Why.** A panicking library takes down the whole process with a stack trace a
caller can't intercept — the gRPC analog is a service that dies on one bad
request instead of returning `INTERNAL`. `os.Exit` is worse: it skips deferred
functions, so connection pools, flush buffers, and held locks leak or truncate
on the way out. Long-lived servers want a per-request error, not a crash.
`net/http` recovers handler panics in the serving goroutine, but `grpc-go` does
*not* — an uncaught handler panic takes the whole server process down unless you
install a recovery interceptor (see
[GRPC-012](../../../grpc-best-practices/references/interceptors/GRPC-012--panic-recovery-interceptor.md)).
Either way, a panic in any *other* goroutine still kills the process.

**How.**

```go
func Save(ctx context.Context, u *User) error {
	if err := validate(u); err != nil {
		return err // signal the caller; never crash
	}
	// ... persist
	return nil
}
```

**When NOT to apply.** `panic` is acceptable for a narrow set: package-level
`init` invariants on statically-known constants you own (e.g.
`var slugRe = regexp.MustCompile("^[a-z0-9-]+$")` or `template.Must`), and as
an internal control-flow mechanism inside a package whose public API always
recovers and returns errors (such as an internal parser). At an *exported*
boundary, bad caller input is a data-validation error, not a programming
error — return an error. `os.Exit` belongs only in `main` of a binary, after
cleanup and logging.
