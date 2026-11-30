---
type: Best-Practice Rule
title: Never ship default credentials
description: Never ship default credentials; generate them at install time into a `0600` file.
tags: [secrets, auth]
x-bp-when: credentials
---

**What.** A package that needs credentials (an admin password, S3 access and
secret keys) generates them at install time, stores them in a file with mode
`0600` inside the package or data dir, and passes them to the service by file
rather than on the command line.

**Why.** Many upstreams ship well-known defaults (RustFS:
`rustfsadmin`/`rustfsadmin`). A NAS is often reachable from the LAN or
through myQNAPcloud, so default credentials are an open door. Credentials on
the command line are visible to every user in `ps`.

**How.**

```sh
pkg_install() {
    mkdir -p "$SYS_QPKG_DIR/etc"
    umask 077
    [ -f "$SYS_QPKG_DIR/etc/secret_key" ] ||
        head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n' > "$SYS_QPKG_DIR/etc/secret_key"
}
# service script
export APP_SECRET_KEY_FILE="$QPKG_ROOT/etc/secret_key"
```

**When NOT to apply.** Never for a network service; even LAN-only daemons
are frequently exposed via port forwarding or myQNAPcloud.
