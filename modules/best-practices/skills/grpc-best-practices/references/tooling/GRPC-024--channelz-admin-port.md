---
type: Best-Practice Rule
title: Serve channelz on an internal admin port to debug connection state
description: Serve `channelz` on an internal admin port and inspect it with `grpcdebug`; never on the public port.
tags: [observability, network]
x-bp-when: grpc-go
x-bp-requires: "grpc-go>=1.12 (preview: channelz)"
---

**What.** Register the channelz service (gRFC A14) on a separate gRPC server
bound to an internal-only address (`127.0.0.1:50052`):
`channelzsvc.RegisterChannelzServiceToServer(admin)`, or `admin.Register`,
which adds CSDS too. When a client or server misbehaves, inspect it with
`grpcdebug`.

**Why.** Logs and metrics rarely answer "why is this channel in
`TRANSIENT_FAILURE`?", "which subchannel gets the calls?" or "how many calls
failed on this socket?" after the fact. `channelz` reports live channel,
subchannel, server, and socket state with call counters from inside the gRPC
library. In a run, `GetServers` on the admin port returned the server with
`calls_started=1` and its listen socket.

**How.**

```go
import channelzsvc "google.golang.org/grpc/channelz/service"

admin := grpc.NewServer()
channelzsvc.RegisterChannelzServiceToServer(admin)
lis, err := net.Listen("tcp", "127.0.0.1:50052") // internal-only
if err != nil {
    return err
}
go func() {
    if err := admin.Serve(lis); err != nil {
        slog.Error("channelz admin server stopped", "err", err)
    }
}()
```

```bash
go install github.com/grpc-ecosystem/grpcdebug@latest
grpcdebug localhost:50052 channelz servers
grpcdebug localhost:50052 channelz channels
```

**When NOT to apply.** Every `grpc-go` channelz and admin API is marked
experimental ("All APIs in this package are experimental and may be removed in
a later release"), so keep registration isolated in one place. Never serve it
on the public port, because it exposes peer addresses and internal topology.
Short-lived CLIs and batch jobs don't need it.
