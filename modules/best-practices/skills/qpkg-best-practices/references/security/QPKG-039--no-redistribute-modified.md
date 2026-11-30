---
type: Best-Practice Rule
title: Do not redistribute modified QNAP packages or decompiled code
description: Do not redistribute a modified QNAP package or decompiled QNAP code.
tags: [publishing, supply-chain]
x-bp-when: vendor-patch
---

**What.** Keep a patched or unpacked QNAP package, and any decompiled QNAP
code, on your own systems. Share the patch method (QPKG-035), not the
modified package or code.

**Why.** QNAP's Software Terms of Use §4 prohibit distributing the licensed
software, modifying it, creating derivative works and decompiling it
([QNAP Software Terms of Use](https://www.qnap.com/en/legal/qnap-software-terms-of-use),
revised 2026-10-01). Open-source components bundled inside keep their own
licenses (§5), but QNAP's glue code does not.

**How.** Publish the runtime patch script, which downloads nothing from QNAP
and edits the user's own installed copy, or replace the vendor app with an
open-source one.

**When NOT to apply.** Open-source components inside the package (for
example OpenStack Swift in QuObjects) can be used under their own licenses,
taken from their upstream source rather than from the QNAP package.
