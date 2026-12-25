Write with the tools of the connector `claude.ai Linear` only, never with an API key or another Linear skill. A write
takes the long `id` that the step `read` shows for the ticket and for each comment, never the key.

**A note** is a comment on the ticket. Change the one that is there with `EditComment`, which takes the whole new text:

```json
{"comment": {"id": "<the comment's id>"}, "body": "<the text>"}
```

Only when there is none yet, `PostComment`:

```json
{"target": {"type": "Issue", "id": "<the ticket's id>"}, "body": "<the text>"}
```

Start any other comment of yours with `**Factory ` too. One that starts otherwise is taken for an answer to you.

**The marks** are labels: `asks` is `Factory: needs input`, `picked` is `Factory: approach picked`. `UpdateIssue` adds
and removes them, both in one call:

```json
{"issue": {"id": "<the ticket's id>"},
 "labels": [{"type": "add", "labels": [{"name": "Factory: approach picked"}]},
            {"type": "remove", "labels": [{"name": "Factory: needs input"}]}]}
```

**The status:** when work starts, `UpdateIssue` with `"state": {"name": "In Progress"}`. Never move a ticket to In
Review. Linear can move one by itself when somebody pushes to its PR, even when the user said to leave it: put back the
status that the user set, and tell them.

**New text for a ticket without code:** `UpdateIssue` with `"description"`. It replaces the whole old text, so send the
user's own words along.
