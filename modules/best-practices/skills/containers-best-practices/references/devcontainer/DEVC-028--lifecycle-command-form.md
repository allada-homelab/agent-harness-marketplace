---
type: Best-Practice Rule
title: "Pick the lifecycle command form deliberately: string = shell, array = argv, object = parallel"
description: "Pick the lifecycle command form deliberately: a string runs in `/bin/sh`, an array is argv with no shell (`&&` and `$VARS` pass literally), an object runs its entries in parallel and all must succeed; `runArgs` is argv too."
tags: [hooks, configuration]
x-bp-when: devcontainer
---

**What.** Every lifecycle command takes three forms, and they run
differently:

- **String** — run in `/bin/sh`. Use it for `&&`, pipes, redirection,
  globs and `$VARS`.
- **Array** — run directly as argv, with no shell. `&&`, quotes and
  `$VARS` in an element reach the program literally.
- **Object** — each entry (a string or an array) runs **in parallel**.
  Every entry must succeed, and the step still blocks the hooks after it.

`runArgs` is argv too: one flag or value per element, no shell quoting.

**Why.** `["uv", "sync", "&&", "pre-commit", "install"]` passes `&&` to
`uv` as an argument and fails. A string that chains independent slow
steps (`uv sync && pnpm install`) wastes create time that the object form
would overlap. Checked with devcontainer CLI 0.89.0: an array
`["echo", "argv-form", "&&", "touch", "/tmp/array-shell"]` printed
`argv-form && touch /tmp/array-shell` and created no file. An object
`postCreateCommand` with a 2-second entry and an instant entry ran both
at once, and `postStartCommand` started only after the slower one ended.

**How.**

```jsonc
{
  // string: shell features
  "onCreateCommand": "[ -f .env ] || cp .env.example .env",
  // array: one program, exact arguments, no shell
  "postAttachCommand": ["git", "status", "--short"],
  // object: independent steps in parallel; all must succeed
  "postCreateCommand": {
    // chained: pre-commit comes from the venv uv sync builds
    "python": "uv sync --frozen && uv run pre-commit install --install-hooks",
    "node": ["pnpm", "install", "--frozen-lockfile"]
  },
  // runArgs: one element per argv word — no quotes around values with spaces
  "runArgs": ["--label", "purpose=dev box"]
}
```

Keep the object entries truly independent. When one step needs
another's output, chain them in one string entry, as `python` does.

Cite: [spec — string vs array lifecycle commands](https://github.com/devcontainers/spec/blob/c95ffeed1d059abfe9ffbe79762dc2fa4e7c2421/docs/specs/devcontainerjson-reference.md?plain=1#L79),
[spec — `runArgs` array formatting](https://github.com/devcontainers/spec/blob/c95ffeed1d059abfe9ffbe79762dc2fa4e7c2421/docs/specs/devcontainerjson-reference.md?plain=1#L114),
[parallel lifecycle script execution](https://github.com/devcontainers/spec/blob/c95ffeed1d059abfe9ffbe79762dc2fa4e7c2421/docs/specs/parallel-lifecycle-script-execution.md?plain=1#L19-L21).

**When NOT to apply.** A single simple command with no shell syntax —
either the string or the array form is fine.
