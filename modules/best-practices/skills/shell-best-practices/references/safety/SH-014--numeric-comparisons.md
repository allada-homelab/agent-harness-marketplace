---
type: Best-Practice Rule
title: "Compare numbers with `(( ))` or `-lt`/`-gt`, never `<` or `>` inside `[[ ]]`"
description: "Compare numbers with `(( a < b ))` or `[[ $a -lt $b ]]`, because `<` and `>` inside `[[ ]]` compare strings and `[[ 10 < 9 ]]` is true."
tags: [arithmetic]
x-bp-when: bash
generated: {by: "process:rules-sweep", at: "2026-12-21T10:22:03.338405Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T10:22:03.338405Z", x-bp-against: "Google Shell Style Guide gh-pages (c0dac57f2c52); ShellCheck 0.12.0 (5e068a5700cf); bash 5.3; bash 4.0; bash 3.2"}
sources:
  - {id: "google-shellguide", resource: "https://github.com/google/styleguide/blob/c0dac57f2c52b7ddd228d5ffdf4040436f4d8880/shellguide.md"}
---

**What.** For a numeric test use `(( a < b ))`, or `-lt`, `-le`, `-gt`, `-ge`, `-eq` with `[[ ]]` or `[ ]`. Never use `<` or `>` inside `[[ ]]` on numbers.

**Why.** Inside `[[ ]]`, `<` and `>` are string operators that sort lexicographically, so a count, size or version check takes the wrong branch with no error. Observed identically on bash 3.2, 4.0 and 5.3: `[[ 10 < 9 ]]` is true, `(( 10 < 9 ))` and `[[ 10 -lt 9 ]]` are false.

Source: https://github.com/google/styleguide/blob/c0dac57f2c52b7ddd228d5ffdf4040436f4d8880/shellguide.md

> However, be careful when using `<` and `>` in `[[ … ]]` which performs a lexicographical comparison. Use `(( … ))` or `-lt` and `-gt` for numerical comparison.

**How.**

```bash
if (( count > limit )); then
  err "too many: ${count}"
fi
[[ ${count} -gt ${limit} ]]   # equivalent
```

ShellCheck `SC2071` reports this at error severity (checked on v0.12.0: `[[ 10 < 9 ]]` and `[[ $a < $b ]]` both give SC2071), so a ShellCheck gate ([SH-031](../tooling/SH-031--shellcheck-in-ci.md)) catches it; the rule still matters for repositories that do not run one.

**When NOT to apply.** `<` and `>` are correct when strings are meant, for example sorting version-free names or dates written as `YYYY-MM-DD`. `(( ))` is bash/ksh/zsh only, so POSIX `sh` scripts use `[ "$a" -lt "$b" ]` ([SH-024](../portability/SH-024--declare-shell-dialect.md)). Operands that may be empty or non-numeric need validation first, because `(( ))` treats an unset name as 0 (observed on bash 5.3) and `[ "$x" -lt 1 ]` with an empty `x` fails with `integer expected` and status 2.
