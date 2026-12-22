---
type: Best-Practice Rule
title: Bats tests write scratch files under $BATS_TEST_TMPDIR, not hand-built /tmp paths
description: "Put scratch files in `$BATS_TEST_TMPDIR` (per test), `$BATS_FILE_TMPDIR` (per file) or `$BATS_SUITE_TMPDIR` (per suite), never in fixed paths such as `/tmp/myapp-test`."
tags: [bats, testing]
x-bp-when: bats
generated: {by: "process:rules-sweep", at: "2026-12-21T10:22:04.368762Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T10:22:04.368762Z", x-bp-against: "bats-core 1.14.0 (eb7f42f8d608)"}
sources:
  - {id: "bats-writing-tests", resource: "https://github.com/bats-core/bats-core/blob/eb7f42f8d608ac693d7a4b67474f6714ea68cfc5/docs/source/writing-tests.md"}
---

**What.** Scratch files, fixtures and output in `.bats` tests go under `$BATS_TEST_TMPDIR` (one directory per test), `$BATS_FILE_TMPDIR` (per file) or `$BATS_SUITE_TMPDIR` (per suite), not a fixed path like `/tmp/myapp-test`.

**Why.** A fixed path is shared by every test, by parallel runs under `bats --jobs`, and by concurrent CI jobs, so tests collide and leak state into each other. Bats creates the three directories for each run. Observed on bats 1.14.0: a file written to `$BATS_TEST_TMPDIR` in one test was absent in the next test of the same file, which got its own directory. The collision between parallel runs was not reproduced.

Source: https://github.com/bats-core/bats-core/blob/eb7f42f8d608ac693d7a4b67474f6714ea68cfc5/docs/source/writing-tests.md

> `$BATS_TEST_TMPDIR` is a temporary directory unique for each test.
> Could be used to create files required only for specific tests.

**How.**

```bash
@test "writes its report" {
  run ./tool --out "${BATS_TEST_TMPDIR}/report.txt"
  [ "$status" -eq 0 ]
  [ -s "${BATS_TEST_TMPDIR}/report.txt" ]
}
```

Use `$BATS_FILE_TMPDIR` from `setup_file` for a fixture several tests of the file read, and `$BATS_SUITE_TMPDIR` for one shared by files.

**When NOT to apply.** A test of code that hardcodes its own path (a daemon that only writes to `/var/run/x.pid`) has to use that path; restore or clean it in `teardown`. A directory the test must keep after the run (for debugging) belongs to `bats --no-tempdir-cleanup`, not a fixed path.
