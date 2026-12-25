A merge changes nothing in Plane. Set the item to the state of the group `completed`, mostly `Done`, and take off
`Factory: needs input`. Its other labels go along, as the step `note` says, which also shows where the ids come from:

```
curl -q -sS -w '%{http_code}\n' -H @"$HOME/.config/plane/write-key" -H 'Content-Type: application/json' \
  -X PATCH '<item>/' -d '{"state": "<id>", "labels": ["<id>"]}'
```

One that the user drops gets the state of the group `cancelled`. Without a `write-key` the user sets it: give them the
link, and leave out `software-factory items done` until they say that it is done. Plane asks for no points.
