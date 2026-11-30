---
type: Best-Practice Rule
title: Check the hook config itself with pre-commit's `meta` hooks
description: "Add pre-commit's built-in `repo: meta` hooks (`check-hooks-apply`, `check-useless-excludes`) so dead hooks and excludes fail."
tags: [linting, dev-environment]
x-bp-when: pre-commit
---

**What.** Add pre-commit's built-in `meta` hooks to
`.pre-commit-config.yaml`. `check-hooks-apply` fails when a configured
hook matches no file in the repository; `check-useless-excludes` fails
when an `exclude` pattern matches no file. They ship with pre-commit
itself (`repo: meta`, no `rev:`), not with `pre-commit-hooks`.

**Why.** A hook whose `files`/`types` filter matches nothing reports
`(no files to check) Skipped` on every run, which looks green. After a
directory rename or dropped language, a check added under
[REPO-001](REPO-001--pre-commit-config-artifact.md) silently stops running. A stale `exclude` is the same
silent drift in reverse.
Source: https://pre-commit.com/#meta-hooks

> pre-commit provides several hooks which are useful for checking the pre-commit configuration itself. These can be enabled using `repo: meta`.

**How.**

```yaml
  # Config drift: fail when a hook or an exclude no longer matches any file.
  - repo: meta
    hooks:
      - id: check-hooks-apply
      - id: check-useless-excludes
```

With a hook scoped to `types: [rust]` in a Python-only repo,
`pre-commit run --all-files` exits 1 with
`rust-only does not apply to this repository`.

**When NOT to apply.** A template repository whose hooks intentionally wait
for files that downstream repos will add later; there `check-hooks-apply`
fails until those files exist. Hooks with `always_run: true` are exempt,
while `stages: [manual]` hooks are checked like any other.
