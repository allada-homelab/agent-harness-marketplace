---
type: Best-Practice Rule
title: Format shell with shfmt configured only through .editorconfig and check it in CI with `shfmt -d`
description: Put shfmt settings (2-space, `case_indent`, `binary_next_line`) in `.editorconfig` with a `[[shell]]` section, and run `shfmt -d .` with no printer or parser flags, because any such flag silently drops the EditorConfig.
tags: [shfmt, formatting, ci]
x-bp-requires: shfmt>=3.15
generated: {by: "process:rules-sweep", at: "2026-12-21T10:29:40.645746Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T10:27:13.599497Z", x-bp-against: "shfmt v3.15.0 (967d10da4ad3); shfmt v3.14.1 (image mvdan/shfmt:v3.14.1); Google Shell Style Guide gh-pages (c0dac57f2c52)"}
  - {by: "process:rules-sweep", at: "2026-12-21T10:29:40.645746Z", x-bp-against: "wording only, no behavior change"}
sources:
  - {id: "google-shellguide", resource: "https://github.com/google/styleguide/blob/c0dac57f2c52b7ddd228d5ffdf4040436f4d8880/shellguide.md"}
  - {id: "shfmt-manual", resource: "https://github.com/mvdan/sh/blob/967d10da4ad3279b595dfe8cb514839b2c443314/cmd/shfmt/shfmt.1.scd"}
  - {id: "shfmt-changelog", resource: "https://github.com/mvdan/sh/blob/967d10da4ad3279b595dfe8cb514839b2c443314/CHANGELOG.md"}
---

**What.** shfmt's settings live in the repository's `.editorconfig`, not in
command-line flags: `indent_style = space`, `indent_size = 2`,
`case_indent = true` and `binary_next_line = true` under `[*.sh]`, plus a
`[[shell]]` section so extensionless scripts get the same settings. CI runs
`shfmt -d .` with no printer or parser flag. Adopt it in a dedicated
reformat commit so the style change does not hide in a feature diff. Use the
current key names `case_indent` and `language_dialect`, not the older
`switch_case_indent` and `shell_variant`, and do not use the deprecated
`keep_padding` or `function_next_line`.

**Why.** Google's guide wants two-space indents and no tabs, and shfmt
defaults to tabs:

Source: https://github.com/google/styleguide/blob/c0dac57f2c52b7ddd228d5ffdf4040436f4d8880/shellguide.md

> Indent 2 spaces. No tabs.

shfmt's manual says one flag cancels the EditorConfig, with no warning:

Source: https://github.com/mvdan/sh/blob/967d10da4ad3279b595dfe8cb514839b2c443314/cmd/shfmt/shfmt.1.scd

> If any parser or printer flags are given to the tool, no EditorConfig
> formatting options will be used.

The same manual says `shfmt -i 2 -ci -bn` "closely resemble[s] Google's shell
style", which is what `indent_size = 2`, `case_indent` and `binary_next_line`
spell in EditorConfig.

Observed on `mvdan/shfmt:v3.15.0` with `indent_style = space`,
`indent_size = 2`, `case_indent = true`, `binary_next_line = true` in
`.editorconfig`, and a file with a tab-indented function and a two-space
`case`:

- `shfmt -d .`: exit 1, the diff turns `\techo a` into `  echo a`.
- `shfmt -d -bn .`: exit 1 with a different diff that **reverts to tabs** and
  un-indents the `case` arms. The EditorConfig was ignored without a message,
  so a flag added to "tighten" the check changes what it demands.
- `shfmt -d -i 2 -ci -bn .` (the flags the manual shows as Google-like):
  same result as the EditorConfig run, so flags work, but then they must be
  kept in step with `.editorconfig` for editors that read only that file.
- A `[*.sh]` section alone does not reach extensionless `bin/tool`
  (`#!/bin/bash`): with a two-space file, `shfmt -d .` demanded tabs. With a
  `[[shell]]` section it exited 0. The manual notes `[[shell]]` is "outside
  of the EditorConfig spec and may be changed in the future".
- With `[third/**] ignore = true`: `shfmt -d .` skipped `third/`, but
  `shfmt -d third/x.sh` (an explicit file) still diffed it; adding
  `--apply-ignore` exited 0.
- v3.14.1 silently ignored `case_indent = true` (it wanted `switch_case_indent`);
  v3.15.0 added the key (CHANGELOG, 3.15.0: "accept `case_indent` and
  `language_dialect` as properties"), which is the floor above. v3.15.0 still
  accepted the old spellings; that they are deprecated rests on the manual's
  wording alone.

**How.**

```ini
# .editorconfig
root = true

[*.sh]
indent_style = space
indent_size = 2
case_indent = true
binary_next_line = true

# extensionless scripts with a shell shebang
[[shell]]
indent_style = space
indent_size = 2
case_indent = true
binary_next_line = true
```

```sh
# CI: no printer or parser flags, so .editorconfig applies; exit 1 on any diff
shfmt -d .
```

If a pre-commit hook passes explicit file names and any section sets
`ignore = true`, add `--apply-ignore`.

**When NOT to apply.** A repository that already formats with a fixed set of
flags in a Makefile and has no editors reading `.editorconfig` may keep the
flags; the rule is that settings live in one place, not that it must be the
EditorConfig. A project with a house style other than Google's (tabs, or
four spaces) sets its own values in the same file. Per shfmt's manual,
`-i=0` can be passed to deliberately turn EditorConfig off.
