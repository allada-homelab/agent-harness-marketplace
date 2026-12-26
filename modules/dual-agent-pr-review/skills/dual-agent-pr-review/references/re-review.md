# A PR reviewed before

`start` finds the PR's newest finished run by itself. Every reviewer always reads the whole PR again; a look at the change since
is not a review.

**ALREADY REVIEWED** (exit 3): this commit, or the same change before a rebase, has a finished review. Show the ledger it prints and
say so. Its `Posted:` line says whether a draft was left, and `Sent:` whether the user sent it. With no draft, offer `dual-review finish <that run> --post`;
with an unsent one, offer its line from `dual-review drafts`. If only one
reviewer ran, offer `start --force`. Review it again only when the user asks.

**A new commit.** Read `prior.md` (the old ledger) and the author's answers in the full `comments.md`, settled threads included.

- An old finding a reviewer reports again is handled like any other.
- An old blocking finding nobody reported again goes into `pairs.json` under `carried`, unless you can cite the code that fixes it. Reviewers
  miss things from run to run; a finding is not gone because nobody mentioned it.
- One the author deferred or answered as theoretical is settled. It is not raised again, unless `delta.patch` changed its code or a
  reviewer now shows that it blocks.
- Say in `notes` what became of each old finding: fixed (cite the code), still present, or deferred.
