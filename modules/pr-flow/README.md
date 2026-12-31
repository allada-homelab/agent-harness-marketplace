# pr-flow

Branch + worktree → PR → watch until green → (merge when told) → teardown.

One skill (`skills/pr-flow/SKILL.md`), one script (`skills/pr-flow/pr-flow.py`) exposed via
`bin/pr-flow`, and one hook (`hooks/protected-branch.py`) registered for both `PreToolUse`
and `PostToolUse`. Claude Code and pi both add `bin/` to the Bash `PATH` while the
module is enabled, so agents invoke `pr-flow` directly.

## Commands

Global option: `-C <path>` (before the verb, like `git -C`) runs any verb as if started in
`<path>`, so an agent can run `pr-flow -C <worktree> watch --merge` bare without a
`cd … &&` prefix that a permission allow rule would not match.

- `pr-flow start (<slug> [--base <branch>] | --pr <number|url>) [--carry [<path>...] | --leave-dirty]`
- `pr-flow open [--title <title>] --body-file <path|-> [--draft] [--simplify-skipped <reason>]`
- `pr-flow watch [<number|url>] [--merge [--head <sha>] | --merge-if-only <prefix>... | --draft] [--into <branch>] [--with <number|url>...] [--await-approval]`
- `pr-flow sync [<branch>] [--rebase]`
- `pr-flow status [<number|url>...]`
- `pr-flow threads [<number|url>] [--reply <id> --body-file <path|->] [--resolve <id>...]`
- `pr-flow teardown [branch | slug]`, `pr-flow teardown <branch | slug> --discard`
- `pr-flow gc [--dry-run]`

Exit codes: `0` green/merged/ok · `10` checks-failed · `11` conflict · `12` review ·
`13` closed · `14` timeout · `15` attempts-exhausted · `16` ci-green-awaiting-review ·
`17` other-base · `18` not-landed · `19` brings-others · `2` refusal.

Every non-refusal verdict prints `pr-flow: <verb> <verdict> [<url-or-path>]` as its final
stdout line; refusals print `pr-flow: <reason>` to stderr and exit 2.

## Start & worktree setup

`start` holds an exclusive lock on `<git-common-dir>/pr-flow-start.lock` for its whole run,
so parallel starts in one repo queue instead of failing on git's no-retry locks
(`.git/config`, and the commit-graph a fetch writes under `fetch.writeCommitGraph`).

- Refuses protected branch names (`main`, `master`, `dev`, `develop`, `production`, `release`, and
  the repo's default branch, `origin/HEAD`, whatever it is called — here and in every verb and the
  hook), a local branch that already exists without a worktree, or
  a worktree path collision with another branch.
- Untracked Finder `.DS_Store` files never count as uncommitted work (here and in
  `teardown`'s dirty-worktree check), and `--carry` leaves them on main.
- `<slug>` becomes `feat/<slug>`; one that starts with `fix-`, `docs-`, `chore-`, `refactor-`,
  `test-`, `perf-`, `ci-` or `build-` becomes that kind of branch (`fix-login` is `fix/login`).
- A branch that already has a worktree: `start` hands it back, moved up to `origin/<base>` (or, with
  `--pr`, to the PR's head). It refuses when the worktree has commits or edits of its own, and with
  `--pr` only when it is also behind the PR's head. It also refuses a `--base` other than the
  recorded one, and `--carry`.
- **A worktree made on the other side of a dev container** (inside it, or on its host): git keeps the path that the
  clone has there, so here it lists the worktree as prunable although the folder is in use. `start`, `sync`,
  `teardown` and `gc` look for the folder in the clone and around the folder they run in, recognize it by its `.git`
  file, name both paths and leave it alone: run the command on the side that made it. When that side is gone for good (a
  removed container), or the clone was moved, the message has the `git worktree repair` to run first. Where a folder may
  not be read, they say that they cannot tell and leave the worktree alone too. A command run in such a folder names both
  paths as well, and `watch` and `open` on main list a command only for the worktrees they can reach, then name the others.
- **In a container that has one worktree and the clone's `.git`, but nothing else of the clone**, this holds only when the
  command runs inside that worktree, and the container has it at another path than the host. Otherwise `gc` and `teardown`
  there still take worktrees in use for deleted, and drop git's record and the branch (the files stay): run both on the host.
- Refuses when tracked files on main have uncommitted edits — pass `--carry` to move all uncommitted
  changes into the new worktree, `--carry <path>...` for specific paths, or `--leave-dirty`
  to branch anyway and leave them untouched on main. If creating or seeding the worktree
  fails after stashing, `start` restores the carried work to main before failing.
  Untracked files alone do not block: they stay on main, and `start` names them.
  Conflicted (unmerged) paths, which `git stash` refuses, are staged with their conflict
  markers and carried for resolution in the worktree; `--carry <path>...` that leaves one
  out is refused with the command that carries it too.
- `--pr <n>` adopts an open, same-repo PR's branch: the worktree starts at `origin/<head>`
  and records the PR's base, so `open` and `watch` reuse the PR.
- Copies gitignored files matched by `.worktreeinclude` (refusing paths outside the repo or
  virtualenvs with `pyvenv.cfg`, preserving symlinks inside matched directories).
- Records `--base` in `branch.<name>.pr-flow-base` so `open`, `watch`, and `teardown` stay
  consistent on non-default bases. Once that branch is gone from origin, `open` and `sync` take the one that the
  branch's own open PR targets, or else the one that the merged PR of the gone branch went into, and say so. Without
  such a PR it may have been thrown away, so they stop and name the command that sets the base.
- When the repo's own `post-checkout` hook fails, `start` says so and goes on: git has made the worktree by then.
- Every fetch uses an explicit `+refs/heads/<b>:refs/remotes/origin/<b>` refspec so
  single-branch clones still populate tracking refs.

## Open, watching & merging

`open` checks everything before it pushes and names all that is missing in one refusal.

For a branch whose PR is open already, `open` pushes, and `--title` and `--body-file` replace the PR's
title and body under the same checks (without them its text is left alone). When the body on GitHub is not
the one `open` wrote last, somebody edited it: `open` saves it to a file, names the file and refuses once,
so the next run replaces a text that was looked at.

**Strict mode** is off by default. `git config --global pr-flow.strictOpen true` turns it on for
every repo (without `--global`, for one). `open` then also asks for:

- a `Verified by:` line in a new PR's body (`--body-file <path>`, or `-` for stdin) naming the
  commands run, and a `Live:` line naming the entry point and scenario exercised on the real path
  (or `Live: NOT run — <why>` / `Live: n/a — <why>`), each as a `<label>:` line or a `## <label>`
  heading with content under it. `open` without `--body-file` leaves an open PR's body alone and skips this check.
- a `/simplify` pass over more than 50 added + deleted lines of code, marked by a `Simplified:`
  trailer (`git commit --trailer 'Simplified: <what /simplify cut>'`). Only the commits after the
  newest one with that trailer count, and merges of the base do not. Tests, stories, prose (`*.md`,
  `.wiki/`), lockfiles and lines that only moved are left out. `--simplify-skipped <reason>` opens
  anyway and adds `Simplify skipped: <reason>` to a new PR's body.

A GitHub 5xx while creating the PR is retried three times, after a look for a PR it made all the same.
It also refuses detached `HEAD`, protected branches, branches with no commits ahead of their
base, and branches whose PR is already `MERGED` (checked before pushing); run on main, it names
`pr-flow -C <worktree> open` for each worktree. It warns when the PR changes `.wiki/` beside
other files (a wiki capture goes in its own PR). From a fork clone it owner-qualifies `--head`.

**Private names.** When `~/.config/pr-flow/private-words` exists (`$XDG_CONFIG_HOME` is honored),
`open` refuses, before pushing to a public repo, if a listed name appears in the branch name, a
commit message, a line or file any of the branch's commits adds, or the PR title or body. The list
has one name per line, `#` starts a comment, and a name matches whole and in any case. The refusal
gives the place and the list's line number, not the name. Keep the list out of public repos.
Only `open` checks, so it misses `gh pr edit`, comments, a plain `git push` (including later pushes
to an open PR), and text typed while resolving a merge.

`watch` waits for a terminal verdict, for the checked-out branch's PR or the one named by
number or URL (`pr-flow watch 42`). On main without a PR named, it refuses and names
`pr-flow -C <worktree> watch` for each worktree.

- **Events**: `watch` reads the PR when `gh event listen` attaches, reconnects or reports an event (a check
  suite ended, a push, a conflict, a merge), never taking an event for a verdict. In between it reads every
  three minutes while check runs are running. What sends no event is read every 15 to 60 seconds: commit
  statuses, GitHub's default CodeQL setup, required checks not reported yet, `UNKNOWN` mergeability, the wait
  after a failure. So is everything while there are no events: an older `gh`, an account with 100 subscriptions,
  GitHub Enterprise (the output says so once), or a lost connection. A subscription lives 24 hours and `gh` leaves it
  behind however its listener ends, so a watch that finds the PR merged or closed deletes those that watches
  made for it. A failed job sends its event only when its whole workflow run has ended, so its failure can be noticed
  three minutes late.
- **Green means all done**: only the newest run of each workflow job counts (an older run
  that was cancelled, failed and re-run, or triggered twice says nothing about the head); a
  workflow run counts too when the PR lists none of its jobs: it is pending while it waits for its
  concurrency group, as after a second push, or for a maintainer's approval, and `checks-failed` if it
  was cancelled before it had a job, or GitHub could start none of the `pull_request` workflows (`BuildFailed`);
  while the runs of a PR with checks cannot be read, `watch` waits; a check the base branch requires (classic protection or a
  ruleset) is pending until it reports (a private repo on GitHub Free answers the rulesets endpoint 403 and has none); `mergeStateStatus: DIRTY` is a conflict; `UNKNOWN` mergeability is re-polled at
  most ten times (capped at `--no-checks-poll`) and then ends `timeout`, never green.
- **Failures**: once a check fails, the others get three minutes to finish, so one `checks-failed`
  names every failure. It says which of them also fail on the base branch's last commits. When every
  error line in the log of every failed job is GitHub's own (an API rate limit, a runner shut down, a
  5xx on fetch), `watch` reruns those runs once: 20 minutes after a rate limit, 1 minute after an
  outage. One failed job with any other error, such as a failing test or a gate job that reports the
  others, means no rerun; the output then gives the command to run by hand.
- **Human gates**: once every automated check passed, a pending `ownership`, `UI Review` or
  `UI Tests` (Chromatic) status, or a required review on a `BLOCKED` PR, ends
  `ci-green-awaiting-review` (16) instead of waiting out the timeout. `--merge` does not
  merge it.
- **Waiting for approval**: `--merge --await-approval` keeps watching once CI is green and merges when a person
  has approved, whether or not the repo requires it (a bot's approval does not count). In a repo that requires
  none, the approval must be of the PR's newest commit; where reviews are required, the repo's own rule says
  whether a push voids an approval. A failed check, a conflict or a requested change still ends it. The timeout is
  24 hours unless `--timeout` is given, and then it ends `ci-green-awaiting-review`.
- **Drafts**: `--draft` watches a draft PR's CI and reports failures as usual, but a green
  ends `ci-green-awaiting-review`, so it never merges (it excludes `--merge`). Under `--merge`,
  or `--merge-if-only` when every changed path is covered, a draft is marked ready
  (`gh pr ready`) and re-polled; otherwise a draft whose CI is green ends
  `ci-green-awaiting-review` too, since marking it ready is a person's step and not a fix round.

- **Stale-head protection**: every poll queries `git ls-remote origin refs/heads/<branch>`
  and refuses to classify a snapshot whose `headRefOid` lags the pushed commit (bounded by
  `--no-checks-grace`, after which it classifies unverified and `--merge` refuses).
- **Empty `statusCheckRollup`**: once `--no-runs-confirm` (default 20s) has elapsed, `watch`
  queries `actions/runs?head_sha=` for a `CLEAN` PR — zero runs means no CI applies (verified
  green, `--merge` allowed) only when the base requires no check and no workflow runs on this
  head: a `pull_request`, `pull_request_target` or `push` trigger whose `branches`/`paths`
  filters (and their `-ignore` forms) admit the branch and the files the PR changes. Otherwise
  zero runs means the run has not registered yet, so it waits out `--no-checks-grace`
  (default 300s) and treats the result as unverified; a run that exists by then it waits
  for. Empty-rollup and stale-head sleeps are capped at
  `--no-checks-poll` (default 15s).
- **Review verdict**: reports unresolved review threads and `CHANGES_REQUESTED`,
  and `mergeStateStatus: BLOCKED` by branch protection when no required review explains it.
- **Merging**: `--merge` binds to the green commit (`gh pr merge --match-head-commit`),
  chooses a method that both the repo and the base branch allow (merge commit, else rebase, else squash; see the next two
  points), tries again when another PR merged in the same moment ("Base branch was modified"), and tolerates
  post-merge read-after-write lag (five reads, two seconds apart). A PR still `OPEN` after those
  that GitHub holds in a merge queue (`isInMergeQueue`) or for auto-merge (`autoMergeRequest`) is
  waited on every 15s for what is left of `--timeout`; `UNMERGEABLE` in the queue fails, and running
  out of time exits `timeout` with the worktree kept. `--merge-if-only <prefix>`
  (repeatable) merges only when `git diff origin/<base>...<green head>` lists nothing outside
  the given exact files or directories, and never in a repo that deploys on merge — one with
  `.agents/deploys-on-merge` (first line: what a merge deploys) at `origin/<base>` or the PR head;
  that PR ends `green` and unmerged, waiting for an explicit `--merge`. After a merge the worktree is torn down, unless the
  calling shell's cwd is inside it: then it is kept and the `cd <main> && pr-flow teardown <branch>` to
  run is printed. A plain `green` (no merge flag) names `pr-flow watch --merge` as the way to merge on the user's go.
- **What the base branch takes**: a ruleset can limit a branch to some merge methods. In a ruleset or in classic
  protection, "require linear history" rules out the merge commit, and "require signed commits" the rebase, whose
  commits GitHub cannot sign. GitHub shows these without admin rights (GitHub Enterprise Server from 3.17 on). If none
  of the repo's methods is left, the PR ends `conflict`, and the output says so and names no command: that is a setting
  for the user to change.
- **What GitHub can rebase**: a rebase merge copies the branch's commits onto the base one by one and leaves its merge
  commits out, so merging the base in does no harm. GitHub refuses it when one of the commits conflicts by itself, when
  the files would not be those of a merge (a conflict solved in a merge commit would be lost), and for over 100 commits.
  Where `watch` would merge by rebase, it reads GitHub's answer (`rebaseable`) before it says `green`. If that is no, the
  PR lands as one squashed commit when the repo allows that, which the output says, and else ends `conflict`. Then
  `watch` names `sync --rebase` only if it finds here that a rebase by hand would help. That is not so when the branch
  has over 100 commits of its own, or when a rule of the base branch forbids a rebase.
- **Where it lands**: with a merge flag, a PR that targets another branch than the default one of its repo
  ends `other-base` (17) at the first look, unmerged and still a draft if it was one. `--into <branch>` names
  the branch that is meant; the base that `start --base` recorded does not count as that. Once merged, GitHub is
  asked (`compare/<branch>...<commit>`, so it works from a fork's or another repo's checkout) whether the branch
  has the commit the PR became. If not after five reads, or if GitHub does not say, the verdict is `not-landed`
  (18) and the worktree stays; `watch --merge` run again asks again. A PR that merged into another branch
  before the watch began ends there too. A plain `watch` ends `merged` for it, prints the branch it went into and
  removes the worktree.
- **What comes along**: a branch that had another PR's branch merged into it, or was built on one, lands that PR's
  change too. With a merge flag, `watch` looks for other open PRs whose newest commit is among the commits that would
  land, at the first look at each head and again before the merge, and ends `brings-others` (19) unless
  `--with <number|url>...` names each of them. A PR at the very same commit is the same change and does not count. If
  GitHub cannot be asked, it exits 2 and merges nothing. A plain `green` lists the same PRs. Not seen: a PR that got more
  commits since its branch was merged in, of which only the older ones land.
- **Sync hints**: conflict and behind-base hints name the `pr-flow sync` command, with `--rebase` (and the
  user's go) on stacked branches, and for a conflict in a repo that merges by rebase only.
- **A named commit**: `--merge --head <sha>` merges only the commit that was reviewed or approved, or a newer one
  that makes the same change: only the base was merged in since, or the branch was rebased. `watch` merges what
  the newer one has of the base into the named one, and git has to get the same files without a conflict. So a
  conflict that somebody resolved is a new change, and a reworded message is not. Nor is a commit that was reverted
  again, and then both land. With any other commit on the PR it exits 2 and merges nothing, as it does when the two
  cannot be compared. A commit that this clone does not have is fetched from origin, which takes its whole id.
- **A named commit of a stacked PR**: what the PRs below it held is not part of the change. A PR below can land
  without a file that review took out, or be closed or reverted, and this branch may still hold that file; then the
  go does not cover it. GitHub tells which branches the PR targeted before, and what those branches held, also before
  a force-push; `gh pr list` adds the PRs that merged into the base. When nothing tells what such a branch held, it
  exits 2. Not seen: commits pushed to the lower branch after its PR merged, once that branch is gone. The named commit
  itself always counts, even if the PR targets another branch now.

## Sync

`sync` brings a PR's branch up to date with its base and pushes it, unpushed commits included. It works on commits,
not on a checkout, so a conflict leaves no half-done merge or rebase behind.

- **Without `--rebase`** it merges the base in and pushes; no commit is replaced. It refuses, with the reason and
  the command for after the user's go, where that is not enough: open PRs are stacked on the branch, the branch is
  itself stacked on another, the repo merges by rebase and the branch holds commits of a merged PR (see below), or
  the repo merges by rebase only and GitHub may refuse that afterwards. `sync` tries that out first. It is so with a
  conflict, now or solved in a merge commit before; with a commit that conflicts by itself; with one whose change the
  base has already, because what GitHub makes of that is not known; and when a merge commit more makes it over 100.
- **With `--rebase`** it rebases the branch and then every PR of the user's stacked above it, each on the new
  version of the one below. All branches go up in one push that fails as a whole if any of them moved on origin
  meanwhile (`--force-with-lease` with the exact commit). In a repo that merges by rebase only, it also goes to work on
  a branch that is up to date but has a merge commit that keeps it from landing. A PR of somebody else, from a fork, or
  from a long-lived branch such as `dev` is named and left alone, and so is what stands on it.
- **Commits of a merged PR below** (a squash or rebase merge leaves them out of the base) are not repeated by a rebase;
  `sync` names them. When that PR's change is not in the base now, as after a revert, it stops and asks. Without
  `--rebase` it looks for them only in a repo that merges by rebase, where they could land again one by one.
- **It stops at the first thing it cannot decide** (exit 11): the branches below are done and pushed, that one and
  those above are unchanged, and the output gives the commands to run by hand and the `sync` that goes on after
  them. That is a conflict; a change that only a merge commit holds, which a rebase drops; or commits that left the
  branch below but are still here, as after a PR was split. (A commit that was only amended below is recognized by its
  author, date and subject.)
- **It checks first and changes nothing when** origin cannot be read, a branch and its copy on origin each have
  commits the other lacks, or a worktree could not follow (uncommitted changes to tracked files, an untracked
  file in the way, a rebase in progress, a folder that is gone or belongs to the other side of a dev container). A commit made while it pushes stays on
  its branch: `sync` exits 2 and gives the command that puts it on the new commits. As with any git merge, a
  gitignored file that the base now tracks is replaced.
- **Backups**: the replaced commits stay under `refs/pr-flow-backup/<time>/<local|origin>/<branch>` in the local
  repo for 30 days. The next backup after that removes them.

## Status & review threads

`status` prints everything that still blocks each PR, not only the first thing: draft, failed and
running checks, workflow runs that ended without passing or have not finished, required checks not reported yet, conflicts, unresolved threads,
requested changes, what waits on a person, and a branch that no merge method lands, by the same check as `watch`.
It covers the checked-out branch's PR, the PRs named, or
on the main branch your open PRs in the repo. It adds every open PR of the same stack and lists them in
merge order. It reads once, changes nothing and always exits 0 when it could read; `watch` stays the
verdict to act on.

`threads` lists a PR's unresolved review threads with their id, place and comments. `--reply <id>
--body-file <path>` answers one, `--resolve <id>` closes one. An id that is not an unresolved thread of that
PR stops the command before anything is sent.

## Teardown & GC

`teardown` and `gc` remove the worktree and delete the branch locally **and on origin** (`gc` keeps
a worktree the calling shell is inside and prints the `teardown` to run), only
after verifying it is merged — either an ancestor of `origin/<base>` or a `MERGED` PR on
GitHub whose head holds the local branch tip: `headRefOid` is the tip or a descendant of it,
as after GitHub's Update branch (with no `OPEN` PR for that branch). `teardown <slug>` resolves
to the branch `start` made for it when no branch is named exactly `<slug>`. A branch never
pushed (e.g. a PR branch with the base merged in locally for an e2e run) is also removed when
every commit on it that origin's branch and PR heads lack is a clean two-parent merge, so no
work is lost; a hand-resolved conflict or any other local commit still refuses. A branch with no
worktree, no local branch and no branch on origin left (already torn down by `watch --merge`)
reports `teardown ok`. `teardown` run from a shell inside the worktree it would remove refuses
(exit 2) and prints the `cd <main> && pr-flow teardown <branch>` to run instead.

- `teardown <branch> --discard` is for work the user said to throw away: it also takes a branch that is not merged
  (a closed PR, an abandoned try) and uncommitted changes. It keeps the branch, origin's copy and the worktree's
  files as they are on disk as a backup (see Sync) and prints the command that brings them back; gitignored files are
  not kept. It refuses when it cannot make that backup: origin cannot be read, the branch is checked out in the main checkout, a rebase is in progress, or a
  repository inside the worktree (a submodule, a clone) has work that is on no remote. It deletes origin's branch, which closes an open PR, only when a PR of the user's has it. `gc` never
  discards.
- A worktree of the other side of a dev container stays, with its branch, also with `--discard` and after
  `watch --merge`: its uncommitted work cannot be seen from here. Start, above, says where this does not hold. Nothing
  looks for a worktree outside the clone either, even where its folder is here at another path: it is taken for deleted,
  unless the command runs in it.
- `gc --dry-run` reports which worktrees would be swept without removing anything or invoking
  `devc`.
- When `devc` is on `PATH`, teardown runs `devc down <worktree>` (best-effort, with a
  process-group timeout) before removing the worktree. Inside a dev container that exports
  `LOCAL_WORKSPACE_FOLDER`, `pr-flow` translates the worktree path to its host path so `devc`
  matches the container's host-path label.
- If a running container still mounts the worktree or a folder in it (a shared stack started from
  it), teardown refuses, names the container and keeps the worktree and the branch. When docker does
  not answer within 15 s it says so and goes on.
- Then it stops each process tree whose top process names the worktree path and has parent
  pid 1 (a dev server or watcher whose shell is gone), TERM then KILL after 5 s, naming each on
  stderr. It cannot see one started by a relative path from inside the worktree, or one left by
  a worktree removed without `pr-flow`.

## Hooks

`hooks/protected-branch.py` runs on both hook events:

- **`PreToolUse` (Bash)**: blocks (exit 2) mutating `git` commands targeting a repo's main
  checkout on a protected branch. The target is the repo the command names (`git -C`,
  `--work-tree`, a preceding `cd`/`pushd`), the session cwd only when it names none; a
  target it cannot resolve (`cd $VAR`, `--git-dir`, `GIT_DIR=`) fails open (`fetch`, `pull --ff-only`, and read-only commands are
  allowed; the user can opt a repo out via `git config pr-flow.allowMainCheckout true` (an agent that runs it is blocked), and one without an `origin` remote
  passes, since pr-flow works only with `origin`), bare
  `git worktree add` anywhere but in a repo without an `origin` remote, where `start` can make none,
  and shared-stack `git stash` commands (`list`, `show`,
  `create`, and `apply <sha>` are allowed).
- **`PostToolUse` (Edit/Write/NotebookEdit, Bash)**: hints once per session per repo when a
  tracked file is edited on a protected branch in the main checkout, and reminds after any
  `git push` to run `pr-flow watch` before reporting the push; both stay silent in a repo without an
  `origin` remote. After a `pr-flow start` in a repo
  the session did not begin in (`CLAUDE_PROJECT_DIR`), it names the new worktree's `CLAUDE.md`
  (else `AGENTS.md`) and `.wiki/index.md`, which the harness has not loaded.

## Tests

```sh
uv run --with pytest pytest -q modules/pr-flow/test
```
