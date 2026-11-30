---
type: Best-Practice Rule
title: Declare `hostRequirements.gpu` for GPU dev containers
description: Declare `hostRequirements.gpu` for GPU dev containers; don't hard-code `runArgs --gpus all` (the CLI adds it when it detects a GPU).
tags: [gpu, configuration]
x-bp-when: devcontainer
---

**What.** When a dev container needs a GPU (ML work, CUDA builds),
declare it with `"hostRequirements": { "gpu": "optional" }` (or `true`,
or `{ "cores": ..., "memory": ... }`) so tooling can schedule onto a
capable host and surface the requirement.

**Why.** Without the declaration, a GPU-dependent container launches on a
host with no GPU and fails opaquely at first CUDA call — far from the
obvious cause. Declaring the requirement lets Codespaces/orchestrators
pick a suitable machine and gives a contributor a clear up-front signal
about what the project needs.

**How.**

```jsonc
"hostRequirements": { "gpu": "optional" }   // "optional" = use if present, don't block
```

Don't add `"runArgs": ["--gpus", "all"]` next to it. The devcontainer
CLI's `--gpu-availability` defaults to `detect`: when `hostRequirements.gpu`
is `true` or `"optional"`, it checks `docker info` for an nvidia runtime
and adds `--gpus all` itself. A hard-coded `--gpus all` makes the
container fail to start on GPU-less hosts, which defeats `"optional"`.
Force the flag from the command line when detection is wrong:
`devcontainer up --gpu-availability all` (or `none`).

Cite: [json_reference — hostRequirements](https://containers.dev/implementors/json_reference/#host-requirements),
[CLI `--gpu-availability` (v0.89.0)](https://github.com/devcontainers/cli/blob/v0.89.0/src/spec-node/devContainersSpecCLI.ts#L140),
[CLI singleContainer.ts L329-L336 — adds `--gpus all`](https://github.com/devcontainers/cli/blob/v0.89.0/src/spec-node/singleContainer.ts#L329-L336).

**When NOT to apply.** Containers with no GPU workload. Note runtime GPU
passthrough is still host/OS-dependent (native Linux, or WSL on Windows),
so the declaration documents intent but doesn't guarantee a GPU appears —
say so in the project's setup notes.
