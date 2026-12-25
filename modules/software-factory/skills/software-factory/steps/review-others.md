# review-others: review a PR that is not the user's

They ask for it, and it needs no item. It is a review and nothing else: never push to its branch, answer its threads,
label it or comment on it.

1. **Which ones.** Those they link, or whose author they name. "The open PRs", with no name, are never their own: take
   `software-factory reviews refresh`, then of `reviews` in `software-factory sidebar` each row without `done` or
   `warn`. One with `drafted` or `approvable` has a review of theirs that is not sent: show it as it is. Say in one line
   which ones you took.
2. **Review them.** One agent for each (`subagent_type: "general-purpose"`, `model: "opus"`), at most four at a time and
   within the limit of tasks: "Run `/dual-agent-pr-review <PR url>` to its end in the foreground, and return the draft's
   link, which ends in `#pullrequestreview-<id>`, and the verdict, with each finding in one plain sentence." The draft
   stays unsent; only the user sees it. No such skill on this computer: review none, and give the user the line that
   installs it, `/plugin install dual-agent-pr-review@agent-harness-marketplace`.
3. **One table** when all are done, or each one as soon as it is ready when they wait for it:

   | PR | What it does | Verdict | Why | Reply |
   |---|---|---|---|---|
   | hello#7, linked (mona, +80 -12) | one plain sentence | request changes | the one thing that breaks, and for whom | `changes hello#7` |

   The verdict is `approve` (nothing found), `approve, comments` (nothing that blocks), `request changes` (something
   breaks) or `your call` (the two reviewers disagree: give both sides). Under the table, for each that is not a clean
   approve, one line for each finding, and the draft's link.
4. **Send it on their word, one PR for each word:** `approve hello#7`, `comment hello#7`, `changes hello#7`, or
   `skip hello#7`, which leaves the draft. `dual-review submit <the draft's link> approve|comment|changes` sends one.
   When it refuses, say why and ask again; send it in no other way. "Approve the clean ones" covers the rows of the
   table they answer whose verdict is `approve`, never a later table.
5. A draft that they have not sent stays in `software-factory needs`.

**Its author pushed after their review,** which was no approval: a second look is due, once for each push; not for a
draft, nor while a review of theirs is unsent. Whether it starts without asking stands above.

- First `software-factory evidence <PR url>`: with `code same as the head` only the default branch came in, so there is
  nothing to do. One that already runs for this PR finishes; start no second.
- Then as in 2. It counts toward the limit of tasks, and work they named goes first.
- Its row begins with which of their earlier findings are fixed. It is sent on their word only.
