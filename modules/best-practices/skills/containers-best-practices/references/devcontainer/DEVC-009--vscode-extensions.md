---
type: Best-Practice Rule
title: Declare required VS Code extensions and settings
description: Declare required `customizations.vscode.extensions` and settings the project assumes.
tags: [editor-integration, configuration]
x-bp-when: devcontainer
---

**What.** Include `customizations.vscode.extensions` and `settings` for
anything the project assumes (linters, language servers, formatters,
project-specific settings like `python.defaultInterpreterPath`).

**Why.** A teammate opens the dev container and the Python language server
isn't installed, ruff isn't running, and they get confused why CI fails on
formatting their PR. Declaring extensions ensures the *editor* state
matches the *container* state.

**How.**

```jsonc
{
  "customizations": {
    "vscode": {
      "extensions": [
        "charliermarsh.ruff",
        "ms-python.python",
        "ms-python.vscode-pylance",
        "tamasfe.even-better-toml"
      ],
      "settings": {
        "python.defaultInterpreterPath": "/app/.venv/bin/python",
        "[python]": {
          "editor.defaultFormatter": "charliermarsh.ruff",
          "editor.formatOnSave": true
        }
      }
    }
  }
}
```

Pin extension versions only if you've hit a specific issue; usually
unpinned is fine since extensions are user-installed each time.

**When NOT to apply.** Editor-agnostic dev containers (used via JetBrains
Gateway, plain SSH). Then the extensions block is harmless but unused.
