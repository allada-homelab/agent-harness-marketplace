---
type: Best-Practice Rule
title: Set `ENV NODE_ENV=production` in the final runtime stage only
description: Set `ENV NODE_ENV=production` in the final runtime stage only; setting it in `base` or `builder` silently skips `devDependencies` during install.
tags: [environment-variables, dependencies]
x-bp-when: node-js
---

**What.** Declare `ENV NODE_ENV=production` in the final runtime stage, never
in a shared `base` stage or the `build` stage where `npm ci` / `pnpm install`
runs.

**Why.** Both `npm ci` and `pnpm install` inspect `NODE_ENV`: when
`NODE_ENV=production` is set during install, they silently skip all
`devDependencies` (`typescript`, `vite`, `esbuild`, `@types/*`), causing the
subsequent `npm run build` step to fail with `tsc: not found`. Conversely,
omitting `NODE_ENV=production` in the final stage disables framework production
caches (Express view caching, React prod builds) and leaks verbose stack traces.

**How.**

```dockerfile
# bad — shared base sets NODE_ENV=production; builder skips devDependencies
FROM node:24-trixie-slim AS base
ENV NODE_ENV=production

# good — unset in base/builder; set only in final runtime stage
FROM base AS final
ENV NODE_ENV=production
```

**When NOT to apply.** Single-purpose runtime-only builds that truly have no
`devDependencies` to install or compile step to run.
