# land: before and after a merge

**The merge is the user's.** An approved, green PR gets one notification, as `tell` says. One that is stacked on another
waits for it: "merge hello#6 first".

**Before it.** What `before_merge` above says is the user's to do, after the approval. A merge that `deploys` something
needs their yes to that deploy as well. When the row says `changed after its review: review it again`, code
differs from what the last finished review read. That shows only once a PR is approved and green, and nothing earlier
waits for it. Run `/dual-agent-pr-review <PR url>` in the PR's worktree, with `force` behind the link when it answers
ALREADY REVIEWED, and treat what it finds as `check` says. `software-factory yes` does not land it before that: a user
who wants it in without a review merges it on GitHub themselves. A fix changes the code, so the row comes back once; a
rebase, a merge of the default branch, docs and tests don't bring it back. In a file that the default branch changed
too, only the changed lines are compared: one that a rebase put in another place goes unseen.

**They say "merge hello#7", "land the green ones", or yes to a row that says merge:** load the skill
`/software-factory:prs` and do what it says. It reads the PRs again, checks their words against its own numbered list,
and lands the commits they saw. The numbers of your list mean nothing there: write the names, and their own words behind
them, such as `software-factory yes 'hello#7' --said '1 yes'`. Merge in no other way: no `gh pr merge`, no button in a
browser. Ask also when a rule above speaks of landing alone: no command checks such a rule yet.

**After it.** `close` the item, without asking. Merged is not live: where the repo has a live check, each merged PR is
followed until it runs, and `live` says what to do then. One that merged into another PR's branch is not on the default
branch yet: follow that other PR.
