---
type: Best-Practice Rule
title: Close FD 3 when a bats test starts a background or long-running child
description: "Redirect `3>&-` on any command a bats test, `setup` or `setup_file` starts in the background or as a daemon, or bats waits for that child to exit."
tags: [bats, testing]
x-bp-when: bats
generated: {by: "process:rules-sweep", at: "2026-12-21T10:22:04.269533Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T10:22:04.269533Z", x-bp-against: "bats-core 1.14.0 (eb7f42f8d608)"}
sources:
  - {id: "bats-writing-tests", resource: "https://github.com/bats-core/bats-core/blob/eb7f42f8d608ac693d7a4b67474f6714ea68cfc5/docs/source/writing-tests.md"}
---

**What.** When a test, `setup` or `setup_file` starts a background process or daemon, add `3>&-` to that command: `server --port 0 3>&- &`.

**Why.** Bats uses file descriptor 3 for its own output. A background child inherits it, and bats, as the parent, waits for the descriptor to close, so the run stalls for the child's whole lifetime. A daemon blocks it indefinitely. Observed on bats 1.14.0 with a test whose only command was `sleep 5 &`: the run took 5 s; with `sleep 5 3>&- &` it took 1 s.

Source: https://github.com/bats-core/bats-core/blob/eb7f42f8d608ac693d7a4b67474f6714ea68cfc5/docs/source/writing-tests.md

> Bats, as the parent process, will wait for the file descriptor to be closed by the child process before continuing execution. If the child process takes a lot of time to complete (eg if the child process is a `sleep 100` command or a background service that will run indefinitely), Bats will be similarly blocked for the same amount of time.

**How.**

```bash
setup_file() {
  python3 -m http.server 0 3>&- &
  SERVER_PID=$!
  export SERVER_PID
}

teardown_file() {
  kill "${SERVER_PID}"
}
```

The docs say to close FD 3 on "any command that may launch long-running child processes", so also apply it to a wrapper script that forks a daemon.

**When NOT to apply.** A foreground command that exits before the test ends does not hold FD 3 open past that point. Redirecting `3>&-` on a command that itself needs to write to bats' FD 3 (for example to print to the terminal) drops that output; keep it for the child that does not.
