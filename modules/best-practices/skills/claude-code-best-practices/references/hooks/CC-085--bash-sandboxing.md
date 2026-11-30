---
type: Best-Practice Rule
title: Enable OS-level Bash sandboxing for real filesystem and network isolation
description: Enable OS-level Bash sandboxing (`sandbox.enabled`, `autoAllowBashIfSandboxed`, `network.allowedDomains`, minimal `excludedCommands`) for real filesystem and network isolation.
tags: [least-privilege, network, filesystem]
x-bp-when: hooks
---

**What.** Enable Claude Code's OS-level Bash sandbox (`sandbox.enabled: true`)
with an explicit `sandbox.network.allowedDomains` allow-list, use
`sandbox.autoAllowBashIfSandboxed: true` to safely reduce approval prompts
inside the sandbox, and keep `sandbox.excludedCommands` minimal (only tools
like `docker` that genuinely cannot run inside the sandbox).

**Why.** Tool-level permission deny rules (`Read(./.env)`) do not constrain
what an allowed Bash command can read or exfiltrate over the network
([CC-064](CC-064--deny-rules-read-grep.md)). OS-level sandboxing (Seatbelt on macOS, bubblewrap on
Linux) enforces filesystem write boundaries and outbound domain filtering at
the kernel/proxy level, stopping prompt-injected shell commands from
modifying files outside the workspace or exfiltrating secrets to arbitrary
hosts.

**How.**

```json
{
  "sandbox": {
    "enabled": true,
    "autoAllowBashIfSandboxed": true,
    "network": {
      "allowedDomains": ["registry.npmjs.org", "pypi.org", "github.com"]
    },
    "excludedCommands": ["docker"]
  }
}
```

**When NOT to apply.** Environments already running inside a disposable,
network-isolated container or VM where nested bubblewrap is unavailable
(e.g. unprivileged Docker without user namespaces) — enforce network and
filesystem boundaries at the container/VM layer instead.
