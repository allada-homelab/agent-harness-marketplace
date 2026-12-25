# open: put the PR up as a draft

1. Over 50 changed lines of code, run `/simplify` first and mark the commit, as pr-flow's page says.
2. `pr-flow open --draft --title … --body-file …`, by the repo's own template and its rule for titles, if it has them.
   The text says what was run and what it returned (`Verified by:`), and how the change was tried for real, or why not
   (`Live:`).
3. Alone on a line of the text goes what ties it to its item: the form that `closes` has above, or `Part of <key>` while
   other PRs for the item remain. The key stays bare; a line under it links the item: `Ticket: [<key>](<link>)`. Without
   an item there is neither. The link of the item's page, when there is one, gets a line too. To change the text later:
   `gh pr edit <url> --body-file <file>`.
4. Start the checks, when a draft does not start them by itself (`start_ci` above), and call each review bot that `bots`
   above gives a `call` for: `gh pr comment <url> --body '<its call>'`. Wait for neither.
