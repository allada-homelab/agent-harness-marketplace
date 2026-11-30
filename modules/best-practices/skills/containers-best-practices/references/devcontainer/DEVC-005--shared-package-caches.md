---
type: Best-Practice Rule
title: "Share package-manager caches across dev containers: one named volume per tool"
description: Share each concurrency-safe package-manager cache (uv, Go build + module cache, npm, bun) as one host-wide named volume (`uv-cache`, not `<repo>-uv-cache`) at the same absolute path in every dev container, on a local volume, never NFS; schedule `uv cache prune` for idle times and never run a cache's clean or `--force` command while other containers use it.
tags: [caching, volumes]
x-bp-when: devcontainer
---

**What.** Persist package-manager caches in named volumes so a rebuild
does not re-download everything. For a cache whose upstream documents
concurrent access as safe, mount **one** volume per tool (`uv-cache`,
not `<repo>-uv-cache`), shared by every dev container on the host, at
the same absolute path in each. The volume must be local to the host,
and every container runs as the same uid. Never run a cache's clean or
force command while another container may be using it.

| Cache | Variable | Upstream guarantee | Conditions |
|---|---|---|---|
| uv | `UV_CACHE_DIR` | "uv's cache supports multiple concurrent readers and writers"; "multiple versions of uv can safely read and write to the same cache directory" (buckets are versioned, so mixed versions duplicate some entries) | `UV_LINK_MODE=copy` (DEVC-029). No automatic GC: schedule `uv cache prune` when containers are idle. Never `--force` |
| Go build cache | `GOCACHE` | "The cache is safe for concurrent invocations of the go command." | Absolute path. Share only across images with the same base OS and C libraries, because "the build cache does not detect changes to C libraries imported with cgo". Toolchain versions get distinct cache keys |
| Go module cache | `GOMODCACHE` | "Multiple instances of the go command may safely access the same module cache at the same time." | Absolute path; `GOFLAGS=-modcacherw` so the cache can be removed later |
| npm | `npm_config_cache` | cacache: "Lockless, high-concurrency cache access"; npm: "All data that passes through the cache is fully verified for integrity on both insertion and extraction." | Only the cache is shared; `node_modules` stays per project |
| bun | `BUN_INSTALL_CACHE_DIR` | Packages extract to a temporary directory and are renamed into place (`src/install/extract_tarball` in oven-sh/bun) | Hardlinks fall back to copy across mounts (DEVC-029). Don't enable `globalStore` on a shared cache |
| pre-commit | `PRE_COMMIT_HOME` | Locked clone and env install | See DEVC-031 |

**Why.** Without a cache volume, every "rebuild dev container" wipes
the cache and the next `uv sync` / `npm ci` / `go build` re-downloads
the world. A per-project or per-worktree cache volume fixes rebuilds but
stores the same wheels and modules once per repo, so disk use grows
with every project for no correctness gain. These caches are built for
concurrent readers and writers.

Their guarantees rest on OS file locks (uv's are `flock`,
`crates/uv-fs/src/locked_file.rs`), which hold for containers on one
host sharing a local volume and not across machines. Go's cache source
says it is safe for multiple processes "on a single machine ... in a
local file system" and "NOT safe for multiple processes on different
machines to share a cache directory (for example, if the directory were
stored in a network file system)". Live (2026-11-21, two concurrent
containers sharing a local named volume, same uid): uv 0.5.31 and 0.9.0
installing into one cache, and Go 1.24 and 1.25 building against one
`GOCACHE`, all passed.

The clean commands are the unsafe part. uv blocks cache-modifying
commands while other uv commands run, with a 5-minute default timeout
(`UV_LOCK_TIMEOUT`); `--force` skips that lock. Don't run `go clean
-cache` / `-modcache`, `npm cache clean` / `verify`, or `bun pm cache
rm` while other containers install or build.

Sources: [uv cache](https://docs.astral.sh/uv/concepts/cache/),
[cmd/go build cache](https://pkg.go.dev/cmd/go#hdr-Build_and_test_caching),
[cmd/go cache.go](https://github.com/golang/go/blob/master/src/cmd/go/internal/cache/cache.go),
[Go module cache](https://go.dev/ref/mod#module-cache),
[cacache](https://github.com/npm/cacache),
[npm cache](https://docs.npmjs.com/cli/commands/npm-cache),
[bun install](https://bun.sh/docs/pm/cli/install).

**How.** Pin each tool to the same absolute path in every repo's
config (python-template does this for uv in
[PR 117](https://github.com/allada-homelab/python-template/pull/117)
and for pre-commit in
[PR 118](https://github.com/allada-homelab/python-template/pull/118)):

```jsonc
{
  "mounts": [
    // one volume per tool, shared by every dev container on this host
    "source=uv-cache,target=/home/vscode/.cache/uv,type=volume",
    "source=go-build-cache,target=/home/vscode/.cache/go-build,type=volume",
    "source=go-mod-cache,target=/home/vscode/go/pkg/mod,type=volume",
    "source=npm-cache,target=/home/vscode/.npm,type=volume"
  ],
  "containerEnv": {
    "UV_CACHE_DIR": "/home/vscode/.cache/uv",
    "UV_LINK_MODE": "copy",
    "GOCACHE": "/home/vscode/.cache/go-build",
    "GOMODCACHE": "/home/vscode/go/pkg/mod",
    "GOFLAGS": "-modcacherw",
    "npm_config_cache": "/home/vscode/.npm"
  },
  // fresh volumes and the parent dirs Docker creates for them are root-owned (DEVC-013)
  "onCreateCommand": "sudo chown vscode:vscode /home/vscode/.cache /home/vscode/.cache/uv /home/vscode/.cache/go-build /home/vscode/go /home/vscode/go/pkg /home/vscode/go/pkg/mod /home/vscode/.npm"
}
```

Prune uv's cache from any one container on a schedule, when the
containers are idle. `uv cache prune` waits for running uv commands
instead of racing them:

```bash
uv cache prune
```

**When NOT to apply.** Caches on network storage (NFS), or containers
on different hosts: keep one cache per machine. Workloads that isolate
`GOCACHE` per worker on purpose, such as builds whose inputs the cache
key can't see, keep per-worker caches. Caches not in the table (pnpm,
cargo, pip, Maven, Gradle) are not covered by this rule; keep them on
`<repo>-<tool>` volumes (DEVC-013) unless their upstream documents
concurrent sharing. Air-gapped repos whose cache is already a vendored
on-disk mirror.
