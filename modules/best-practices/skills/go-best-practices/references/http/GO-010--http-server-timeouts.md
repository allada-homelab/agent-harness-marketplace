---
type: Best-Practice Rule
title: Set timeouts on `http.Server`; wrap slow handlers in `http.TimeoutHandler`
description: Set `ReadHeaderTimeout`/`ReadTimeout`/`WriteTimeout`/`IdleTimeout` on `http.Server`; use `http.TimeoutHandler` for bounded non-streaming handlers and `http.ResponseController` for per-route overrides.
tags: [timeouts, network]
x-bp-when: http-server
---

**What.** An `http.Server{Addr: "..."}` with no timeouts accepts slowloris and
lets one slow client hold a connection forever. Set at least
`ReadHeaderTimeout`, and also `ReadTimeout`, `WriteTimeout`, `IdleTimeout`. For
bounded unary handlers whose latency you don't control, wrap them in
`http.TimeoutHandler`; for individual streaming/upload routes that need a
different deadline than the server default, override per-request deadlines with
`http.NewResponseController(w)`.

**Why.** Go's `http.Server` defaults almost every timeout field to *zero*,
meaning "no timeout". A client that trickles bytes (slowloris, a stalled
mobile network) holds a goroutine + file descriptor indefinitely — a trivial
resource-exhaustion DoS on an internet-facing service, and a silent stranded
response on write for production traffic. Setting them is cheap; the default is
a footgun.

**How.**

```go
srv := &http.Server{
	Addr:              ":8080",
	ReadHeaderTimeout: 5 * time.Second, // minimum you should always set
	ReadTimeout:       10 * time.Second,
	WriteTimeout:      30 * time.Second,
	IdleTimeout:       60 * time.Second,
	Handler:           mux,
}
```

Slow upstream behind a non-streaming handler (server-side timeout, returns 503
on expiry):

```go
slow := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
	// calls an external API; respects r.Context()
})
mux.Handle("GET /expensive", http.TimeoutHandler(slow, 30*time.Second, "upstream timeout"))
```

Per-route deadline extension for a single streaming/upload handler without
disabling the server's `WriteTimeout` globally:

```go
rc := http.NewResponseController(w)
_ = rc.SetWriteDeadline(time.Now().Add(5 * time.Minute))
```

**When NOT to apply.** `http.TimeoutHandler` buffers the entire response body
in memory and does not implement `http.Flusher` or `http.Hijacker` — never wrap
SSE, chunked streaming, large downloads, or WebSocket upgrade handlers in it.
For servers that mostly stream, set `WriteTimeout: 0` (or override per route
via `http.ResponseController`) and lean on `ReadHeaderTimeout`, `IdleTimeout`,
and per-handler contexts.
