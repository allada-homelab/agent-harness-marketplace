---
type: Best-Practice Rule
title: Choose `remoteUser` vs `containerUser` consciously
description: Choose `remoteUser` vs `containerUser` consciously; on images that supply a non-root user (mcr devcontainers images do it via their metadata label) set neither.
tags: [permissions, least-privilege]
x-bp-when: devcontainer
---

**What.** Two related but distinct settings:

- `containerUser` — the user the container's *processes* run as. Equivalent to Dockerfile `USER`. **Defaults to the image's final `USER` directive.** For `mcr.microsoft.com/devcontainers/*` images that is `root`.
- `remoteUser` — the user the editor's *remote server* (`vscode-server`) and lifecycle commands run as. **Defaults to `containerUser`** when unset. The `mcr.microsoft.com/devcontainers/*` images set `remoteUser` (`vscode` for python, `node` for javascript-node) in their `devcontainer.metadata` image label, which the tooling merges in. That label, not the image `USER`, is why you land as `vscode`.

**Why.** The framing isn't "if you don't set these, you get root" — it's
"these override the image's defaults, and a wrong override is worse than
no override." When the base image already supplies a sensible non-root
user — via its final `USER` or a `remoteUser` in its `devcontainer.metadata`
label — the safest action is to set **neither** and let defaults flow
through. Setting `containerUser` overrides the image's `USER`, which can
break feature-installed users that expected the original UID.

A common mistake is forcing `containerUser: vscode` on an mcr
devcontainers image: the image's `USER` is `root` by design (features and
entrypoints run as root), and the label already makes `vscode` the
remote user. Forcing it runs the container's entrypoint and features'
entrypoint scripts as `vscode`, which can break the ones that need root.

A separate setting, **`userEnvProbe`** (default `loginInteractiveShell`),
controls how the editor probes the user's shell environment. On slow
shells (heavy `.bashrc`/`.zshrc` setups) this is often the culprit for
slow editor attach — set it to `loginShell` or `interactiveShell` if you
notice startup delays.

Cite: [containers.dev — remoteUser, containerUser, userEnvProbe](https://containers.dev/implementors/json_reference/),
[devcontainers/images python — remoteUser via metadata](https://github.com/devcontainers/images/blob/c04ecb19a95e23cf7a4275993cdb3119e9f97c60/src/python/.devcontainer/devcontainer.json#L28-L29)
(image config `User` is `root`: `docker buildx imagetools inspect mcr.microsoft.com/devcontainers/python:3-3.14-trixie`).

**How.**

```jsonc
// custom image without a pre-configured non-root user — set both explicitly
{
  "build": { "dockerfile": "Dockerfile" },
  "remoteUser": "vscode",
  "containerUser": "vscode"
}
```

```jsonc
// official devcontainer image — let the image's defaults flow through
{
  "image": "mcr.microsoft.com/devcontainers/python:3-3.14-trixie"
  // neither set; image USER is root, remoteUser "vscode" comes from the image's metadata label
}
```

If editor attach is slow, add:

```jsonc
"userEnvProbe": "loginShell"   // skip the interactive shell probe
```

**When NOT to apply.** Containers that genuinely need to run privileged
processes (rare in dev workflows — and if needed, scope it to specific
processes, not the editor). Setting `containerUser` when the image
already has the correct USER — usually unnecessary, sometimes harmful.
