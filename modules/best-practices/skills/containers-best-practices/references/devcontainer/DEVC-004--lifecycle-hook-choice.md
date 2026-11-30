---
type: Best-Practice Rule
title: Pick the right lifecycle hook
description: "Pick the right lifecycle hook: `onCreateCommand` vs `updateContentCommand` vs `postCreateCommand` vs `postStartCommand` vs `postAttachCommand`; every in-container hook sees the mounted source, prebuild hooks get no user secrets (credential steps go in `postCreateCommand`), and a failing hook skips all later ones."
tags: [hooks, dev-environment]
x-bp-when: devcontainer
---

**What.** Use the right hook for the right kind of work. The dev container
spec defines (in order of execution within a single create/start cycle):

| Hook | Runs | Where | Use for |
|---|---|---|---|
| `initializeCommand` | Every time the tool starts/resumes the dev container (not just first create); "may run more than once during a given session" | Host — it runs repo code on your machine, so keep it small and idempotent | Fetch credentials, generate compose `.env`, decrypt local secrets |
| `onCreateCommand` | Once per container *create* (re-runs on "Rebuild Container") | Container | Heavy one-time setup that depends on container state but not repo state (rare — usually goes in image) |
| `updateContentCommand` | After `onCreateCommand` during create. Locally that is once per create; only cloud services / prebuilds re-run it to refresh a cached container | Container | Idempotent steps a prebuild should refresh when repo content changes (uncommon) |
| `postCreateCommand` | Once per create, after content is in place | Container | Install repo deps from lockfile, wire git hooks |
| `postStartCommand` | Inside container, every start (including restart and resume) | Container | Refresh transient state, start dev services |
| `postAttachCommand` | When the editor attaches | Container | Print welcome message, open a default file |

A separate top-level **`waitFor`** field controls which hook the editor
*blocks on* before attaching (default `updateContentCommand`). If you put
critical setup in `postCreateCommand`, set `"waitFor": "postCreateCommand"`
so the editor doesn't attach to a half-set-up container. Otherwise, in
VS Code, `postCreateCommand` runs in the background and a fast typer can
hit a "command not found" error before `uv sync` finishes.

That background behavior is editor-side. The devcontainer CLI's `up`
runs every hook synchronously, in order, and returns only after
`postAttachCommand`. There `waitFor` matters only with
`--skip-non-blocking-commands`, where it marks the hook to stop after.
Under the CLI, `onCreateCommand`, `updateContentCommand` and
`postCreateCommand` run once per container create (`updateContentCommand`
re-runs only with `--prebuild`), `postStartCommand` on every start, and
`postAttachCommand` on every `up`.

**A failing hook stops the rest.** The spec: "If one of the lifecycle
scripts fails, any subsequent scripts will not be executed." Checked with
CLI 0.89.0: a `postCreateCommand` of `exit 1` made `devcontainer up` exit
1, logging `postCreateCommand from devcontainer.json failed with exit
code 1. Skipping any further user-provided commands.`, and the
`postStartCommand` never ran. Exit non-zero only for errors that make the
container unusable; warn and continue for the rest (DEVC-019's
`post-create.sh` / `post-start.sh` do this).

Cite: [containers.dev — Lifecycle scripts](https://containers.dev/implementors/json_reference/#lifecycle-scripts),
[spec — lifecycle script table, mount timing and failure rule](https://github.com/devcontainers/spec/blob/c95ffeed1d059abfe9ffbe79762dc2fa4e7c2421/docs/specs/devcontainerjson-reference.md?plain=1#L71-L81),
[CLI injectHeadless.ts — hook order and markers (v0.89.0)](https://github.com/devcontainers/cli/blob/v0.89.0/src/spec-common/injectHeadless.ts#L367-L446).

**Why.** Mixing these up causes subtle bugs: heavy work in `postStartCommand`
slows every editor restart; host-side work in any `post*` hook never runs
at all. Source mounting is not a reason to pick one hook over another:
every in-container hook "fires after your source code has been mounted"
(checked: `onCreateCommand` listed the workspace's `.devcontainer/`).
The real constraint is credentials. Cloud services run `onCreateCommand`
and `updateContentCommand` when they prebuild, so those hooks "will not
typically have access to user-scoped assets or secrets". Steps that need
the user's credentials (a private-index token, `gh auth`) go in
`postCreateCommand`.

**How.** Typical pattern:

```jsonc
{
  "initializeCommand": "cp -n .env.example .env || true",
  "postCreateCommand": "uv sync && pre-commit install",
  "postStartCommand": "echo 'Ready. Run: uv run dev'",
  "waitFor": "postCreateCommand"
}
```

**When NOT to apply.** When you only need one of these (most projects need
`postCreateCommand` and nothing else — that's fine). Even then, setting
`waitFor: postCreateCommand` is cheap insurance.
