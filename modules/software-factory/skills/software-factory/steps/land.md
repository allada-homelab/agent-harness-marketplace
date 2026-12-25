# land: before and after a merge

**The merge is the user's,** but for what lands without asking, below. An approved, green PR gets one notification, as
`tell` says. One that is stacked on another waits for it: "merge hello#6 first".

**Before it.** What `before_merge` above says is the user's to do, after the approval. A merge that `deploys` something
needs their yes to that deploy as well. When the row says `changed after its review: review it again`, code
differs from what the last finished review read. That shows only once a PR is approved and green, nothing earlier waits
for it, and the user may merge without it. Run `/dual-agent-pr-review <PR url>` in the PR's worktree, and treat what it
finds as `check` says. A fix changes the code, so the row comes back once; a rebase, a merge of the default branch, docs
and tests don't bring it back. The row compares only the changed lines, so it misses one that a rebase put in another
place.

**They say "merge hello#7", "land the green ones", or yes to a row that says merge:** load the skill
`/software-factory:prs` and do what it says. It reads the PRs again, checks their words against its own numbered list,
and lands the commits they saw. The numbers of your list mean nothing there: write the names, and their own words behind
them, such as `software-factory yes 'hello#7' --said '1 yes'`. Merge in no other way: no `gh pr merge`, no button in a
browser.

**What lands without asking.** `software-factory alone` lists each PR that may land now by a rule in their settings, or
by a set that they told to build and land, and nothing else lands so. Run it when the watcher says `may land without
asking`, and when a draft of such a set is finished. For each PR on it:

1. Read their whole sentence, then the change (`gh pr diff <url>`). Would they be surprised to find that merged? Then it
   waits for them: say why in their list.
2. Else run the `software-factory land <number>` under it, as a background command. It asks all of this again first, and
   refuses when something has changed.
3. Tell them once, with the link and by which of their words. While they are away that waits for the morning.

What it does not list, though a rule or set seems to cover it, waits for them. A PR pushed to in the last quarter of an
hour is not listed yet; the watcher says when it is.

**After it.** `close` the item, without asking. Merged is not live: where the repo has a live check, each merged PR is
followed until it runs, and `live` says what to do then. One that merged into another PR's branch is not on the default
branch yet: follow that other PR.
