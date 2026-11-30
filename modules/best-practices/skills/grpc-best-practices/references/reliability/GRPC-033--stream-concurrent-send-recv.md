---
type: Best-Practice Rule
title: Never call `Send` or `Recv` concurrently on the same stream, and always drain or cancel client streams
description: Never call `Send` concurrently or `Recv` concurrently on the same stream, and always drain or cancel client streams to avoid leaking HTTP/2 slots.
tags: [concurrency, resource-limits]
x-bp-when: streaming
---

**What.** On any gRPC stream (`ClientStream` or `ServerStream`), serialize all
`Send`/`SendMsg` calls on one goroutine (or mutex) and all `Recv`/`RecvMsg`
calls on one goroutine (or mutex). One goroutine calling `Send` while another
calls `Recv` on the same bidirectional stream is safe; two goroutines calling
`Send` (or two calling `Recv`) is a data race. On the client side, always read
until `io.EOF` / error, call `CloseAndRecv`, or cancel the stream's `ctx` with
`defer cancel()` so the HTTP/2 stream and its resources are released.

**Why.** `grpc-go` explicitly documents that `SendMsg` and `RecvMsg` are **not**
safe for concurrent invocation on the same stream — concurrent `Send` calls
corrupt framing state and trigger `-race` failures or panics under load.
Equally common is a client opening a server-streaming RPC, reading the first
item it cares about, and returning without cancelling `ctx` or draining the
stream: the server keeps the stream open and the client leaks the HTTP/2 stream
slot (eventually hitting `MaxConcurrentStreams`, see
[GRPC-032](../performance/GRPC-032--max-connection-age.md)) and its goroutines until the channel
closes.

**How.**

```go
// Client-side server stream: defer cancel() guarantees cleanup on early return.
ctx, cancel := context.WithTimeout(parentCtx, 30*time.Second)
defer cancel()

stream, err := client.Watch(ctx, req)
if err != nil {
    return err
}
for {
    ev, err := stream.Recv()
    if errors.Is(err, io.EOF) {
        return nil
    }
    if err != nil {
        return err
    }
    if stopEarly(ev) {
        return nil // defer cancel() cancels the stream and releases the HTTP/2 slot
    }
}
```

For bidirectional streams with multiple producers, fan producers into a bounded
channel owned by a single writer goroutine that is the sole caller of
`stream.Send`, while a separate reader goroutine owns `stream.Recv`.

**When NOT to apply.** Never — concurrent `Send`/`Send` or `Recv`/`Recv` on a
single stream is always undefined behavior in `grpc-go`, and abandoning a client
stream without draining or cancelling its context always leaks stream slots.
