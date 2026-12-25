# ready: show a finished draft, and ask for the approval

**Of a set that they told to "build and land":** do 1 to 3 without the mark `asks`, and in place of 4 what `land` says
under "What lands without asking". What does not land so stands in their list by itself.

When its checks are green, those of `must_run` among them, or only those of `person_checks` are left:

1. Run `software-factory packet` in its worktree: it collects the proof, and refuses while something is missing. Have
   fixed what it names, and run it again; never write it by hand.
2. Fill in its table: the proof for each acceptance criterion, or "NOT shown"; how the user can try it, as commands or
   as a click path with the state of each flag; what is left out.
3. Publish the item's page anew as the summary of the change: what changed and why, the approach that was picked and
   those that were not, the packet's gates with their proof, how to try it, and what is not done. Then mark the item
   `asks`, as `note` says.
4. Ask. That is the PR's row in the list that ends your reply, with its proofs; above the list say what a yes does: it
   takes the PR out of draft and, where `ask` is on, asks for review once the checks are green. Then stop.

**Approved** means that they say so here about this PR ("approve hello#7", or yes to its row), or take it out of draft
themselves. On their word:

- `gh pr view <url> --json headRefOid` must still be the commit they were shown. A newer one: say what changed, run the
  packet again and ask again.
- `gh pr ready <url>`, take off `asks`, and quote their words in the status note.
- Then, with no second question, only this PR's next steps: `ask` once its checks are green. When they still run, the
  approval stands and the next step waits.

**They want something changed:** as comments on the draft, or as words to you, which you `note`. Either way the same
worker gets it.
