---
type: Best-Practice Rule
title: Keep Playwright browsers, VS Code server extensions, Claude Code's native installs and Terraform's plugin cache per container
description: "Keep Playwright browsers, VS Code server extensions, Claude Code's native installs and Terraform's plugin cache per container: each deletes or assumes exclusive use of what it thinks is unused."
tags: [caching, volumes]
x-bp-when: devcontainer
---

**What.** These directories look like caches but are not safe to share
across containers. Give each container its own copy (a per-worktree
volume, DEVC-013, or the container filesystem).

| Directory | Why sharing breaks | If you must share |
|---|---|---|
| Playwright browsers (`PLAYWRIGHT_BROWSERS_PATH`) | Installs remove browsers they consider stale ([Stale browser removal](https://playwright.dev/docs/browsers)). Live (2026-11-21): installing Playwright 1.56 deleted 1.49's browser in a shared path, because the per-install link file is keyed by a hash of the package path, which was the same in both containers | `PLAYWRIGHT_SKIP_BROWSER_GC=1` (or `--no-remove`) in every container; same-distro images only (Firefox and WebKit builds are distro-specific, their directory names are not); `install-deps` per image |
| VS Code server extensions (`~/.vscode-server/extensions`) | VS Code maintainer: "We need to be careful not to mislead the user towards sharing the same extension location between containers because that invalidates assumptions about exclusive access in the extension management." ([vscode-remote-release#421](https://github.com/microsoft/vscode-remote-release/issues/421)) | Don't |
| Claude Code native installs (`~/.local/share/claude/versions`) | "The native installer deletes old versions … it keeps the two newest versions and deletes the rest. A session on another machine that is running a deleted version loses its binary." ([setup — Install on network storage](https://code.claude.com/docs/en/setup)) | Disable Claude Code's own updates (`DISABLE_UPDATES`) and install versions with your own tooling |
| Terraform / OpenTofu plugin cache (`plugin_cache_dir`, `TF_PLUGIN_CACHE_DIR`) | "The plugin cache directory is not guaranteed to be concurrency safe." ([CLI config](https://developer.hashicorp.com/terraform/cli/config/config-file)) | Don't run two `init`s against it at once |

**Why.** Each tool assumes exclusive access to its directory.
Playwright and Claude Code delete what they believe is unused, and in a
shared directory that includes the version another container is
running, so that container loses its browser or binary mid-session.
VS Code's extension management and Terraform's plugin cache make no
promise for concurrent users at all.

A per-container extensions volume has its own leak: old extension
versions are never pruned inside a long-lived dev container. One
container held 6 Claude Code and 3 ChatGPT extension versions, about
7 GB. Recreate the container or prune old versions periodically.

**How.**

```jsonc
{
  "mounts": [
    // per worktree, never a shared name
    "source=myrepo-vscode-ext-${devcontainerId},target=/home/vscode/.vscode-server/extensions,type=volume"
  ]
}
```

**When NOT to apply.** Hosts that only ever run one dev container.
Playwright with GC disabled in every container and only same-distro
images. Claude Code installs managed by your own tooling with its
updates disabled.
