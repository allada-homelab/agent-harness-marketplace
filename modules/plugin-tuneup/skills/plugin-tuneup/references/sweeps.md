# Sweeps

A sweep looks for one thing, and goes deeper there than a normal run. The
steps, the proof and the user's yes stay the same. A later run knows that a
bug sweep did not look for features, and the other way round.

What you notice of the other kind: `add` it, then set it `later` with "seen in
a bug sweep" (or "in a feature sweep"). Do not work on it.

## Bugs

Passes 1, 2 and 3 of `analysis.md`: earlier fixes, the plugin itself, and what
failed or was worked around in real use. Then:

1. **Try to break it.** Run its commands in a scratch folder, against copies of
   its data and never the real ones: wrong and empty input, an interruption
   halfway, two at once, an outside service that refuses or does not answer, a
   file or program that is missing.
2. **Look for relatives.** For each confirmed bug, name the mistake in one line
   ("treats an unreadable answer as an empty one") and search the whole plugin
   for it. Record each place.
3. **Look again.** In a full sweep, a reader that saw none of the findings reads
   the code once more. If it finds a new bug that matters, fix the plan and send
   another one. Stop when one finds nothing new, or after three.

Order the plan by harm: lost or wrong work first, then a false "done", then a
dead end, then the rest.

## Features

Passes 1 and 4 of `analysis.md`: whether shipped features are used, and the
journeys. From pass 3, only the user stepping in, workarounds, waits, and times
when the plugin should have been used and was not. Then:

1. **What did the user do by hand,** right before or after the plugin, or in
   its place (`evidence --instead`)? The best feature is often the step next to
   it.
2. **What is new underneath?** Read what the harness, the programs and the
   services it uses added since the last run, in their current documentation
   and release notes. Something the plugin does itself may now be built in.
3. **What do others do?** Look at two or three tools for the same job. Take the
   idea, not the feature list.
4. **What can go?** A feature nobody used is a candidate for removal.

Each item names the journey it serves, how often that journey came up in the
sessions, and the smallest version worth having. A journey you only imagine is
marked so. Order the plan by how often it helps, not by how clever it is.

## Several plugins

The user names them, or says `all`: every plugin that had a run, as
`plugin-tuneup status` lists first. Say how many that is and how many agents it takes, and ask first when it
is more than six agents.

1. `begin` each with the same `--only`, and do step 2 and 3 for each. They do
   not depend on each other, so agents can take one plugin each. Tell them to
   leave the run open, because you go on with it below.
2. **Compare across.** Does a bug of one exist in the others? Do two plugins
   need the same feature, or do the same thing twice? Record it for each plugin
   that it touches.
3. Show one plan for all, grouped as in `plan.md`, with the plugin's name in
   front of each item: `pr-flow T4`. Ask once.
4. Deliver per plugin, and `finish` each.
