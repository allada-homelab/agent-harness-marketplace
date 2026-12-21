---
type: Best-Practice Rule
title: Double-quote variable expansions and command substitutions
description: "Double-quote every `$var`, `${arr[@]}` and `$(cmd)` so the value is not word-split or glob-expanded; leave unquoted only a deliberate split (with a comment), `$?`/`$#`/`$$`/`$!`, and arithmetic."
tags: [quoting, shellcheck]
generated: {by: "process:rules-sweep", at: "2026-12-21T10:20:44.030066Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T10:20:44.030066Z", x-bp-against: "google-shellguide gh-pages (c0dac57f2c52); shellcheck v0.12.0 (5e068a5700cf); shellcheck-wiki master (b71ce56d22d0); bash 5.3; bash 3.2"}
sources:
  - {id: "google-shellguide", resource: "https://github.com/google/styleguide/blob/c0dac57f2c52b7ddd228d5ffdf4040436f4d8880/shellguide.md"}
  - {id: "shellcheck-analytics", resource: "https://github.com/koalaman/shellcheck/blob/5e068a5700cfc7e21db525029ec393626d36fbd4/src/ShellCheck/Analytics.hs"}
---

**What.** Put double quotes around every variable expansion and command substitution: `"$var"`, `"${arr[@]}"`, `"$(cmd)"`. Leave one unquoted only when you want it split or globbed (say so in a comment), when it is a shell-internal integer (`$?`, `$#`, `$$`, `$!`), or inside an arithmetic context.

**Why.** An unquoted expansion is split on `IFS` and each piece is glob-expanded, so a value with spaces becomes several arguments, a `*` becomes a file list, and an empty value vanishes. The style guide and ShellCheck say the same:

Source: https://github.com/google/styleguide/blob/c0dac57f2c52b7ddd228d5ffdf4040436f4d8880/shellguide.md
> Always quote strings containing variables, command substitutions, spaces or shell meta characters, unless careful unquoted expansion is required or it's a shell-internal integer

Source: https://github.com/koalaman/shellcheck/blob/5e068a5700cfc7e21db525029ec393626d36fbd4/src/ShellCheck/Analytics.hs
> Double quote to prevent globbing and word splitting.

Observed on bash 5.3 and 3.2 with `f='a  x*'` in a directory holding `x1` and `x2`: `p $f` received three arguments, `<a> <x1> <x2>`, while `p "$f"` received one, `<a  x*>`. The same split happens with `x=$(printf 'a  b')`. ShellCheck 0.12.0 reports the check as `SC2086` at **info** severity, so a gate run with `-S warning` prints no `SC2086` at all (observed: 0 matches); gate on it deliberately rather than assuming the default run catches it.

**How.**

```bash
rm -- "$file"
cp "${files[@]}" "$dest"
version="$(git describe --tags)"
printf '%s\n' "$version"
(( count + 1 > max ))   # arithmetic: no quotes needed
```

Quote the whole word, not just the variable inside it: `"$dir/$name"`, not `"$dir"/"$name"` mixed with unquoted parts. For an argument list, see [SH-011](SH-011--arrays-for-argument-lists.md); for forwarding the script's own arguments, [SH-009](SH-009--forward-args-with-quoted-at.md).

**When NOT to apply.** Deliberate splitting: a variable that holds a space-separated word list you control (`for w in $WORDS`) may stay unquoted, with a comment and a `# shellcheck disable=SC2086` directive. The right-hand side of `=~` in `[[ ]]` often wants the unquoted form too. The integer specials `$?`, `$#`, `$$`, `$!` and expansions inside `(( ))` or `$(( ))` need no quotes.
