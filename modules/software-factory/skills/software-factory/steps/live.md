# live: what to say when a merge runs, or does not

- **It runs:** say in your reply which of their changes are out, and add `Live: <date>` to What shipped in the item's
  status note.
- **It waits no longer:** the check can't see all of it run. Say so, never that it is live.
- **The deploy failed, or production went back to an older commit:** an ask, with the PRs it carries. Read the log first
  (`gh run view <id> --log-failed`), and say why it failed and what you would do. To run, repeat or approve a deploy
  stays theirs.
