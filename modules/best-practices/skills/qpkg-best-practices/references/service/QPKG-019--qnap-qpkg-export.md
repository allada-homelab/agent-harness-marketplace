---
type: Best-Practice Rule
title: Export `QNAP_QPKG` in the service script
description: Export `QNAP_QPKG=<name>` in the service script so Resource Monitor attributes child processes.
tags: [observability, resource-limits]
---

**What.** The service script exports `QNAP_QPKG=<name>` before it starts
anything.

**Why.** QTS Resource Monitor uses it to attribute child processes to the
package (QNAP "QPKG Development Guidelines", history 2.2.15). Without it, the
package's CPU and memory show up as unattributed system processes.

**How.**

```sh
export QNAP_QPKG=$QPKG_NAME
```

**When NOT to apply.** Never. It is one line in the QDK template.
