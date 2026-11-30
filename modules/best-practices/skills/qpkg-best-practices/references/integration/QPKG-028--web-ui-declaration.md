---
type: Best-Practice Rule
title: Declare the web UI with the `QPKG_WEB*` and proxy fields
description: Declare the web UI with `QPKG_WEBUI`, `QPKG_WEB_PORT` and the proxy fields; keep `QPKG_DESKTOP_APP="0"` unless the UI tolerates an iframe.
tags: [network, configuration]
x-bp-when: web-ui
---

**What.** A package with a web UI sets `QPKG_WEBUI` (a path starting with
`/`), `QPKG_WEB_PORT`, and `QPKG_WEB_SSL_PORT` when the app serves HTTPS. To
reach it through the NAS's own port and myQNAPcloud, add
`QPKG_USE_PROXY="1"` with `QPKG_PROXY_PATH`. Keep `QPKG_DESKTOP_APP="0"`
unless the UI works inside an iframe.

**Why.** App Center builds its "Open" link from these fields; without them
the link is wrong or missing, and it shows only while the package is
enabled. `QPKG_DESKTOP_APP="1"` opens the UI in an iframe on the QTS desktop,
capped at 1178×600, which breaks apps that set `X-Frame-Options` or need
more room (QDK guide §5). Special port values: `-1` means the system web
server's port, `-2` means the protocol is not supported.

**How.**

```sh
QPKG_WEBUI="/web/"
QPKG_WEB_PORT="9101"
QPKG_WEB_SSL_PORT="-2"
QPKG_DESKTOP_APP="0"
```

**When NOT to apply.** A headless service (an S3 or API endpoint with no
UI) sets none of these.
