---
name: pr-flow
description: Use whenever a task will change files in a git repository, or needs a worktree — creating one, setting it up, working in one or removing it. Work happens on a new branch in a worktree, is pushed as a PR, and the PR is watched until green; also for "make a worktree", "watch this PR", "is CI green", "merge when green", "clean up merged worktrees".
user-invocable: true
harness: [claude, pi, dsh]
tags: [git, workflow]
---

# pr-flow

The main checkout of every repo stays on its default branch. Work that changes
files happens on a branch in a worktree, goes up as a PR, and the PR is watched
until green. `pr-flow` is on `PATH` in Claude Code, pi, and dsh. Every
non-refusal run prints a final stdout line `pr-flow: <verb> <verdict>
[<url-or-path>]` (including non-zero verdicts 10–19); a refusal exits 2 with
`pr-flow: <reason>` on stderr. Act on the verdict.

## Procedure

1. **Read first, on main.** Investigation, planning, and questions need no
   branch. The trigger for step 2 is the first edit, not the task start.
2. **Start** — `pr-flow start <slug>` from the main checkout (`<slug>` becomes
   `feat/<slug>`, and `fix-<x>`, `docs-<x>` or `chore-<x>` become `fix/<x>` and so on; `--base
   <branch>` builds off a non-default branch and is remembered for
   `open`/`watch`/`teardown`; a merge into it also needs `--into`). It prints the worktree path under
   `.claude/worktrees/` (use that printed path, never a guessed one) and
   maintains the `.agents/worktrees` symlink. To keep working on an existing
   PR's branch, run `pr-flow start --pr <number>`: the worktree starts at the
   PR head, and `open`/`watch` reuse that PR.
   From here every file operation and command uses that literal absolute path —
   `pr-flow -C <path> <verb>` and `git -C <path>` (never through a shell
   variable, because harnesses reset cwd between calls and guards cannot expand
   `$VAR`). Run each `pr-flow` command bare (`pr-flow -C <path> watch --merge`):
   no `cd <path> &&`, no pipes (`| tail`), no `export` or inline `VAR=value`, so
   permission allow rules match and the verdict exit code is preserved.
   **One step per tool call.** A gate (`pytest`, `just`/`make` test/check/lint,
   `git commit`) and the step that depends on it (`git add`, `git commit`,
   `git push`, `pr-flow open`) are separate calls: run the gate alone, read its
   result, then make the next call. Never join them with `;`, a newline, or
   `||` — the next step runs even when the gate failed, and the policy guard
   blocks the whole call. Prefixing with `cd <path>;` does not make a chain
   safe either; use `git -C <path>` / `pr-flow -C <path>` instead.
   Uncommitted edits to tracked files on main make `start` refuse by default — rerun with
   `--carry` to move all uncommitted work into the worktree, `--carry <path>...` for
   specific paths, or `--leave-dirty` to leave it untouched on main. Untracked files alone
   stay on main with a line that names them. A branch that already has a worktree is
   handed back, brought up to its PR's head or its base; `start` refuses when that
   worktree holds other work: read what it holds, or pick another slug.
   Conflicted paths travel with their conflict markers, to resolve in the
   worktree. If
   worktree creation or setup fails after stashing, `start` restores the carried
   work to main before failing.
3. **Work and commit** in the worktree. Stage only files you changed.
4. **Open** — `pr-flow open [--title <title>] --body-file <path|-> [--draft]
   [--simplify-skipped "<reason>"]`.
   With `git config pr-flow.strictOpen` on, `open` refuses until a new PR's body
   and the `/simplify` pass below are in order; with it off, they are good practice.
   A new PR's body carries a `Verified by:` line naming the command(s) you
   ran and what they returned (`Verified by: pytest -q (84 passed)`), and a
   `Live:` line naming the entry point and scenario you exercised on the real
   path (`Live: curl /v1/chat with a 72k prompt -> coherent reply`) or why not
   (`Live: NOT run — <why>`; `Live: n/a — <why>` for a change with no runtime
   path, such as docs or a wiki capture). A unit test, synthetic input, cached
   state or a subset of consumers is `Verified by:`, not `Live:`. Each may
   also be a `## Verified by` / `## Live` heading with the content under it.
   `open` checks all of this before it pushes and names everything missing in one
   refusal. Before `open` or a `gh pr
   edit` of the body, check each factual claim in the draft file (a number,
   version, setting, what a command showed) against its source, or run a
   verifier agent on the draft; drop or mark as inferred any claim you did not
   confirm. In strict mode it also refuses when over 50 added
   + deleted lines of code have had no /simplify pass: those of the commits after the
   newest one with a `Simplified:` trailer, or of the whole branch without one. Tests,
   stories, prose (`*.md`, `.wiki/`), lockfiles and lines that only moved do not count.
   Run /simplify, apply what it finds, then mark the commit with `git commit --trailer
   'Simplified: <what it cut>'` (or `git commit --amend --no-edit --trailer …`).
   To open anyway, pass `--simplify-skipped "<reason>"`;
   a new PR's body gets a `Simplify skipped: <reason>` line. If the machine has a
   list of private names, `open` refuses to publish one to a public repo and says
   where it is: reword it, and rewrite the commit that holds it. `gh pr edit` and a
   plain `git push` are not checked, so take the same care there. Checks for commits ahead of
   base and refuses an already-merged PR before pushing; creates the PR against the recorded base, or, once that branch
   is gone, against the one its PR merged into (without a merged PR it stops: ask the user where the work belongs), or
   reuses an open PR, or opens a fresh one if closed, and prints the URL. In a fork clone it
   owner-qualifies the head. Repeat the URL in every message that mentions the
   PR.
   **What the PR still needs from its owner** goes in the body, each alone on its line:
   `Asks: <question>` (answered before it lands), `After: octocat/hello#7` (lands after
   that PR; with ` live` behind it: once that one runs), `Then: <command or step>` (to do
   after the merge). Anything else that must come first is an `Asks:`. Tick a line off once
   it is settled: `- [x] Asks: …`. The software-factory plugin reads these lines, `pr-flow
   watch --merge` does not: read them yourself before you merge.
   **Images and video in a PR body or comment:** `open` has no attach option;
   after it, run `gh pr edit <n> --body-file <file> --attach <image>
   --attach <video.webm>` (or `gh pr comment <n> --attach …`; `gh` 2.107.0).
   `gh` uploads each file as a `user-attachments` asset. An image link in the
   body file to an attached path, relative to the body file's folder, is
   rewritten to the asset URL. Every other attached file is appended to the end
   of the body, and that includes a video named on a bare line: a line holding
   only the video's relative path is not rewritten. So for a video, attach it, read the body back, move
   the appended URL to its place and run `gh pr edit --body-file` again. A
   `user-attachments` URL renders as a video player only alone in its own
   paragraph, with a blank line above and below; directly under a label line
   it renders as a plain link. Without a body flag the current body is kept and
   the files are appended. `#alt text` after a path sets an image's alt text; a
   video takes none. A ~5 MB `.webm` plays. Never push an image branch or
   commit media to hold them. To check an upload, count the `<img`/`<video`
   tags with `private-user-images` URLs in
   `gh api -H "Accept: application/vnd.github.html+json" repos/<owner>/<repo>/pulls/<n> -q .body_html`;
   a token request to the `user-attachments` URL gets a sign-in page.
   **Other PRs and tickets in a PR body:** every mention of another PR, an
   issue or a ticket is a hyperlink. Write a PR as its full URL or as
   `[#<n>](<pr-url>)`: a bare `#<n>` autolinks only inside the same repo, while
   `<owner>/<repo>#<n>` autolinks across repos. Write a ticket (Linear, Jira,
   …) as a markdown link to its URL. Exception: when the repo's PR template or
   tracker integration needs a bare key on a magic-word line (Linear's
   `Fixes TEAM-123`, which Linear Release misses once it is linked), keep that
   line bare as the template says and add a separate link line right under it.
   **Changing an open PR's text:** run `open` again with `--title` or `--body-file`;
   it pushes and replaces them under the same checks. If somebody edited the body on
   GitHub (an attached video counts), it refuses once and saves their version: put
   what must stay into your file, then run it again.
   **What still blocks a PR** (and its stack, in merge order): `pr-flow status
   [<number|url>...]`, one read, instead of `gh pr view --json`. On the main branch
   it covers the user's open PRs in the repo.
5. **Watch** — `pr-flow watch`, after every push, before reporting it: a push
   alone is not a result, and `watch` confirms the PR head matches the commit
   you pushed. GitHub tells it when CI ends, so never poll beside it. Run `watch` from outside the worktree (using `-C <worktree>`):
   a merge tears the worktree down, except when your shell's cwd is inside
   it — then it is kept and the teardown command is printed. `pr-flow watch <number|url>` watches a PR by
   number or URL instead of the checked-out branch's. A draft PR is watched
   with `pr-flow watch --draft`: CI is reported, but it never ends `green`
   and never merges. Verdicts:
   - `green` (0): report the URL; stop unless merge was authorized. A
     behind-the-base hint means sync as for `conflict` if branch protection
     requires up-to-date branches.
   - `merged` (0): already merged and torn down. After `--merge` the output names the
     commit it became, which GitHub found on the target branch. Without it, the output names
     the branch the PR merged into: if that is not the repo's default one, say so, because
     the default branch may not have the change yet.
   - `checks-failed` (10): every failed check is named (the others get 3 minutes to
     finish) with its log. For one that `also fails on <base>`, compare the two
     logs: the same failure is not this PR's, so say so instead of changing the PR. Else fix in the worktree, commit, push, watch again.
     A check that GitHub itself failed (an API rate limit, an outage) is rerun
     once by `watch` when nothing else failed; a failing test never is, so find its
     cause and do not rerun it.
   - `conflict` (11): the PR conflicts with its base, the repo merges by rebase only and
     GitHub cannot rebase the branch, or the base branch takes no merge method that the
     repo allows. Run the `pr-flow sync` command the output names, then resolve
     what it stops at; when it names none, report what it says and stop. When it asks where a
     commit belongs and this task does not tell you, ask the user. `sync` merges the base in
     and pushes. With `--rebase` it rebases the branch and the user's PRs stacked above it, and force-pushes them with a
     lease and a backup: only after the user's go to a rebase, which covers the whole
     stack. Never force-push by hand, except to finish a rebase `sync` stopped in.
   - `review` (12): unresolved review threads, changes requested, or
     branch-protection block. Address threads (bots included) or the blocking
     condition, push, reply, watch again. `pr-flow threads` lists them with their
     ids; answer with `--reply <id> --body-file <path>` and close with `--resolve
     <id>`. Close a thread only when its point is dealt with, and answer on someone
     else's PR only when the user said so.
   - `ci-green-awaiting-review` (16): every automated check passed and only a
     person's step is left — a required review, an approval check
     (`ownership`, Chromatic's `UI Review`/`UI Tests`), or a draft still to be
     marked ready. Not a fix and not merge-ready: report what it waits on and stop.
     When the user already said to merge it once approved, run `pr-flow watch --merge
     --await-approval` in the background instead: it waits up to 24 hours for a
     person's approval, then merges.
   - `closed` (13): stop and report.
   - `timeout` (14): nothing finished within the hour, or GitHub kept the
     head's mergeability `UNKNOWN`; watch again.
   - `attempts-exhausted` (15): five fix rounds used and the next verdict is
     still fix-class. Stop and report what is still red — the user decides.
   - `other-base` (17): `--merge` merged nothing, because the PR targets another branch
     than the repo's default one. If that is another PR's branch, merge that PR first,
     then retarget this one with the command in the output. Add `--into <branch>` only
     when the user means the change to go there.
   - `not-landed` (18): GitHub calls the PR merged, but the target branch does not have its
     commit, or GitHub did not say. Never report it as merged: the worktree is kept, and
     the output says whether to run it again or how to bring the change over.
   - `brings-others` (19): `--merge` merged nothing, because this PR's branch holds the
     newest commit of other open PRs, so their change would land with it. The output lists
     them. Add `--with <number>...` with the ones that the user's go covers; for the others
     ask, or merge them first.
   `green` needs every check finished: the newest run of each check counts (a
   cancelled or failed run that a newer run replaced does not), a workflow run
   that has not ended and a check the base branch requires count as
   pending until they report (one that waits for a maintainer's approval, named in
   `not finished: … (action_required, …)`, is a person's step: report it, also
   after a `timeout`), a run that
   was cancelled or failed counts as failed even if the PR lists no job of it, and a draft, a
   conflict (`DIRTY`) or `UNKNOWN` mergeability is never green.
   When the go was for one commit (a reviewed or approved one), add `--head <sha>`, the
   whole id. The go still holds once only the base was merged in or the same change was
   rebased, as `sync` does. After any other change, the watch ends unmerged (exit 2): ask
   again. That includes a stacked PR that would now also bring in something of the PR below
   it. Only the files are compared: a commit that was pushed and then reverted does not end
   the go, and both land.
   `--merge` binds to the exact green commit (`--match-head-commit`) and refuses
   (exit 2) if the head moved. A PR GitHub holds in a merge queue (or for
   auto-merge) after the merge call is waited on within `--timeout`. A `green` reached only because a wait timed out
   (no check ever reported) still exits 0 with `watch green`, but `--merge` does
   not merge it and says so: run it again once checks report; with no CI for the change, the merge is the user's by hand.
6. **Merge only when told.** Use `pr-flow watch --merge` only when the user
   explicitly authorized merging this task ahead of time; silence means no. When you ask,
   name the other open PRs that a `green` lists as landing too. For
   a standing approval on specific paths (e.g. wiki-only PRs), use repeatable
   `pr-flow watch --merge-if-only <prefix>` (matches an exact file or directory
   prefix); any changed file outside those prefixes leaves the PR `green` and
   unmerged. So does a repo that deploys on merge: one carrying
   `.agents/deploys-on-merge` (first line: what a merge deploys) at
   `origin/<base>` or the PR head. A standing approval never covers a deploy;
   report the green PR and merge with `--merge` only on the user's explicit go. Either flag marks a draft ready first (`--merge-if-only` only
   when every path is covered). Put a wiki capture in its own PR: `open`
   warns when a PR changes `.wiki/` beside other files.
7. **Teardown & GC** — `pr-flow teardown [branch]` (from outside the worktree: a shell inside it is
   refused, exit 2, with the `cd <main> && pr-flow teardown <branch>` to run;
   name `<branch>` or the start slug from main) removes the worktree and deletes the branch
   locally **and on origin** once merged (ancestor of `origin/<base>` or a
   `MERGED` PR whose head matches the local branch). A never-pushed branch whose
   only commits origin lacks are clean local merges (an e2e branch with the base
   merged in) is removed too. If `devc` is on `PATH`,
   teardown best-effort runs `devc down` first (translating to the host path via
   `LOCAL_WORKSPACE_FOLDER` inside dev containers), then stops each process still running
   from the worktree that its launching shell left behind (parent pid 1), so a background
   dev server or watcher does not outlive it. It refuses while a running container
   mounts the worktree: stop that container only if you started it, else leave both.
   Unmerged or uncommitted work (a closed PR, an abandoned try) goes only when the user
   said to throw that work away: `pr-flow teardown <branch> --discard`, which keeps a
   backup for 30 days and prints how to bring it back. `pr-flow gc` sweeps all
   merged worktrees (`pr-flow gc --dry-run` previews without changing anything).

## Editing on main anyway

Allowed only when the user says so for that task, or for untracked local files
that never go through a PR. A PostToolUse hint reminds you to run `pr-flow
start --carry`; a PreToolUse guard **blocks** mutating git commands on a
protected main checkout (`fetch`, `pull --ff-only`, and read-only commands are
allowed). In a repo without an `origin` remote this guard is off, since pr-flow
works only with `origin`: commit there directly, and make
worktrees with `git worktree add`. `git stash` stays blocked there.
Only the user opts a repo out with
`git config pr-flow.allowMainCheckout true`.

## Worktree rules & traps

- Make worktrees only with `pr-flow start` (`git worktree add` is blocked where there is an `origin`) and
  remove them only with `pr-flow teardown` / `pr-flow gc` (never `rm -rf`,
  `git worktree remove --force`, or `git worktree prune` without `-n`, which
  drops metadata for worktrees visible only on another side such as a dev
  container).
- Never copy, clone, or symlink tool-built environments (`.venv`, `.direnv/`,
  `.tox`/`.nox`, CMake build dirs) into a worktree — they embed absolute paths
  into the main checkout. `start` refuses `.worktreeinclude` entries containing
  a `pyvenv.cfg`; let the worktree build its own (e.g. `uv run`).
- Seed only gitignored config files needed to run (`.env`, local config) via
  `.worktreeinclude`; run any repo bootstrap (`direnv allow`, setup script)
  inside the new worktree.
- Worktrees share ports, local databases, and containers with main, and by
  default have no gitignored `.env` unless `.worktreeinclude` seeds one. Never
  render or restart long-running services from a worktree — deploy from main
  after merge.
- Worktrees share one git stash stack, so mutating `git stash` commands are
  blocked everywhere (`list`, `show`, `create`, and `apply <sha>` are allowed).
  Set work aside with a WIP commit (`git add -A && git commit -m wip`); `git
  stash create`/`apply <sha>` do not set the working tree aside.
- Use readable slugs, not UUIDs, in branch/directory names (UUID-shaped paths
  trip secret scanners), and never switch the main checkout to another branch to
  test a change.
