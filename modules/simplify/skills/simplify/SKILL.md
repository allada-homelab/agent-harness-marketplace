---
name: simplify
description: Review changed code for reuse, simplification, efficiency and altitude (code at the wrong layer) cleanups, then apply the fixes. Scope is the given pull request, branch, files or diff ref; with no argument, the current branch's changes against the default branch plus any uncommitted edits (or uncommitted changes alone on the default branch). Quality only, not a bug hunt. Use before pushing a diff longer than a screen, or when asked to simplify, clean up or tidy a change. A pull request target needs the gh CLI.
user-invocable: true
argument-hint: "[PR number or URL, branch, files, or a diff ref]"
harness: [pi, dsh, hermes]
tags: [refactor, quality, review]
---

# Simplify

**This invocation is the task. Start on step 1 now — do not ask what to do.**

Review a change for code that could be reused, simpler, cheaper or at a better
layer, then apply the fixes — never changing what the code does, never
committing. Target: $ARGUMENTS — when none is given, the current branch's
changes against the default branch plus any uncommitted edits (or uncommitted
changes alone when already on the default branch).

## Agents

One agent ships beside this skill, type `simplify:reviewer`, dispatched once
per lens: `reuse`, `simplification`, `efficiency`, `altitude`.

- **pi and dsh**: the `delegate_agent` tool with `agent_type` set to the type
  above. On pi the tool is inactive until this skill is invoked; if it is
  missing, run `/agents` once.
- **Hermes**: `delegate_task` has no agent types. Put one entry per lens in its
  `tasks` array: `goal` is the brief, `context` is the body of
  `./../../agents/reviewer.md` beside this skill.
- **No delegation tool at all**: run all four lenses yourself, sequentially,
  using the agent's body as your brief — do not skip a lens for lack of
  fan-out, and state plainly in the final report that this ran single-pass
  without parallel agents. The definition is in `./../../agents/reviewer.md`
  beside this skill.

Every child sees none of this conversation: give it the checkout path, the
exact diff command, the changed files, the guideline file paths, its lens, and
any focus or constraint the user stated. Issue the four calls together in one
message so they run in parallel.

## Steps

1. **Resolve the target** and state it in one line. Find the default branch
   with `git symbolic-ref --short refs/remotes/origin/HEAD` (fall back to
   `gh repo view --json defaultBranchRef`, then local `main` or `master` when
   there is no `origin` remote). When an `origin` remote exists, `git fetch`
   what you diff against (if offline, note it and diff against the local ref).
   - A number or a pull request URL is a **pull request**: `gh pr view <pr>
     --json number,headRefName,baseRefName,isCrossRepository`. Its base is
     `origin/<baseRefName>`.
   - An existing path is a **file**: the scope is that file's uncommitted
     changes (`git diff HEAD -- <path>`), or the whole file when it has none.
   - A name `git show-ref` finds under `refs/heads/` or
     `refs/remotes/origin/` is a **branch**, diffed against
     `origin/<default>` (or local `<default>` when there is no `origin`).
   - Anything else `git rev-parse --verify` accepts (a commit, `HEAD~3`, a
     range) is a **diff ref**, reviewed in place with `git diff <ref>`. It
     must be reachable from `HEAD` (`git merge-base --is-ancestor`); if not,
     stop and ask for its branch instead.
   - Remaining text that is none of these is a **focus**: pass it to every
     reviewer.

2. **Pick where to edit**, and run every later command against that path —
   `git -C <path>`, absolute paths for file tools.
   - Files, a diff ref, no argument, or a branch or pull request whose head is
     the current branch: **here**, in place.
   - A branch already checked out in another worktree (`git worktree list
     --porcelain`): **that worktree** — git will not check one branch out
     twice. Say so in the report; it may hold someone's uncommitted work, so
     edit only the lines the findings name.
   - Otherwise create a worktree:
     - When `pr-flow` is on `PATH` and the repo has an `origin` remote, use it
       instead of bare `git worktree add` (which `pr-flow`'s hook blocks): for
       a pull request — or a branch with an open PR found via `gh pr list
       --head <branch> --json number` — run `pr-flow start --pr <number>` from
       the main checkout and use the path it prints. If it is a non-PR branch
       without an existing worktree, ask before switching or creating one.
     - Otherwise (no `pr-flow`, or no `origin` remote) create a worktree at
       `.agents/worktrees/simplify-<branch>` (`/` in the branch name becomes
       `-`). If `git check-ignore -q .agents/worktrees` fails, first add
       `/.agents/worktrees/` to
       `$(git rev-parse --git-common-dir)/info/exclude` so the main checkout
       stays clean. Then, for a branch, `git worktree add <path> <branch>`;
       for a pull request, `git worktree add --detach <path>` and run `gh pr
       checkout <number>` inside it, which also handles a fork's head.

3. **Collect the diff.** Write down the exact command that prints it — `git
   -C <path> diff <merge-base>` for a branch, pull request, or no argument on
   a non-default branch (`git merge-base origin/<base> HEAD`, or local
   `<base>` without `origin`; diffing against the working tree includes both
   committed branch changes and uncommitted edits), `git -C <path> diff HEAD`
   for uncommitted changes on the default branch (falling back to
   `git -C <path> diff HEAD~1` only if the tree is clean on a single-branch
   local repo with no base branch), `git -C <path> diff <ref>` for a diff
   ref — and the changed files it lists. When reviewing the working tree (no
   argument, or a branch checked out here), also run `git -C <path> ls-files
   --others --exclude-standard` and include those untracked new files in the
   changed-files list (since `git diff` omits untracked files). Find the
   guideline files: the root `CLAUDE.md` and `AGENTS.md`, and any in the
   directories the change touches. If both the diff and the untracked-file
   list are empty, say so and stop.

4. **Review.** Dispatch `simplify:reviewer` four times in one message, one
   lens each, with everything the Agents section lists.

5. **Apply.** Reviewers over-report. Handle each finding in turn:
   1. Open `file` and check that the `old` block is in it, character for
      character. If not, skip it as "stale".
   2. Check the `evidence` yourself: open the cited helper, re-run the grep,
      read the loop. If it does not hold, skip it with the reason.
   3. Skip it if it changes behavior, conflicts with a guideline file, or
      requires changes well outside the reviewed diff. Never apply a
      `risk: proposal-only` finding: list it under "Proposals".
   4. Otherwise replace `old` with `new` using the edit tool.
   When two findings point at the same lines or the same mechanism, apply the
   first and skip the other.

   Never `git checkout`, `git restore`, `git stash` or `git reset` a file —
   the scope is usually uncommitted work, and those discard it. To back out an
   edit, reverse it with the edit tool. Never commit or push.

6. **Check.** If the project has a fast check — a lint, a type check, the
   tests next to the edited files — run it in the edit location and read its
   exit code. When it fails because of an edit you made, reverse that edit and
   list the finding as skipped. Do not run a long full suite.

7. **Report**, briefly:
   - the target and where the edits landed (a worktree path, with `pr-flow
     teardown <branch>` or `git worktree remove <path>` for when the user is
     done with it), and a plain note if it ran single-pass without parallel
     agents;
   - one line per applied fix: `file:line` — what was cut or changed;
   - each skipped finding and why;
   - proposals (`risk: proposal-only`), one line each, not applied;
   - the check you ran and its result, or that none exists;
   - anything the reviewers flagged as out of scope (bugs included) in one
     line each, untouched.

   Say plainly if nothing needed changing.
