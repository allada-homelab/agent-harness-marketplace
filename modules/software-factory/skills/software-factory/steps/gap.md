# gap: something wrong outside the change

A gap goes wrong for a user in code that this change does not fix, often the same mistake in another place. Whoever
finds one, at whatever step, it reaches the user as an ask whose fix is ready to start. One that is only mentioned is
forgotten once the PR has merged.

Ask about each one; places with the same mistake and the same advice are one ask. Only what an open item or PR covers
already needs none, but its link: search first. The same goes for a review finding that you filed.

Say where it is (what somebody does, and `file:line`), what goes wrong for them, and how sure you are: seen failing,
path read, or not confirmed, with what would prove it. "Only read in the code" says how sure you are, and is no reason
to leave it out. Then offer these three, the recommended one first with its reason, each with a title and taken with one
word:

- **this PR:** the same small fix in the same area, and the PR is not approved yet.
- **new PR:** the fix is clear, but it would widen the change or touch another owner's code, or this PR is approved or
  merged. After the merge offer only this one and the next.
- **item:** it needs a decision, or nobody has confirmed that the code is reached.

> **Gap: renaming a file has the same mistake.** A title with a null character goes to the database as it is
> (`store.py:144`, `views.py:254`), which refuses it, so the user reads "Failed to rename". I read the whole path but
> have not seen it fail; a rename test with a null character would prove it. Where should the fix go?
> - **this PR** (recommended): the same few lines in the same folder, and hello#7 is still a draft
> - **new PR:** "Drop null characters from a renamed file's title"
> - **item:** "Renaming a file fails when the title has a null character"

Its line under "Waiting on you" links the item, and ends with those that you offer and `drop`:
`- Gap beside <key>, <where, in a few words>: <what goes wrong, where> [this PR (recommended), new PR, item, drop] | <link> (since <date>)`.

It stays until they pick one or say to drop it, and never holds the PR up. Their answer is the go for that one step: a
worker on this PR; a new PR as an ask they named; an item with that title, as `file` says. Before the merge do none of
them without it; what happens at the merge, `close` says.
