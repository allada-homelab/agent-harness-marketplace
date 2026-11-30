---
type: Best-Practice Rule
title: Shut down `http.Server` gracefully on SIGINT/SIGTERM
description: Shut down `http.Server` gracefully on SIGINT/SIGTERM via `signal.NotifyContext` + `srv.Shutdown`; treat `http.ErrServerClosed` as the clean sentinel.
tags: [graceful-shutdown, signals]
x-bp-when: http-server
---

**What.** Don't let `srv.ListenAndServe()` be the last statement of your
program. Start the server in a goroutine, wait on a context from
`signal.NotifyContext(ctx, os.Interrupt, syscall.SIGTERM)`, then call
`srv.Shutdown` with a *fresh*, bounded context so in-flight requests drain
before the process exits. Treat `http.ErrServerClosed` from `ListenAndServe` as
the clean-shutdown sentinel, not a failure.

**Why.** Kubernetes rollouts, `docker stop`, and systemd restarts all deliver
SIGTERM, whose default disposition kills a Go process immediately. A server
with no shutdown path therefore hard-drops every request in flight the moment a
deploy starts: clients see connection resets and 502s, non-idempotent POSTs
land half-applied, and the error budget burns on every routine rollout rather
than on any actual bug. `Shutdown` instead closes the listeners, then idle
connections, then waits for active handlers to return. The paired footgun is
the sentinel: after `Shutdown`, `Serve`/`ListenAndServe` return
`http.ErrServerClosed` *immediately*, so exiting on that error kills the
process mid-drain and reintroduces the hard drop you added shutdown to prevent.

**How.** Extends GO-001's `run(ctx) error` shape; the server goroutine has an
explicit stop path per GO-008. For containerized deployments, pair this with
proper PID 1 signal forwarding
([DOCKER-006](../../../containers-best-practices/references/dockerfile/DOCKER-006--pid1-init.md)),
distroless/static packaging
([GOC-004](../../../containers-best-practices/references/go/GOC-004--distroless-static-base.md)), and a
matching `stop_grace_period`
([COMPOSE-042](../../../containers-best-practices/references/compose/COMPOSE-042--stop-grace-period.md)).
For gRPC servers, see
[GRPC-025](../../../grpc-best-practices/references/tooling/GRPC-025--drain-on-shutdown.md).

```go
func run(ctx context.Context) error {
	ctx, stop := signal.NotifyContext(ctx, os.Interrupt, syscall.SIGTERM)
	defer stop()

	// Derive a base context that stays live while unary requests drain,
	// and is canceled only if shutdown budget expires.
	baseCtx, cancelBase := context.WithCancel(context.Background())
	defer cancelBase()

	srv := &http.Server{
		Addr:              ":8080",
		Handler:           mux,
		ReadHeaderTimeout: 5 * time.Second,
		BaseContext:       func(net.Listener) context.Context { return baseCtx },
	}

	srvErr := make(chan error, 1) // buffered: goroutine never blocks on exit
	go func() { srvErr <- srv.ListenAndServe() }()

	select {
	case err := <-srvErr: // failed to bind, or died on its own
		return err
	case <-ctx.Done(): // signal arrived
	}

	// Fresh context — ctx is already canceled by the signal.
	shutdownCtx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
	defer cancel()
	if err := srv.Shutdown(shutdownCtx); err != nil {
		cancelBase() // abort handlers that outlived the drain budget
		return err
	}
	if err := <-srvErr; !errors.Is(err, http.ErrServerClosed) {
		return err
	}
	return nil
}
```

Keep the drain budget under the platform's kill grace period (Kubernetes
defaults `terminationGracePeriodSeconds` to 30, Docker Compose `stop_grace_period`
to 10) so *you* decide what gets dropped, not SIGKILL. Avoid passing the
signal-canceled `ctx` directly into `BaseContext` unless you *want* every
in-flight handler's `r.Context()` canceled the instant SIGTERM arrives.

**When NOT to apply.** A short-lived CLI or one-shot job that holds no
connections doesn't need any of this. Two documented limits matter when it
does: `Shutdown` does not close or wait for hijacked connections such as
WebSockets, so a WebSocket/SSE service must notify those connections itself
from a `srv.RegisterOnShutdown` hook (which should start protocol-specific
teardown without blocking) plus its own connection registry. If the shutdown
context expires, `Shutdown` returns the context's error with handlers still
running; call `cancelBase()` / `srv.Close()` when you genuinely want an abrupt
stop.
