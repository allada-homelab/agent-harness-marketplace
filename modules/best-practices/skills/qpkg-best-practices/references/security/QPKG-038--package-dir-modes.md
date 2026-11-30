---
type: Best-Practice Rule
title: Give package dirs least-privilege modes
description: Give package dirs least-privilege modes; never `chmod 777`.
tags: [least-privilege, permissions]
---

**What.** Files and directories the package installs are owned by root (or
the service user) with modes no wider than they need: `0755` for
directories and binaries, `0644` for config, `0600` for secrets. Never
`chmod 777` a package directory to let another process write to it.

**Why.** The package runs as root (QPKG-012), and files in its directory are
read or executed by that root service. A world-writable directory lets any
local user or compromised process replace a config or script the root
service then loads. QNAP's own QuObjects runs `chmod 777` on its Swift config
directory so the web-server user can write one file.

**How.** Grant ownership only on the single file the web server must update:

```sh
touch "$SYS_QPKG_DIR/etc/web-editable.json"
chown httpdusr "$SYS_QPKG_DIR/etc/web-editable.json"
chmod 0644 "$SYS_QPKG_DIR/etc/web-editable.json"
```

**When NOT to apply.** Never; world-writable package directories are always
a local privilege-escalation vector because QPKG services run as root.
