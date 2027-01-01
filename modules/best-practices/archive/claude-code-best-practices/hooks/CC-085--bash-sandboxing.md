---
type: Best-Practice Rule
title: Enable OS-level Bash sandboxing for real filesystem and network isolation
description: Enable OS-level Bash sandboxing (`sandbox.enabled`, `failIfUnavailable`, `autoAllowBashIfSandboxed`, `network.allowedDomains`, minimal `excludedCommands`) for real filesystem and network isolation.
tags: [least-privilege, network, filesystem]
x-bp-when: hooks
generated: {by: "process:rules-sweep", at: "2026-12-21T11:40:25.092991Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T11:40:25.092991Z", x-bp-against: "claude-code 2.1.353 (fbe9d926ef10)"}
---

**What.** Enable Claude Code's OS-level Bash sandbox (`sandbox.enabled: true`)
with an explicit `sandbox.network.allowedDomains` allow-list, use
`sandbox.autoAllowBashIfSandboxed: true` to safely reduce approval prompts
inside the sandbox, and keep `sandbox.excludedCommands` minimal (only tools
like `docker` that genuinely cannot run inside the sandbox). Leave
`sandbox.allowNestedUserNamespaces` unset unless a command needs user
namespaces (Chromium, rootless podman). Where the sandbox is the security
boundary (CI, unattended runs, `autoAllowBashIfSandboxed`), set
`sandbox.failIfUnavailable: true` so a sandbox that cannot start stops Claude
Code at startup instead of continuing with the sandbox off for the session.

**Why.** Tool-level permission deny rules (`Read(./.env)`) do not constrain
what an allowed Bash command can read or exfiltrate over the network
([CC-064](CC-064--deny-rules-read-grep.md)). OS-level sandboxing (Seatbelt on macOS, bubblewrap on
Linux) enforces filesystem write boundaries and outbound domain filtering at
the kernel/proxy level, stopping prompt-injected shell commands from
modifying files outside the workspace or exfiltrating secrets to arbitrary
hosts.

`failIfUnavailable` exits with an error instead of running unsandboxed:

Source: https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md
> Added `sandbox.failIfUnavailable` setting to exit with an error when sandbox is enabled but cannot start, instead of running unsandboxed

`allowNestedUserNamespaces` is an escape hatch of the same kind as
`excludedCommands`:

Source: https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md
> Added `sandbox.allowNestedUserNamespaces` so sandboxed commands on Linux can create user namespaces (Chromium, rootless podman); this lets them get around the sandbox's file protections

**How.**

```json
{
  "sandbox": {
    "enabled": true,
    "failIfUnavailable": true,
    "autoAllowBashIfSandboxed": true,
    "network": {
      "allowedDomains": ["registry.npmjs.org", "pypi.org", "github.com"]
    },
    "excludedCommands": ["docker"]
  }
}
```

Observed on Claude Code 2.1.353 with `bwrap` and `socat` off PATH (recorded
when the ledger was built; not re-run here): with the key, "Refusing to start without a
working sandbox (see sandbox.failIfUnavailable)." and exit 1; without it, "Sandbox disabled ... Commands
will run WITHOUT sandboxing." and the run continued.

**When NOT to apply.** Environments already running inside a disposable,
network-isolated container or VM where nested bubblewrap is unavailable
(e.g. unprivileged Docker without user namespaces) — enforce network and
filesystem boundaries at the container/VM layer instead. Hosted sessions (Claude Code on the web, cloud scheduled tasks) start despite `failIfUnavailable`, since the hosted container has no command sandbox:

Source: https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md
> Changed Claude Code on the web, cloud scheduled tasks and Cowork cloud sessions to start despite `sandbox.failIfUnavailable`: the hosted container has no command sandbox
