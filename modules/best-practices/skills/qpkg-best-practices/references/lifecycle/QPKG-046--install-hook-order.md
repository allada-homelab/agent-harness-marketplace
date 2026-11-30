---
type: Best-Practice Rule
title: Put each install step in the hook that runs at the right moment
description: "Put each step in the hook that runs at the right moment: `pkg_init` → `pkg_check_requirement` → `pkg_pre_install` → `pkg_install` → `pkg_post_install`."
tags: [packaging]
---

**What.** Each `package_routines` hook does only the work that belongs at
its point in the installer's fixed order:

1. `pkg_init` — adopt or migrate config files (`add_qpkg_config`,
   `set_qpkg_config`; QPKG-022, QPKG-047). Nothing is stopped yet.
2. `pkg_check_requirement` — checks `QPKG_REQUIRE` cannot express
   (QPKG-040); abort with `err_log` (QPKG-024).
3. `pkg_pre_install` — the old service is stopped and `$SYS_QPKG_DIR`
   exists; back up or migrate data (QPKG-023).
4. `pkg_install` — new files and restored configs are in place; create
   runtime directories (QPKG-021).
5. `pkg_post_install` — the package is registered in `qpkg.conf`; set
   extra `qpkg.conf` fields such as `Dependency` (QPKG-018).

The service starts after all of them, only if the package ends up enabled
(QPKG-027).

**Why.** `main` in `qinstall.sh` (QDK 2.5.3) runs `init` → `check_requirements`
→ `pre_install` → `install` → `post_install` → `set_qpkg_status`, the same
order as the QDK 2.0 manual's "Order of Execution". A check placed in
`pkg_pre_install` runs after the old version was stopped, so a failed check
leaves the user's running service down. `register_qpkg` runs between
`pkg_install` and `pkg_post_install` and rewrites every `qpkg.conf` field that
`qpkg.cfg` declares (`Version`, `Web_Port`, `Install_Path` and about forty
more), so a hook that sets one of those earlier is silently overwritten. Config bookkeeping after `pkg_init` is too
late: `store_config` compares checksums at the start of the pre-install phase.

**How.**

```sh
pkg_init()              { add_qpkg_config etc/myapp.conf 0; }
pkg_check_requirement() { [ -d "$SYS_PUBLIC_PATH" ] || err_log "Public share not found"; }
pkg_pre_install()       { :; }   # see QPKG-023 for an upgrade backup
pkg_install()           { $CMD_MKDIR -p "$SYS_QPKG_DIR/data"; }
pkg_post_install()      { $CMD_SETCFG "$QPKG_NAME" Dependency "Entware" -f "$SYS_QPKG_CONFIG_FILE"; }
```

**When NOT to apply.** Never. A hook the package does not need is simply
left undefined.
