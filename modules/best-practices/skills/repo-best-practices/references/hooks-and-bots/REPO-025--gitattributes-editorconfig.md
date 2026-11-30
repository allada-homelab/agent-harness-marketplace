---
type: Best-Practice Rule
title: Commit `.gitattributes` and `.editorconfig` for line endings and generated-file diffs
description: Commit `.gitattributes` (`* text=auto eol=lf` and `linguist-generated=true` for lockfiles) and `.editorconfig` for cross-platform line endings and readable diffs.
tags: [formatting, editor-integration]
---

**What.** Commit a `.gitattributes` file that normalizes text files to LF
(`* text=auto eol=lf`), marks lockfiles and generated assets with
`linguist-generated=true`, and pair it with a `.editorconfig` defining
charset, indent style/size, end-of-line, and trailing-whitespace defaults.

**Why.** Without `.gitattributes`, Windows contributors with default
`core.autocrlf=true` commit CRLF into shell scripts, Dockerfiles, and
configs — breaking `#!/usr/bin/env bash` with `bad interpreter: /bin/bash^M`
and producing noisy whole-file diffs. Marking lockfiles
`linguist-generated=true` collapses thousand-line dependency diffs in GitHub
PR reviews and keeps language stats accurate.

**How.** `.gitattributes`:

```gitattributes
* text=auto eol=lf
*.bat text eol=crlf
*.ps1 text eol=crlf

# Collapse lockfile and generated diffs in PRs
uv.lock linguist-generated=true
package-lock.json linguist-generated=true
pnpm-lock.yaml linguist-generated=true
Cargo.lock linguist-generated=true
go.sum linguist-generated=true
```

`.editorconfig`:

```ini
root = true

[*]
charset = utf-8
end_of_line = lf
insert_final_newline = true
trim_trailing_whitespace = true
indent_style = space
indent_size = 2

[*.py]
indent_size = 4

[{*.go,Makefile}]
indent_style = tab

[justfile]
indent_size = 4
```

**When NOT to apply.** Never omit `.gitattributes` on any repository with
shell scripts, container builds, or cross-OS contributors; only omit
lockfile entries that don't exist in your repo or keep a minimal set so the
file stays readable.
