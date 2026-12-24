# The user's own PR

Nothing is posted: `finish` writes the ledger and prints a fix list, blocking first. Offer it, and say for each
blocker who hits it and how often, and that leaving it is an option.

When the user says fix:

1. Fix only findings that are decided. Leave an Unresolved one until the user settles it.
2. Before the push, run the tests that cover each changed line and look at every caller of a changed route, function or
   contract. A fix is reviewed only once it is on the PR, and fixes made by the judge bring defects of their own.
3. Push, then `dual-review start` again before you call the PR done: it reviews the pushed head.
4. When a check or that review shows a pushed fix broke something, revert that commit and push the revert first. Then diagnose.
