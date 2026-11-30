---
type: Best-Practice Rule
title: Minimize root exposure for network daemons
description: "Minimize root exposure for network daemons: bind `127.0.0.1` behind `QPKG_USE_PROXY=\"1\"` and drop privileges where share ACLs allow."
tags: [least-privilege, network]
---

**What.** Do not expose an unauthenticated or root-privileged daemon on
`0.0.0.0` when it can bind `127.0.0.1` behind QTS's reverse proxy
(`QPKG_USE_PROXY="1"`, [QPKG-028](../integration/QPKG-028--web-ui-declaration.md)), and drop
privileges to a non-root user (or dedicated UID) whenever NAS share ACLs
permit it.

**Why.** QTS launches every QPKG service script as `root` (QPKG-012). Any
remote code execution or path-traversal bug in a network daemon listening
directly on the LAN as `root` yields immediate full NAS compromise, including
every encrypted share and QTS credential. Binding `127.0.0.1` behind QTS's
TLS-terminated proxy shrinks the attack surface, and dropping privileges
after privileged setup limits blast radius if the daemon is exploited.

**How.**

```sh
# qpkg.cfg: expose web UI through QTS reverse proxy instead of raw LAN port
QPKG_USE_PROXY="1"
QPKG_PROXY_PATH="/myapp"
QPKG_WEB_PORT="9101"
```

```sh
# service script: bind loopback and drop privileges when share ACLs allow
# (use su/chroot/setpriv if available, or your daemon's own --user flag)
"$QPKG_ROOT/bin/myapp" \
    --listen 127.0.0.1:9101 \
    --config "$QPKG_ROOT/etc/myapp.conf" >>"$LOG" 2>&1 &
```

If the daemon needs direct LAN access (e.g., an S3 or media server), require
generated credentials ([QPKG-037](QPKG-037--default-credentials.md)), enable TLS where supported,
and drop root privileges after binding or reading `0600` secrets.

**When NOT to apply.** Services that must bind privileged ports (<1024)
without reverse-proxy support or must read arbitrary user-owned shares across
QTS ACLs may need root (or `CAP_NET_BIND_SERVICE`); still bind the narrowest
interface possible and enforce strong authentication.
