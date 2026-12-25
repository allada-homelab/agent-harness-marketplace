Slack's tools are those of the connector `claude.ai Slack`; load them with ToolSearch. `channel` is this part's
setting: the channel in which the team asks for reviews. Post and react only as written here.

## Ask for a review

One request per pull request, ever: no reminder, no second post.

1. **Look for it first**, because the user may have posted it: `slack_search_public` with
   `keywords: ["\"github.com/octocat/hello/pull/7\""]`, `filters: "in:<#CHANNEL>"` and `sort: "timestamp"`. A message
   at the top level of the channel that asks for a review of this pull request is the request; one that only mentions
   it is not. In a private channel this search finds nothing: there, read back to the day the pull request was opened
   (`slack_read_channel`).
2. **None there: post it.** `slack_send_message` to the channel, at the top level: one sentence on what the pull
   request does for the people who read it, a colon, its link. No mentions, nothing else.
   `Fix a test that fails now and then: https://github.com/octocat/hello/pull/7`
3. **Keep the link of the message** where the item's status is kept (step `note`). While the pull request is open, the
   factory reads what people answer there and tells you. A check mark on the request approves nothing; GitHub does.

## Ask in another place, or one person

Each such message, also a reminder, needs the user's yes to its exact text.

1. **Where.** For a team: the channel in which it takes requests. Find it with `slack_search_public`, by earlier
   requests that link pull requests of the same repo, then read its topic with `slack_search_channels`. Tell the user
   which channel it is and what shows that it is the right one; when you are not sure, ask. For a person:
   `slack_search_users`, then a direct message.
2. **Can the user post there?** Slack takes a message only from a member. Before you offer a channel, go through
   `slack_list_channel_members` with `response_format: "ids_only"`, page by page, until you find the user's id (the
   tool's description names it) or the end. When the user is not in it, or the list can't be read, say so and offer
   what works: a direct message to a member who has reviewed one of those earlier requests (recommended, it needs no
   membership), or that the user joins through the channel's link and you send it then.
3. **What.** One or two sentences: what the pull request does, which part is theirs to look at, its link. For someone
   who asked for changes: what changed for each point, with its commit, as a reply in the thread where they asked, or
   else as a direct message.
4. **Show it** as `send to <#channel or name>: "<text>"`, and on the user's yes send exactly that. One request per pull
   request and place.

The factory reads only `channel`. When a request went to another place, read its thread (`slack_read_thread`) yourself
each time you are woken, until the pull request is merged.

## Someone answered a request of the user

`about` has the `channel` and the `ts` of the request. Read the whole thread first: `slack_read_thread` with
`message_ts: <ts>`. A question or a wish there counts like a comment in a review: it goes to a worker, or to the user
when it is theirs to decide. Write the answer for the user; on their yes, send it with `slack_send_message` and
`thread_ts: <ts>`.

## The user approved a teammate's pull request: say it in Slack

Only when the user approved it on GitHub. `about` has the `channel` and the `ts` of the message that asked. Read that
message first (`slack_read_thread`, `message_ts: <ts>`): it may ask for more than one review.

- **It asks for one:** `slack_add_reaction` with `message_ts: <ts>` and `emoji: white_check_mark` (one that is already
  there does no harm), then `slack_send_message` with `thread_ts: <ts>` and the text `Approved`.
- **It asks for several:** reply `Approved <name>`, with the name as people write it, such as `hello#7`. Add the check
  mark only when each of the others is merged, closed or approved, or has the user's own approval:
  `gh pr view <url> --json state,reviewDecision,latestReviews`.
- **Threads that the user started there are open:** end the reply with ` (check <how many> comments before merge)`.

What may go alone, at the top of this print, says whether you ask the user first. Afterwards run
`software-factory reviews announced <url>`, also when Slack refused one of the two: until then each new session hears of
the approval once more. Tell the user about a refusal; don't try again.
