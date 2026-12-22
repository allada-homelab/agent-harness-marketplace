---
type: Best-Practice Rule
title: Never run `npm`/`pnpm`/`yarn`/`bun run` as production PID 1; run the runtime directly behind `tini`
description: Never run `npm`/`pnpm`/`yarn`/`bun run` as production PID 1; run `node dist/index.js` directly behind `tini` (or `bun dist/index.js`) with a zero-dependency `fetch()` `HEALTHCHECK`.
tags: [signals, graceful-shutdown]
x-bp-when: node-js
generated: {by: "process:rules-sweep", at: "2026-12-21T14:54:14.678051Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T14:54:14.678051Z", x-bp-against: "docker-node@b88a487; Docker Engine 29.9.0, Buildx v0.38.0, Compose v5.6.0"}
---

**What.** Invoke `node dist/index.js` directly behind `tini`
(`ENTRYPOINT ["/usr/bin/tini", "--"]`, `CMD ["node", "dist/index.js"]`), or
`ENTRYPOINT ["bun", "dist/index.js"]` for Bun. Never use
`CMD ["npm", "start"]`, `CMD ["pnpm", "start"]`, or `CMD ["yarn", "start"]` in
production. An init supplied at run time (`docker run --init`, Compose
`init: true`) does the same job as a baked-in `tini`. Use Node/Bun's built-in global `fetch()` for `HEALTHCHECK` instead
of installing `curl`.

**Why.** Package-manager wrappers (`npm start`, `pnpm start`) swallow or delay
`SIGTERM`, causing 10-second `SIGKILL` shutdowns and dropped in-flight requests,
waste ~50 MB of RAM, and force shipping package-manager tooling into the runtime
stage. Even when running `node` directly, as PID 1 it gets no default signal
handling: `SIGTERM` and `SIGINT` are ignored unless the app registers handlers,
and it does **not** reap zombie children if the app spawns subprocesses. An init
(`tini`) fixes both (DOCKER-006).

Source: https://github.com/nodejs/docker-node/blob/b88a487c8c7dc48b1990f1321fec1b15074b6387/docs/BestPractices.md#L62-L70

> a Node.js process running as PID 1 will not respond to `SIGINT` (`CTRL-C`) and similar signals.

Observed on Docker Engine 29.9.0: `docker stop` of `node:24-slim` running
`setInterval(()=>{},1000)` took 11.2 s without `--init` (SIGTERM ignored, killed
after the grace period) and 0.24 s with `--init`.

**How.** Bake `tini` in as below, or supply an init at run time with
`docker run --init` or Compose `init: true`.

```dockerfile
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["node", "dist/index.js"]

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD ["node", "-e", "fetch('http://127.0.0.1:3000/healthz').then(r => process.exit(r.ok ? 0 : 1)).catch(() => process.exit(1))"]
```

**When NOT to apply.** Local development targets (`--target dev`) where a watch
runner (`npm run dev`, `tsx watch`) is intentionally used.
