---
type: Best-Practice Rule
title: Sourced libraries use `.sh` and are not executable
description: Give a shell file that is only sourced a `.sh` extension and commit it as mode 100644, not 100755; executables take no extension or `.sh`.
tags: [layout, portability]
x-bp-when: sourced
generated: {by: "process:rules-sweep", at: "2026-12-21T10:20:11.556110Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T10:20:11.556110Z", x-bp-against: "google-shellguide gh-pages (c0dac57f2c52); bash 5.3; bash 3.2"}
sources:
  - {id: "google-shellguide", resource: "https://github.com/google/styleguide/blob/c0dac57f2c52b7ddd228d5ffdf4040436f4d8880/shellguide.md"}
---

**What.** A file that is only ever sourced (`. lib.sh` / `source lib.sh`) has a
`.sh` extension and is committed without the executable bit (git mode
`100644`). A file that is run as a command is the executable: it has no
extension when it is put on `PATH`, otherwise `.sh` or no extension.

**Why.** The executable bit tells every reader and every tool that the file is
an entry point. Running a library that way does nothing: its functions are
defined in a child shell that exits, and the command still returns 0, so a
caller that forgot to `source` it gets no error.
Source: https://github.com/google/styleguide/blob/c0dac57f2c52b7ddd228d5ffdf4040436f4d8880/shellguide.md

> Libraries must have a `.sh` extension and should not be executable.

**How.** List the executable shell files, then check that none of them is only
sourced:

```bash
git ls-files -s | awk '$1 == 100755 {print $4}'   # candidates
git grep -nE '^[[:space:]]*(source|\.)[[:space:]]+' -- '*.sh'   # who sources what
chmod -x lib.sh && git update-index --chmod=-x lib.sh
```

Observed on bash 5.3 and 3.2: with `lib.sh` containing only
`greet() { echo "hello $1"; }` and mode 755, `./lib.sh` printed nothing and
exited 0, while `. ./lib.sh; greet a` printed `hello a`.

**When NOT to apply.** A file that is both a library and a script (it guards
its entry point with `[[ ${BASH_SOURCE[0]} == "$0" ]]`) is an executable and
keeps its bit. A Windows-only checkout where the filesystem does not carry the
bit is judged from the git index (`git ls-files -s`), not from the working
tree.
