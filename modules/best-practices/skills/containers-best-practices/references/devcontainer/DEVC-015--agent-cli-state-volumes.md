---
type: Best-Practice Rule
title: Persist agentic CLI tool state in named volumes, not bind mounts
description: Persist agentic CLI tool state (the home-directory `.claude`, `.codex`, `.config/gh` dirs, etc.) in per-worktree named volumes. Don't bind-mount these from the host — leaks tokens and conversation history both directions. Don't omit the mount — every rebuild wipes login state.
tags: [volumes, secrets]
x-bp-when: devcontainer
---

**What.** Modern coding-agent and CLI-tool state (`~/.claude` for Claude
Code, `~/.codex` for Codex CLI, `~/.config/gh` for GitHub CLI, `~/.aider`,
`~/.cursor-server`, etc.) should live in **per-worktree named volumes**
inside the dev container — not bind-mounted from the host, and not lost
on every rebuild.

**Why.** Three things go wrong with the obvious approaches:

1. **Bind-mount from host (`source=${localEnv:HOME}/.claude,target=/home/vscode/.claude,type=bind`).**
   Leaks every session transcript, conversation, and auth token between
   host and container. Tokens granted on the host now exist inside any
   container. Tokens granted in the container leak to the host. And
   Claude Code's `~/.claude/projects/` directory contains every prompt
   and response — sometimes hundreds of MB — that you probably don't
   want shared across environments.
2. **No mount at all.** Every dev container rebuild loses login state,
   conversation history, and configuration. You log back in, lose
   in-flight work, repeat.
3. **Bind-mount the workspace + let the agent put state in `./.cache/`.**
   The state ends up in your git working tree, accidentally committed,
   or excluded via `.gitignore` but still consuming workspace disk.

The right pattern: **per-tool named volumes, per-worktree** (combine
with the DEVC-013 two-tier naming). State persists across rebuilds,
stays isolated from the host, and survives `git worktree` work without
leaking between branches.

**How.**

```jsonc
{
  "image": "mcr.microsoft.com/devcontainers/python:3-3.12-trixie",
  "remoteUser": "vscode",
  "mounts": [
    // Agentic CLIs — per-worktree named volumes
    "source=myrepo-claude-${devcontainerId},target=/home/vscode/.claude,type=volume",
    "source=myrepo-codex-${devcontainerId},target=/home/vscode/.codex,type=volume",
    "source=myrepo-aider-${devcontainerId},target=/home/vscode/.aider,type=volume",

    // GitHub CLI — auth token + config
    "source=myrepo-gh-${devcontainerId},target=/home/vscode/.config/gh,type=volume",

    // Shell history — useful but private
    "source=myrepo-commandhistory-${devcontainerId},target=/commandhistory,type=volume"
  ],

  // Targets that don't exist in the image mount root-owned; chown to the non-root user on create
  "onCreateCommand": "sudo mkdir -p /home/vscode/.claude /home/vscode/.codex /home/vscode/.aider /home/vscode/.config/gh /commandhistory && sudo chown -R vscode:vscode /home/vscode/.claude /home/vscode/.codex /home/vscode/.aider /home/vscode/.config /commandhistory"
}
```

For Bash history specifically, append a snippet to the user's profile
that points `HISTFILE` at the volume mount:

```jsonc
"postCreateCommand": "echo 'export HISTFILE=/commandhistory/.bash_history' >> ~/.bashrc"
```

**Decision tree for each piece of CLI tool state:**

| What | Where it should live | Why |
|---|---|---|
| Auth tokens (Claude, Codex, gh) | Per-worktree named volume | Don't leak host ↔ container; don't lose on rebuild |
| Conversation / session transcripts | Per-worktree named volume | Per-worktree isolation; don't mix work across branches |
| Shell history | Per-worktree named volume | Private to dev container; survives rebuilds |
| Tool config files (`~/.claude/settings.json`) | Per-worktree named volume *or* committed to repo as `.claude/` | If team-wide, commit it; if personal, volume |
| Project-specific state (`./.claude/`, `./.cursor/`) | Repo (gitignored if personal) | Stays with the project |
| Repo-level CLAUDE.md, AGENTS.md | **Committed to repo** | Shared knowledge for everyone |

**When NOT to apply.** Single-shot ephemeral containers where state
should explicitly *not* persist (CI builds, throwaway test runs).
Single-developer single-worktree setups where you don't need the
isolation — in that case, named volumes without `${devcontainerId}`
work fine.
