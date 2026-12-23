# sleep-guard

A `PreToolUse` hook on `Bash`. It blocks a command that opens — after any leading
`cd <dir> &&` — with a foreground `sleep N` of 5 seconds or more
(`sleep 60 && kubectl get pods`, `cd app && sleep 30; curl …`, a bare `sleep 90`). A fixed wait holds the turn for the full duration and still guesses
at timing. The block reason points the agent at a condition wait that returns as
soon as the thing is ready:

```
timeout 300 bash -c 'until <check>; do sleep 5; done'
```

or at the harness's background mechanism (on dsh: `bash` with
`run_in_background`, then `job_output`).

It also blocks a foreground `until`/`while` loop that sleeps when nothing bounds
it with `timeout N` (`until grep -q '^rc=' gate.log; do sleep 5; done`): if the
condition never comes true, the loop holds the turn forever. A `for` loop over a
fixed count, or the `timeout … bash -c` form above, passes.

Allowed: sleeps under 5s (settle delays), `sleep N &`, calls of
Claude Code's `Monitor`, which runs in the background with its own time limit;
calls made with `run_in_background` (dsh's hook runner must pass that flag through — see the
hook contract's `Bash` input shape), and any `sleep` that is not the first command
outside a polling loop (`cmd; sleep 2; cmd`).

**Claude Code blocks a leading foreground `sleep` natively** but not an unbounded
polling loop, so this module is useful on Claude too for the loop check.

## Install

- pi and dsh: enable the module; the harness hook runner discovers
  `hooks/hooks.json` in every installed module.

## Test

`bin/check.sh` runs `test/test_sleep_guard.py`.
