# sleep-guard

A `PreToolUse` hook on `Bash` that blocks a foreground call that waits by guessing.
The block names a better way to wait.

| Blocked | Example | Why |
|---|---|---|
| A fixed `sleep` of 10 s or more before another command, also as a loop that does nothing else | `sleep 60 && kubectl get pods`, `for i in $(seq 90); do sleep 5; done; cat out.log` | It is too short and must be repeated, or too long, and often the thing was ready at once. |
| An `until`/`while` loop that sleeps and has no limit | `until grep -q '^rc=' gate.log; do sleep 5; done` | If the condition never comes true, it never ends. |

What it says instead: run the check now; if it is not ready, wait with a limit
(`for i in $(seq 60); do <check> && break; sleep 5; done`). For a PR or CI it names their
own watch commands. The rest depends on the harness: Claude Code's main session is told to use
`run_in_background` and to end its turn, and dsh is told that it reports a finished subagent by itself.

Not blocked:

- sleeps under 10 s: a block costs a model call, which takes about as long;
- calls with `run_in_background`, `sleep N &`, `(…) &`, and Claude Code's `Monitor`;
- a program that runs for a set time: a `sleep` with `kill` as the next command, of something that the same call
  started in the background (`./app & p=$!; sleep 12; kill $p`; it must use `$!`, `jobs -p` or `%1`).
  `kill -0` only looks, so it does not count;
- a `sleep` that holds a server's input open: `(cmd; sleep 60) | server`;
- a loop with a counter, a clock (`$SECONDS`, `date +%s`) or a `for` list, and `while read`. Only a `for` loop over a
  list that ends in a number, with nothing but a `sleep` in it, counts as one sleep: that number times its length;
- text that the shell does not run here: heredoc bodies, quoted strings, comments;
- on Claude Code, a `sleep` with nothing after it: there it is a deliberate delay, such as for a rate
  limit or one that the user asked for. On pi and dsh it is blocked, because dsh agents poll for a subagent that way.

No harness does this itself. Claude Code blocked long sleeps until version 2.1.349, which
[runs them instead](https://github.com/anthropics/claude-code/blob/main/CHANGELOG.md).

It fails open: an event that it cannot read never blocks the shell. On Claude Code the `if`
filter in `hooks/hooks.json` starts the script only for commands that run `sleep`; pi and dsh ignore that key
and start it for each Bash call.

## Install

- Claude Code: `claude plugin install sleep-guard@agent-harness-marketplace`.
- pi and dsh: enable the module; the harness hook runner discovers
  `hooks/hooks.json` in every installed module.

## Test

`bin/check.sh` runs `test/test_sleep_guard.py`.
