---
type: Best-Practice Rule
title: List every shipped config file in `QPKG_CONFIG`
description: List every shipped config file in `QPKG_CONFIG` so upgrades keep user edits (`.qdksave` / `.qdkorig`).
tags: [configuration, compatibility]
x-bp-when: config-files
---

**What.** Each config file the package ships and the user may edit is listed
in `qpkg.cfg` as `QPKG_CONFIG` (repeatable, one entry per line). A config
generated at install time is listed too, and the package is built with
`--force-config`. When you add `QPKG_CONFIG` to a package that already has
users, adopt their existing file in `pkg_init` with
`add_qpkg_config FILE <original-md5>`. When upgrading a config format whose
shipped default changed, migrate it in `pkg_init` per [QPKG-047](QPKG-047--config-migration-pkg-init.md).

**Why.** Without it, an upgrade overwrites the user's edits with the
shipped default. With it, QDK keeps an edited file and saves the new default
beside it as `.qdksave`; a file that was untracked before becomes `.qdkorig`
(QDK guide §7). QuObjects works around the missing lifecycle by hand: its
`pkg_post_install` renames a default only when the real file is absent, and
a comment admits that an upgrade still overwrites its `proxy-server.conf`.

**How.**

```sh
# qpkg.cfg — repeat QPKG_CONFIG for each editable config file
QPKG_CONFIG="etc/myapp.conf"
QPKG_CONFIG="etc/logging.ini"
```

```sh
qbuild --strict --force-config   # when a listed config is created at install time
```

**When NOT to apply.** Files the user never edits (shipped defaults the app
reads only as a fallback) need no tracking.
