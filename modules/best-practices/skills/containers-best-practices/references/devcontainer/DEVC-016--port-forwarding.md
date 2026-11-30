---
type: Best-Practice Rule
title: "`runArgs` + port forwarding patterns"
description: Use `forwardPorts` + `portsAttributes` for editor port forwarding, but the devcontainer CLI ignores them — use `appPort` (published on `127.0.0.1`) for headless use, with the server listening on `0.0.0.0` inside the container (a loopback-bound server resets published connections); `runArgs` only for flags the spec doesn't model.
tags: [network, configuration]
x-bp-when: devcontainer
---

**What.** Three related but distinct knobs for what gets exposed and how
the container runs:

| Field | Purpose |
|---|---|
| `appPort` | Editor-agnostic: *published* with Docker `-p` when the container is created, so it works under any tool, including the devcontainer CLI. A number `P` is published as `-p 127.0.0.1:P:P` (loopback only); a string is passed to `-p` verbatim. The app must listen on `0.0.0.0` inside the container. |
| `forwardPorts` | List of container ports the *editor* forwards to the local machine. VS Code makes them clickable in the Ports panel. |
| `portsAttributes` | Per-port metadata for editor forwards: label, `onAutoForward` ("notify" / "openBrowser" / "silent"), protocol. |
| `runArgs` | Raw `docker run` flags appended at container start (image / Dockerfile configs only — not applied to Docker Compose). Use for things the spec doesn't model directly (ulimits, devices, sysctls). |

**Why.** `forwardPorts` + `portsAttributes` is the spec-recommended,
editor-aware way to expose ports — VS Code shows them in the "Ports"
panel, forwards them on `localhost`, and remembers them across
sessions. But it is implemented by the editor: the devcontainer CLI parses
`forwardPorts`/`portsAttributes` and never acts on them. A config that is
also started headless (`devcontainer up`, CI, coding agents) gets no
ports from `forwardPorts`. `appPort` is the working option there. The
spec's own advice to prefer `forwardPorts` assumes an editor is attached.

`appPort` *publishes* the port, so requests reach the app over the
container's network interface, not its loopback. A server bound to
`127.0.0.1` inside the container rejects them. The spec: "your
application may need to listen on all interfaces (`0.0.0.0`) not just
`localhost`", and "If your application only accepts calls from
`localhost`, it will reject connections from published ports". An editor
forward looks like `localhost` to the app, so the same server works in
VS Code and fails headless. Checked with a busybox `httpd` behind
`-p 127.0.0.1:P:8080`: bound to `127.0.0.1` inside, `curl` failed with
`Recv failure: Connection reset by peer`; bound to `0.0.0.0`, it returned
200. A config that uses `appPort` must start its servers on `0.0.0.0`
(`--host 0.0.0.0` for uvicorn and Vite). The host side stays
loopback-only, because the CLI publishes a number on `127.0.0.1`.
`runArgs` is the escape hatch for everything else. Capabilities, security
options, privileged mode and init have first-class properties
(DEVC-017, DEVC-018) — use those instead.

**How.**

```jsonc
{
  "image": "myimage",
  // editor sessions
  "forwardPorts": [3000, 5432, 8080],
  "portsAttributes": {
    "3000": { "label": "frontend", "onAutoForward": "openBrowser" },
    "5432": { "label": "postgres", "onAutoForward": "silent" },
    "8080": { "label": "api", "onAutoForward": "notify" }
  },
  "runArgs": [
    "--ulimit", "nofile=65536:65536"       // raise fd limit for high-concurrency tooling
  ]
}
```

```jsonc
{
  "image": "myimage",
  // started by the devcontainer CLI: published on host loopback as 127.0.0.1:3000
  // the server inside must listen on 0.0.0.0:3000, or published traffic is reset
  "appPort": [3000]
}
```

Cite: [containers.dev — forwardPorts, portsAttributes, appPort](https://containers.dev/implementors/json_reference/#general-properties),
[spec — appPort needs `0.0.0.0`](https://github.com/devcontainers/spec/blob/c95ffeed1d059abfe9ffbe79762dc2fa4e7c2421/docs/specs/devcontainerjson-reference.md?plain=1#L47),
[spec — publishing vs forwarding ports](https://github.com/devcontainers/spec/blob/c95ffeed1d059abfe9ffbe79762dc2fa4e7c2421/docs/specs/devcontainerjson-reference.md?plain=1#L167-L170),
[runArgs is image/Dockerfile-specific](https://containers.dev/implementors/json_reference/#image-or-dockerfile-specific-properties),
[CLI singleContainer.ts L346-L348 — appPort publishing (v0.89.0)](https://github.com/devcontainers/cli/blob/v0.89.0/src/spec-node/singleContainer.ts#L346-L348),
[CLI imageMetadata.ts — forwardPorts only merged, never used (v0.89.0)](https://github.com/devcontainers/cli/blob/v0.89.0/src/spec-node/imageMetadata.ts#L192-L209).

**When NOT to apply.** When the container doesn't expose any services
(`forwardPorts` unnecessary). When the defaults are fine for `runArgs`
— don't sprinkle flags you don't need. `appPort` is unnecessary for a
config only ever opened in an editor.
