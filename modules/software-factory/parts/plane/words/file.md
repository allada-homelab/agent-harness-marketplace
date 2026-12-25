Search as the step `groom` says. Without a `write-key` beside the `read-key` the user makes the new item: give them its
title and its text to paste, and the link `<url>/<workspace>/projects/<project>/issues/`. Go on once they tell you its
key.

With one, put the item into a JSON file, with your tool for files: `name`, `description_html`, `assignees` with the
user's id, and `state` with the id of the group `backlog`. For an ask that starts now, take the group `unstarted`. The
user's id is the one in `<api>/projects/<project>/members/` whose `display_name` is `me` in the settings of this part;
the step `note` shows how to get those of the states, and `<api>/projects/` has the projects.

```
curl -q -sS -w '%{http_code}\n' -H @"$HOME/.config/plane/write-key" -H 'Content-Type: application/json' \
  -X POST '<api>/projects/<project>/work-items/' -d @<file>
```

The answer has its `id` and its `sequence_id`, the number in its key. When 000 or 5xx comes back in place of 201, search
for the item before you try again: it may be there. Then tie it to the item it was found on, or, with `blocked_by`, to
the one that has to be done first:

```
curl -q -sS -w '%{http_code}\n' -H @"$HOME/.config/plane/write-key" -H 'Content-Type: application/json' \
  -X POST '<api>/projects/<project>/work-items/<its id>/relations/' \
  -d '{"relation_type": "relates_to", "issues": ["<id>"]}'
```

`Found on EX-12` as the last line of its text says the same to people.
