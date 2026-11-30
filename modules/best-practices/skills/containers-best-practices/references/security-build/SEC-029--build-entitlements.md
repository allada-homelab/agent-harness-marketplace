---
type: Best-Practice Rule
title: Don't grant builds privileged entitlements (`RUN --security=insecure`, `RUN --network=host`)
description: Don't grant builds privileged entitlements — flag `RUN --security=insecure` (equivalent to `--privileged`), `RUN --network=host`, `--allow`/`--allow-insecure-entitlement`, and compose `build.entitlements` / `build.privileged`.
tags: [least-privilege, permissions]
x-bp-when: dockerfile
---

**What.** Flag `RUN --security=insecure` and `RUN --network=host` in a
Dockerfile, the `--allow security.insecure` / `--allow network.host`
build flags and `--allow-insecure-entitlement` on a builder in CI or
scripts, and `build.entitlements` / `build.privileged: true` in a
compose file.

**Why.** `--security=insecure` runs the step without the sandbox, which
"is equivalent to running `docker run --privileged`"; `--network=host`
runs it "in the host's network environment". On the builder (often a
shared CI runner) any step in that build, including a dependency's
install script, then gets host-root-equivalent access or reaches
services on the host network. Both are entitlements: the builder must
allow them and the build request must pass `--allow`. Checked live on
the default `docker` driver (BuildKit v0.34.0): without `--allow`, the
builds failed with `security.insecure is not allowed` and
`network.host is not allowed` (rc=1); with `--allow network.host` the
`--network=host` step ran (rc=0) with no builder setting, so on that
driver the build flag is the only gate.

**How.** Remove the flags and get the input another way:

```dockerfile
# bad — privileged / host-network build steps
RUN --security=insecure ./build-with-loop-devices.sh
RUN --network=host curl -fsSL http://localhost:8080/schema.json -o schema.json

# good — the input comes from the build context, not the host network
COPY schema.json .
```

```yaml
# bad — compose grants the same privileges
services:
  app:
    build:
      context: .
      privileged: true
      entitlements: [security.insecure, network.host]
```

Cite: [Dockerfile reference — RUN --security](https://docs.docker.com/reference/dockerfile/#run---security),
[Dockerfile reference — RUN --network](https://docs.docker.com/reference/dockerfile/#run---network),
[Compose build — entitlements](https://docs.docker.com/reference/compose-file/build/#entitlements),
[Compose build — privileged](https://docs.docker.com/reference/compose-file/build/#privileged).

**When NOT to apply.** A build that genuinely needs elevated privileges
(nested containerd, loop devices) on a dedicated, ephemeral builder that
runs only trusted Dockerfiles. Allow the entitlement on that builder
only, never on a shared runner.
