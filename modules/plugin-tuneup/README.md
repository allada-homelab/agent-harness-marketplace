# plugin-tuneup

Makes one of your plugins or skills better, and can do it again next month
without starting from zero. It reads the plugin's code, looks at how it did in
your real sessions, walks the journeys it should serve, and proves each
finding. You decide; it delivers what you approve and records all of it.

```
/plugin-tuneup:plugin-tuneup <plugin>            first run: everything. Later runs: what changed
/plugin-tuneup:plugin-tuneup <plugin> full       everything again
/plugin-tuneup:plugin-tuneup <plugin>/<skill>    one skill of a plugin that holds several tools
/plugin-tuneup:plugin-tuneup <plugin> bugs       a sweep for bugs only
/plugin-tuneup:plugin-tuneup <plugin> features   a sweep for new features only
/plugin-tuneup:plugin-tuneup all bugs            the same sweep over every plugin that had a run
```

It never edits, merges, posts or deletes because it found something. Each of
those needs your yes.

## What makes a second run useful

The ledger. It keeps, per plugin: every finding with its proof, what you
approved or dropped and in which words, the version that has each fix, and a
few numbers. The next run

- first checks whether the shipped fixes worked, only in sessions that loaded
  the version with the fix;
- looks at sessions since the last run;
- does not propose again what you dropped: `add` refuses a finding that looks
  like a recorded one.

It is one JSON file per plugin under `$XDG_STATE_HOME/plugin-tuneup/` (default
`$HOME/.local/state/plugin-tuneup/`; `PLUGIN_TUNEUP_HOME` overrides it), beside
the notes of each run.

| Status | Meaning |
|---|---|
| `found` | noted, not yet proved |
| `confirmed` | proved; waits for your decision |
| `refuted` | not true, or not worth its cost; kept so that it does not come back |
| `approved`, `dropped`, `later` | your decision, with your words |
| `shipped` | in a version you can install; before that, an open item with a pull request (`--pr`) is listed as built |
| `works`, `failed` | seen in real use after it shipped |

## Commands

```
plugin-tuneup show <target>       parts, versions, size, and what ties it to one person or machine
plugin-tuneup evidence <target>   uses, failures and hook actions in real sessions, per version
              [--since <date>]    look further back than the last run, or 30 days
              [--instead <regex>] shell commands and tools that may have done its job without it
plugin-tuneup around <file> <time>  read a session around a moment that evidence printed
plugin-tuneup begin <target> [--only bugs|features]   start a run, or go on with an open one
plugin-tuneup add <target> <kind> "<title>" [--evidence E]
plugin-tuneup set <target> <id>... <status> [--why W] [--evidence E] [--version V] [--pr URL] [--title T]
plugin-tuneup measure <target> "<name>" <value> --how "<how it was counted>"
plugin-tuneup finish <target>     close the run
plugin-tuneup status              the plugins that had a run and, by use, those that had none: what to do next
plugin-tuneup status <target>     everything recorded about one
```

A target is an installed plugin's name, `<plugin>/<skill>` or
`<plugin>:<skill>`, or the path of a plugin's or a skill's folder.

## Needs and limits

- `python3` on macOS or Linux, standard library only. Nothing leaves the machine.
- `evidence` reads Claude Code's transcripts (`projects` in `$CLAUDE_CONFIG_DIR`,
  or in `.claude` in the home folder). Other harnesses' sessions are not read.
- It finds a plugin by its skills, agents, commands, scripts, MCP tools and hook
  texts, and by the slash commands you type. It does not see a hook that stayed
  silent, a skill that worked only through text that was already loaded, or a
  script that another script starts.
- A version with a `?` is taken from the install times, not from the session.
  That a session was resumed is seen by a hook that runs at its start or by the
  costs that Claude Code writes when it ends. One that was killed, in a setup
  without such a hook, counts for the version it began with.
- A shell call counts as the plugin's failure when its own exit code is not 0:
  because nothing that can fail ran after it, because an `echo` printed that code
  (also when the call itself ended well), or because a call in the background
  ended with it. A line of its own with an error, or a Python traceback from its
  files, counts too. The other failed calls are listed apart, so look there for
  one that failed without a word.
- It leaves out the work of this skill on the plugin: what a session did from
  `begin` to `finish`, and the subagents that began a run or were started in that
  time with a prompt that names the plugin. Without a `finish` in that session
  the rest of it is left out. A run that was begun in a shell loop shows when the
  loop names the plugins itself, not when they come from an array, a file or
  another command.
- Sessions in a temporary folder count as tests and are left out. Sessions that
  a script started (`claude -p`, the SDK) and uses that a schedule started count,
  and are named.
- Optional: with agent-transcripts installed, whole sessions are read with that
  plugin; with pr-flow, pull requests go through it. Without them the skill
  uses the files and the repository's own way.

## Install

- Claude Code: `/plugin marketplace add allada-homelab/agent-harness-marketplace`
  then `/plugin install plugin-tuneup@agent-harness-marketplace`
- pi: install the marketplace package; the root manifest includes the skill.
- dsh: add the bundle.
