---
type: Best-Practice Rule
title: Never run `npm`/`pnpm`/`yarn`/`bun run` as production PID 1; run the runtime directly behind `tini`
description: Never run `npm`/`pnpm`/`yarn`/`bun run` as production PID 1; run `node dist/index.js` directly behind `tini` (or `bun dist/index.js`) with a zero-dependency `fetch()` `HEALTHCHECK`.
tags: [signals, graceful-shutdown]
x-bp-when: node-js
---

**What.** Invoke `node dist/index.js` directly behind `tini`
(`ENTRYPOINT ["/usr/bin/tini", "--"]`, `CMD ["node", "dist/index.js"]`), or
`ENTRYPOINT ["bun", "dist/index.js"]` for Bun. Never use
`CMD ["npm", "start"]`, `CMD ["pnpm", "start"]`, or `CMD ["yarn", "start"]` in
production. Use Node/Bun's built-in global `fetch()` for `HEALTHCHECK` instead
of installing `curl`.

**Why.** Package-manager wrappers (`npm start`, `pnpm start`) swallow or delay
`SIGTERM`, causing 10-second `SIGKILL` shutdowns and dropped in-flight requests,
waste ~50 MB of RAM, and force shipping package-manager tooling into the runtime
stage. Even when running `node` directly, Node handles `SIGTERM` itself but does
**not** reap zombie children if the app spawns subprocesses — `tini` handles
both (DOCKER-006).

**How.**

```dockerfile
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["node", "dist/index.js"]

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD ["node", "-e", "fetch('http://127.0.0.1:3000/healthz').then(r => process.exit(r.ok ? 0 : 1)).catch(() => process.exit(1))"]
```

**When NOT to apply.** Local development targets (`--target dev`) where a watch
runner (`npm run dev`, `tsx watch`) is intentionally used.
