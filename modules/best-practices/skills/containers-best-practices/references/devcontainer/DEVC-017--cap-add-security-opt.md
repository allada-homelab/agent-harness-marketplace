---
type: Best-Practice Rule
title: Use `securityOpt` / `capAdd` deliberately, not by reflex
description: "Add capabilities deliberately via the first-class `capAdd` / `securityOpt` properties (they also reach compose, unlike `runArgs`); never default to `privileged`. The merge only adds privilege: a Feature's or image label's `privileged: true` wins over your `false`, so audit what you pull in."
tags: [least-privilege, permissions]
x-bp-when: devcontainer
---

**What.** Linux capabilities, AppArmor/SELinux profiles, and seccomp
profiles control what privileged operations the container can perform.
The spec has first-class, cross-orchestrator properties for them —
`capAdd`, `securityOpt`, `privileged` (and `init`, DEVC-018). Prefer
these over the equivalent `runArgs` flags: `runArgs` applies only to
image/Dockerfile configs, while these properties also reach Docker
Compose configs (the CLI writes them into its generated compose
override), and they merge with values from features and image metadata
(a merge that only ever adds privilege — see below).

**Why.** A common mistake is `--privileged` (or `"privileged": true`)
when the actual need is one or two specific capabilities. `--privileged`
drops *all* security restrictions, including AppArmor/SELinux profiles,
seccomp filters, and capability bounds — turning the container into a
full host equivalent. Almost no dev workflow actually needs this.

Specific capabilities to know about for dev containers:

- `SYS_PTRACE` — native debuggers (gdb, lldb, strace, dtrace) need this to attach to processes.
- `NET_ADMIN` / `NET_RAW` — VPNs, packet captures, low-level networking.
- `SYS_ADMIN` — Docker-in-Docker without privileged; mount/unmount inside the container. Most dangerous; avoid unless required.

Seccomp/AppArmor:

- `seccomp=unconfined` — disable seccomp filter. Sometimes needed for native debugging on older kernels (`SYS_PTRACE` blocked by default seccomp profile).
- `apparmor=unconfined` — disable AppArmor. Sometimes needed for the same reason.

**How.**

```jsonc
{
  // good — add only what you need, as first-class properties
  "capAdd": ["SYS_PTRACE"],
  "securityOpt": ["seccomp=unconfined"]
}
```

**The merge only adds privilege.** `privileged` and `init` end up `true`
if any Feature or image-metadata entry sets them; `capAdd` and
`securityOpt` are the union of every source. devcontainer.json cannot
turn off a `privileged: true` that comes from a Feature (e.g.
`docker-in-docker`) or from the base image's `devcontainer.metadata`
label, even with an explicit `"privileged": false`. Checked with CLI
0.89.0 (`read-configuration --include-merged-configuration`): a config
with `"privileged": false` plus a local Feature declaring
`"privileged": true, "capAdd": ["SYS_PTRACE"]` merged to
`privileged: true`, `capAdd: ["SYS_PTRACE"]`. So audit what you pull in:
each Feature's `devcontainer-feature.json` and the image's
`devcontainer.metadata` label (`docker buildx imagetools inspect
--format '{{index (index .Image "linux/amd64").Config.Labels "devcontainer.metadata"}}' <image>`)
for `privileged`,
`capAdd` and `securityOpt`. To drop the privilege, drop the Feature or
image.

```jsonc
// bad — sledgehammer (and runArgs is silently ignored under Docker Compose)
"runArgs": ["--privileged"]
```

The [`docker-outside-of-docker` feature](https://github.com/devcontainers/features/tree/main/src/docker-outside-of-docker)
avoids `--privileged` but is **not** a safer, scoped alternative. It
bind-mounts the host's Docker socket (`/var/run/docker.sock` →
`/var/run/docker-host.sock`), and access to a rootful Docker daemon is
root on the host: any process in the container can
`docker run -v /:/host …`. See DEVC-025.

Cite: [json_reference — capAdd, securityOpt, privileged, init](https://containers.dev/implementors/json_reference/#general-properties),
[spec — merge logic for Features and image metadata](https://github.com/devcontainers/spec/blob/c95ffeed1d059abfe9ffbe79762dc2fa4e7c2421/docs/specs/devcontainer-reference.md?plain=1#L56-L64),
[CLI singleContainer.ts L359-L373 / dockerCompose.ts L520-L565 (v0.89.0)](https://github.com/devcontainers/cli/blob/v0.89.0/src/spec-node/dockerCompose.ts#L520-L565).

**When NOT to apply.** When you genuinely need `privileged` for an
isolated test environment that's never exposed to untrusted input (rare).
Document the reason inline. `runArgs` is still right for flags with no
property (`--ulimit`, `--device`, `--sysctl`) in image/Dockerfile configs.
