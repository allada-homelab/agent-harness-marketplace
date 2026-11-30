---
type: Best-Practice Rule
title: Plan for signature enforcement
description: "Plan for signature enforcement: unsigned packages are blocked by default and `QNAP_CODE_SIGNING` works only inside QNAP's pipeline."
tags: [supply-chain, publishing]
---

**What.** Expect unsigned packages to be blocked. Document for users the
App Center setting "Allow installation and execution of applications without
a digital signature". Treat `QNAP_CODE_SIGNING=1` as available only to
packages built in QNAP's own pipeline; a third party gets a QNAP-signed
package only through the App Center submission process.

**Why.** The setting is off by default on QTS 5.0 and later, and even with it
on, App Center refuses packages whose signature was tampered with
([QTS 5.0 App Center settings](https://docs.qnap.com/operating-system/qts/5.0.x/en-us/app-center-settings-8C55F8A1.html)).
Signatures are also checked at runtime: users on QTS 5.2.7 saw "has an
invalid digital signature. The app has stopped"
([QNAP community, 2025-10-05](https://community.qnap.com/t/2500)).
`QNAP_CODE_SIGNING=1` signs against QNAP's code-signing server and verifies at
install; the QDK template notes it "currently can be done only inside QNAP"
(QDK guide §14).

**How.**

```sh
# qpkg.cfg for a third-party package: leave QNAP code signing off
# QNAP_CODE_SIGNING="1"
```

State in the install docs that the unsigned-app setting is required, and that
a firmware update may turn it off again.

**When NOT to apply.** Packages distributed through the official App Center
are signed by QNAP during publication.
