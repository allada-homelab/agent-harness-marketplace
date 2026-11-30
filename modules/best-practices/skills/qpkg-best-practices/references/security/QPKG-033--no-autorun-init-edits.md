---
type: Best-Practice Rule
title: Never depend on `autorun.sh` or silently edit system init or cron
description: Never depend on `autorun.sh` or silently edit system init or cron state.
tags: [permissions, configuration]
---

**What.** A package starts through its service script and the QPKG
lifecycle only. It does not install or depend on `autorun.sh`, and it does
not change system init scripts or cron entries other than its own clearly
marked lines (QPKG-032).

**Why.** Since QTS 4.3.3, `autorun.sh` runs only when the user enables
"Run user defined startup processes (autorun.sh)" in Control Panel
([QNAP FAQ](https://www.qnap.com/en/how-to/faq/article/running-your-own-application-at-startup),
2023-07-06), so a package that relies on it does not start for most users.
The QSnatch malware persisted on QNAP devices by modifying cron and init
scripts ([CISA AA20-209A](https://www.cisa.gov/news-events/cybersecurity-advisories/aa20-209a),
2020), so a package that edits that state without saying so looks exactly
like an infection to users and reviewers.

**How.** Put boot-time work in the service script's `start` (QPKG-015) and
declare ordering with `Dependency=` (QPKG-018).

**When NOT to apply.** Never for a distributed package. A personal script on
your own NAS is outside this skill.
