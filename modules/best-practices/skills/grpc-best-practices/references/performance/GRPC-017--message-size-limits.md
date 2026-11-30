---
type: Best-Practice Rule
title: Set `MaxRecvMsgSize`/`MaxSendMsgSize` deliberately; the 4 MiB default fails loudly
description: Set `MaxRecvMsgSize`/`MaxSendMsgSize` deliberately; the 4 MiB default fails loudly — stream or batch instead of unbounded limits.
tags: [resource-limits, performance]
---

**What.** The `grpc-go` default *receive* limit is 4 MiB per message on both
client and server (the default *send* limit is `math.MaxInt32` — effectively
uncapped on both sides), so an oversized message is normally rejected by the
receiver at runtime with `codes.ResourceExhausted`. Set
`grpc.MaxRecvMsgSize`/`grpc.MaxSendMsgSize` (server) and
`grpc.MaxCallRecvMsgSize`/`grpc.MaxCallSendMsgSize` (client) deliberately when
your payloads legitimately exceed it — and prefer streaming or batching
([GRPC-009](../reliability/GRPC-009--unary-vs-streaming.md)) over raising the cap to hide an
oversized-payload design.

**Why.** A message over the receiver's 4 MiB cap fails only at runtime — and
because the sender is uncapped by default, the failure lands on the *other*
side: "worked in tests, fails in prod" the moment a row embeds a big blob. That
loud failure is a feature: it surfaces accidental oversized payloads instead of
silently degrading. Raising the limit to a huge value hides the real problem
and invites memory spikes — one 2 GiB message means ~2 GiB of RAM on both sides
plus copies during deserialization.

**How.**

```go
s := grpc.NewServer(
    grpc.Creds(serverCreds),
    grpc.MaxRecvMsgSize(16 << 20), // 16 MiB — deliberate, documented ceiling
)

conn, err := grpc.NewClient(addr,
    grpc.WithTransportCredentials(clientCreds), // GRPC-018
    grpc.WithDefaultCallOptions(
        grpc.MaxCallRecvMsgSize(16 << 20),
        grpc.MaxCallSendMsgSize(16 << 20),
    ),
)
if err != nil {
    return err
}
```

If you repeatedly approach the cap, stream the data
([GRPC-009](../reliability/GRPC-009--unary-vs-streaming.md), [GRPC-010](../reliability/GRPC-010--server-stream-cancellation.md))
instead of ratcheting the limit upward.

**When NOT to apply.** Unary download/upload RPCs that legitimately need tens
of megabytes (bounded, fits memory) can raise the cap — pair it with a
documented ceiling agreed on both sides. Server streaming is the right answer
for multi-hundred-MB payloads; don't size individual messages for that.
