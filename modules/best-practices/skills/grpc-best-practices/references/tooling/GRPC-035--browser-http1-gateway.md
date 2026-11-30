---
type: Best-Practice Rule
title: Expose browser and HTTP/1.1 APIs via Connect, gRPC-Web, or Envoy/gRPC-Gateway
description: Expose browser and HTTP/1.1 APIs via Connect (`connectrpc.com`), gRPC-Web, or Envoy/gRPC-Gateway — never raw HTTP/2 gRPC to browsers.
tags: [network, compatibility]
---

**What.** When browsers, HTTP/1.1 proxies, or REST/JSON consumers must call a
protobuf service, expose it through Connect (`connectrpc.com`), a gRPC-Web
proxy (Envoy), or HTTP/JSON transcoding (Envoy gRPC-JSON transcoder /
gRPC-Gateway) — never expect browser `fetch`/XHR clients to speak raw HTTP/2
gRPC directly.

**Why.** Standard gRPC relies on HTTP/2 framing and HTTP/2 **trailers**
(`grpc-status`, `grpc-message`) to carry status codes and rich error details.
Browser Fetch/XHR APIs do not expose HTTP/2 trailers or allow forcing raw
HTTP/2 framing, and many corporate HTTP/1.1 proxies and CDNs strip trailers
silently. Shipping a gRPC-only backend to a web frontend forces an unplanned
proxy rewrite late in the project. Connect speaks gRPC, gRPC-Web, and a simple
JSON/protobuf HTTP/1.1+HTTP/2 protocol from the same `net/http` handler with no
sidecar proxy; if you already run a `grpc-go` server, Envoy handles gRPC-Web
and JSON transcoding at the edge.

**How.**

Choose by architecture:

- **Greenfield Go + browser clients:** use `connectrpc.com/connect` handlers on
  `net/http` (serves Connect, gRPC-Web, and standard gRPC simultaneously over
  HTTP/1.1, HTTP/2, and HTTP/3).
- **Existing `grpc-go` backend + browser clients:** put Envoy's
  `envoy.filters.http.grpc_web` filter in front of the gRPC upstream and use
  `@connectrpc/connect-web` or `grpc-web` in the browser.
- **Public REST/JSON + internal gRPC:** annotate RPCs with
  `google.api.http` and transcode via Envoy `grpc_json_transcoder` or
  `grpc-gateway`.

**When NOT to apply.** Pure service-to-service internal RPCs between backend
languages (Go, Python, Rust, Java, C#) speak native HTTP/2 gRPC directly and
need none of these translation layers.
