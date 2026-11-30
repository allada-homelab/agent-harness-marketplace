---
type: Best-Practice Rule
title: Server streams stop on client cancel; bound work by the stream context
description: "Server streams must stop on client cancel: bound work by `stream.Context()`, handle send errors, and return on `Done`."
tags: [cancellation, concurrency]
x-bp-when: streaming
---

**What.** A streaming handler must stop producing the instant the client
disconnects or cancels: derive all downstream work from `stream.Context()`,
check it in the loop, and return on `Done`. Handle send errors — pushing to a
closed stream returns an error you must unwind from.

**Why.** A vanished client (timeout, navigation, closed laptop) leaves the
server's send blocked or looping. Without context checks the server keeps doing
the work behind a half-dead client — a leaked goroutine plus wasted upstream
I/O per abandoned stream. The send error is the observable symptom; bounding
the work by the stream context is the fix.

**How.**

Modern `protoc-gen-go-grpc` generates generic stream interfaces
(`grpc.ServerStreamingServer[pb.UserEvent]`, with `pb.UserService_WatchServer`
as a type alias):

```go
func (s *svc) Watch(req *pb.WatchRequest, stream grpc.ServerStreamingServer[pb.UserEvent]) error {
    ctx := stream.Context()
    for {
        select {
        case <-ctx.Done():
            return status.FromContextError(ctx.Err()).Err() // unwind the goroutine
        case ev, ok := <-s.events:
            if !ok {
                return nil
            }
            if err := stream.Send(ev); err != nil {
                return err // client gone; stop producing
            }
        }
    }
}
```

Pass `stream.Context()` into every downstream query or RPC inside the handler
so one client cancellation propagates through the whole fan-out
([GRPC-008](GRPC-008--handler-context-honoring.md) applies to streams too).

**When NOT to apply.** Buffering a small, *bounded* backlog to absorb short
client gaps is fine (an in-memory ring or capped channel). Never block
indefinitely on a slow consumer while ignoring `stream.Context()` — for
high-throughput fan-out to slow consumers, drop/disconnect or use a broker.
