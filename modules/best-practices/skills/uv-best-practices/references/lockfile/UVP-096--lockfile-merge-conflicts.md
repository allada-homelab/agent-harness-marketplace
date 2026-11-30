---
type: Best-Practice Rule
title: Resolve `uv.lock` merge conflicts by regenerating via `uv lock` and mark it generated in `.gitattributes`
description: Resolve `uv.lock` merge conflicts by regenerating via `uv lock` (never hand-edit conflict markers) and mark `uv.lock linguist-generated=true` in `.gitattributes`.
tags: [lockfile, code-review]
---

**What.** When a git merge or rebase reports conflicts in `uv.lock`,
never resolve the `<<<<<<<` / `=======` / `>>>>>>>` conflict markers by
hand. Resolve `pyproject.toml` first, check out one side of `uv.lock`,
and regenerate it with `uv lock`. Mark `uv.lock` as generated in
`.gitattributes` so code-review UIs collapse it by default.

**Why.** `uv.lock` encodes resolved graph edges, markers, and artifact
hashes (UVP-013). Two concrete failure modes come from treating it like
a hand-merged text file:

1. **Corrupted or inconsistent lockfiles.** Git's line-based 3-way merge
   easily duplicates `[[package]]` tables, leaves mismatched wheel
   hashes, or preserves transitive edges from only one branch. `uv sync`
   then fails to parse the lock or fails `uv lock --check` in CI.
2. **Unreadable PR diffs.** A single dependency bump can rewrite
   hundreds of lines of `uv.lock`. Without `linguist-generated=true`,
   reviewers scroll past pages of lockfile churn and miss actual
   `pyproject.toml` or source changes.

**How.**

```bash
# 1. Resolve any conflicts in pyproject.toml first, then stage it
git add pyproject.toml

# 2. Discard the conflicted uv.lock (pick either side as a starting point)
#    and let uv re-resolve cleanly against the merged pyproject.toml
git checkout --ours uv.lock      # or --theirs; uv preserves unaffected pins where possible
uv lock
uv lock --check

# 3. Stage the regenerated lockfile and continue the merge/rebase
git add uv.lock
```

Add `uv.lock` to `.gitattributes` alongside other generated lockfiles
(see [REPO-025](../../../repo-best-practices/references/hooks-and-bots/REPO-025--gitattributes-editorconfig.md)):

```gitattributes
# .gitattributes
uv.lock linguist-generated=true
```

**When NOT to apply.** Never hand-edit conflict markers in `uv.lock` —
even on a tiny one-line diff, regenerating with `uv lock` guarantees
TOML validity and hash consistency. The `.gitattributes` entry is
optional only on hosts that do not honor Linguist attributes (the
conflict-regeneration workflow still applies).
