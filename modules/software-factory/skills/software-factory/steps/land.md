# land: before and after a merge

**The merge is the user's,** but for what lands without asking, below. An approved, green PR gets one notification, as
`tell` says. One that is stacked on another waits for it: "merge hello#6 first".

**Before it.** What `before_merge` above says is the user's to do, after the approval. A merge that `deploys` something
needs their yes to that deploy as well. When the row says `changed after its review: review it again`, code differs from
what the last finished review read. That shows only once a PR is approved and green, and nothing earlier waits for it.
Have an agent run `/dual-agent-pr-review <PR url>` in the PR's worktree, with `force` behind the link when it answers
ALREADY REVIEWED, and treat what it finds as `check` says. `software-factory yes` does not land it before that: a user
who wants it in without a review merges it on GitHub themselves. A fix changes the code, so the row comes back once; a
rebase, a merge of the default branch, docs and tests don't bring it back. In a file that the default branch changed
too, only the changed lines are compared: one that a rebase put in another place goes unseen.

**They say "merge hello#7", "land the green ones", or yes to a row that says merge:** load the skill
`/software-factory:prs` and do what it says. It reads the PRs again, checks their words against the list they saw last,
and lands the commits that stood there. Yours from `software-factory needs` is such a list, with the same numbers: "1
yes" is `software-factory yes 1 --said '1 yes'`. Merge in no other way: no `gh pr merge`, no button in a browser.

**What lands without asking.** `software-factory alone` lists each PR that may land now by a rule in their settings, or
by a set that they told to build and land, and nothing else lands so. Run it when the watcher says `may land without
asking`, and when a draft of such a set is finished. Release your own claim on that one first: what somebody works on is
not listed. For each PR on it:

1. Read their whole sentence, then the change (`gh pr diff <url>`). Would they be surprised to find that merged? Then it
   waits for them: `software-factory alone --leave <url> '<why, in a sentence>'` puts it into their list with that
   reason, until it has a new commit.
2. Else run the `software-factory land <number>` under it, as a background command. It asks all of this again first, and
   refuses when something has changed.
3. Tell them once, with the link and by which of their words. While they are away that waits for the morning.

One of a set that a landing took out of draft, and that is red after that, needs a new packet once it is mended:
`software-factory packet` in its worktree, then this again.

What it does not list, though a rule or set seems to cover it, waits for them or for what it says there of the finished
ones of a set. A PR pushed to in the last quarter of an hour is not listed yet; the watcher says when it is.

**After it.** `close` the item, without asking. Merged is not live: where the repo has a live check, each merged PR is
followed until it runs, and `live` says what to do then. One that merged into another PR's branch is not on the default
branch yet: follow that other PR.
