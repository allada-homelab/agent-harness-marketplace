---
type: Best-Practice Rule
title: Persist cron entries in `/etc/config/crontab` and reload
description: Persist cron entries in the QTS config copy of the crontab (`config/crontab`) and reload; `crontab -e` is lost at reboot.
tags: [filesystem, configuration]
x-bp-when: cron
---

**What.** A package that schedules jobs appends them to
`/etc/config/crontab`, then runs
`crontab /etc/config/crontab && /etc/init.d/crond.sh restart`. It removes its
lines and reloads `crond` on uninstall ([QPKG-026](../lifecycle/QPKG-026--clean-uninstall.md)).

**Why.** Entries added with `crontab -e` are overwritten at the next reboot
([QNAP FAQ, How to add jobs to crontab](https://www.qnap.com/en/how-to/faq/article/how-to-add-jobs-to-crontab-to-schedule-a-job),
2024-06-25), so the job silently stops after the first restart.

**How.**

```sh
grep -q 'myapp-job' /etc/config/crontab ||
    echo "17 3 * * * $QPKG_ROOT/bin/myapp-job # myapp-job" >> /etc/config/crontab
crontab /etc/config/crontab && /etc/init.d/crond.sh restart
```

**When NOT to apply.** A long-running daemon can schedule work internally and
skip cron entirely, which leaves nothing to clean up.
