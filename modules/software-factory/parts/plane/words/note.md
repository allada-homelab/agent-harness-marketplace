Only the main session writes to Plane, and only what the user's yes covers. A worker never does, whatever its item says.

**A note** is a comment. Write it with `read-key`: that way it has the name of the account that is the factory's own.
The text is HTML, in a JSON file that you write with your tool for files, never with the shell:
`{"comment_html": "<p><strong>Factory status</strong></p><p>…</p>"}`. Look first whether there is one already that
counts as a note of the factory, as the step `read` says, and change that one by its id. The new text replaces the old:

```
curl -q -sS -w '%{http_code}\n' -H @"$HOME/.config/plane/read-key" -H 'Content-Type: application/json' \
  -X PATCH '<item>/comments/<id>/' -d @<file>
```

Only when there is none, or another account has changed it:

```
curl -q -sS -w '%{http_code}\n' -H @"$HOME/.config/plane/read-key" -H 'Content-Type: application/json' \
  -X POST '<item>/comments/' -d @<file>
```

`curl` ends well even when Plane refuses. The number at the end tells: 200 or 201 is written, all else is not.

**All else** takes `write-key`, the token of an account that may change items. When that file is not there, use no other
token: give the user the link of the item, and say what to set there.

**The marks** are labels: `asks` is `Factory: needs input`, `picked` is `Factory: approach picked`. **The status** is a
state: when work starts, the one of the group `started` that says so, mostly `In Progress`. Both go by ids, which are
others in each project:

```
curl -q -sS -H @"$HOME/.config/plane/read-key" '<api>/projects/<project>/labels/' '<api>/projects/<project>/states/'
```

`labels` replaces all labels of the item. So read it again, and send the ids of those that stay along:

```
curl -q -sS -w '%{http_code}\n' -H @"$HOME/.config/plane/write-key" -H 'Content-Type: application/json' \
  -X PATCH '<item>/' -d '{"state": "<id>", "labels": ["<id>", "<id>"]}'
```

Send only what changes: without `labels` they stay as they are. **New text for an item without code** is
`{"description_html": "…"}` in the same call. It replaces the whole old text, so send the user's own words along.
