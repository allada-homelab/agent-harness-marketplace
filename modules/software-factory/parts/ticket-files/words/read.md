The item is a file of its repo, or one box in a file. Read it on the default branch, never in a clone that may be
behind: `gh api "repos/<owner/repo>/contents/<path>" -H 'Accept: application/vnd.github.raw+json'`, with the path that
follows `/blob/HEAD/` in its link.

- **A file of its own:** all of it. Its acceptance criteria say when the work is done.
- **A box:** its text to the end, the heading above it, what the file says about its marks and the order of work, and
  every other line there with the same name. "Closes EX-12" in another box means that one change does both.
- **What comes first** is known to the board only from the field or the `(needs …)` for it. Look for it in the rest of
  the text too, such as "after phase 2" or "wait until …". When that is not over, say so before anyone starts.
- **It has no comments.** What was said about it is in the PRs that name it:
  `gh pr list -R <owner/repo> --state all --search '"EX-12"'`, with the name behind the `#` of its key.
- **A list gets old.** Check in the code that what the ticket asks for is still missing. When it is not, say so.
