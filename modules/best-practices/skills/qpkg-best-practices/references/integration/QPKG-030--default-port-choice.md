---
type: Best-Practice Rule
title: Choose default ports outside QNAP's published port list
description: Choose default ports outside QNAP's published port list and make them configurable.
tags: [network, configuration]
---

**What.** Pick default ports that are not in
[QNAP's list of ports used by QTS, QuTS hero and QuTScloud](https://www.qnap.com/en/how-to/faq/article/what-network-ports-are-used-by-qts-quts-hero-and-qutscloud-systems),
check at `start` that the port is free, and make it configurable.

**Why.** Many upstream defaults collide on a NAS: 8080 is the NAS web UI,
8081 the Web Server, 9000 is Twonkymedia, and 8010 is QuObjects. A collision
fails at `start` with an address-in-use error, or the package answers on
the wrong service, and the user sees only a failed start (QPKG-016). Note
also that `grep -q ":$PORT "` can miss tab-separated output or match
unexpectedly; use `[[:space:]]` and `return 1` inside helpers
([QPKG-017](../service/QPKG-017--partial-start-components.md)).

**How.**

```sh
check_port() {
    PORT=$(/sbin/getcfg "$QPKG_NAME" Port -d 9100 -f "$QPKG_ROOT/etc/myapp.conf")
    if netstat -ltn 2>/dev/null | grep -qE ":${PORT}[[:space:]]"; then
        /sbin/log_tool -t2 -uSystem -p127.0.0.1 -mlocalhost -a "[$QPKG_NAME] port $PORT is in use"
        return 1
    fi
}
```

**When NOT to apply.** A package that replaces a QTS service on purpose and
documents that the service must be off.
