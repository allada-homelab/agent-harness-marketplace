---
type: Best-Practice Rule
title: "Outbound HTTP: reuse `*http.Client`, carry context, set timeouts, and drain `resp.Body`"
description: "Outbound HTTP: reuse `*http.Client`, carry context, set timeouts, tune `MaxIdleConnsPerHost`, and drain/close `resp.Body`."
tags: [timeouts, network, performance]
x-bp-when: http-client
---

**What.** Construct one `*http.Client` (or one per upstream policy) at startup
and reuse it across requests; never allocate a new `http.Client{Transport: ...}`
per request, and never rely on `http.DefaultClient`'s zero `Timeout`. Pass a
deadline-bearing `ctx` via `http.NewRequestWithContext`, raise
`Transport.MaxIdleConnsPerHost` when talking heavily to one host, and always
drain and close `resp.Body`.

**Why.** `http.DefaultClient` has no timeout, so an unresponsive peer blocks
the calling goroutine indefinitely — the client-side analog of GO-010. Creating
a fresh `http.Transport` per call leaks idle connection goroutines and disables
TCP/TLS connection reuse. Even with a reused client, Go's `http.DefaultTransport`
defaults `MaxIdleConnsPerHost` to `2` (far too low for service-to-service
traffic, causing constant TCP/TLS churn), and closing an unread `resp.Body`
discards the underlying HTTP/1.1 connection instead of returning it to the pool.

**How.**

```go
tr := http.DefaultTransport.(*http.Transport).Clone()
tr.MaxIdleConns = 100
tr.MaxIdleConnsPerHost = 32

client := &http.Client{
	Transport: tr,
	Timeout:   10 * time.Second,
}

req, err := http.NewRequestWithContext(ctx, http.MethodGet, url, nil)
if err != nil {
	return err
}
resp, err := client.Do(req)
if err != nil {
	return err
}
defer func() {
	_, _ = io.Copy(io.Discard, io.LimitReader(resp.Body, 64<<10))
	_ = resp.Body.Close()
}()
```

`http.NewRequestWithContext` and `client.Timeout` compose: the shorter deadline
wins. Capping the drain with `io.LimitReader` lets small unread error bodies
reuse the connection without letting a malicious multi-GB response stall cleanup.

**When NOT to apply.** Long-lived streams (SSE, long-poll, streaming downloads)
must *not* set an overall `client.Timeout` (which includes reading the response
body) — set `ResponseHeaderTimeout` on the `Transport` and bound the stream
with `ctx` cancellation instead. One-shot CLIs making a single call can skip
tuning `MaxIdleConnsPerHost`, but should still set a `Timeout` and close
`resp.Body`.
