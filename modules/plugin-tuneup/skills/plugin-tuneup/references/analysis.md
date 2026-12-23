# The passes

Work from the source on its default branch, not only from the installed copy.
`show` prints the repository and the folder in it: find the user's checkout, or
clone it into a scratch folder, and fetch first. Never switch a branch in a
checkout that may be in use. Name the commit you read. Keep notes
in the run folder that `begin` printed.

## Readers

A quick run uses no agents. In a full run, give the wide parts to read-only
agents at the same time and keep the judging yourself. Usual split: one for the
plugin's code, one for its text and journeys, and one per five to eight
sessions worth reading. Start them with the Agent tool on Claude Code
(`delegate_agent` on pi and dsh); without subagents, do the parts one by one.
Use a mid-size model for reading sessions and a strong one for code and design.

Each brief holds: the goal, the full paths, the time window, what the ledger
already settled, the result you want back, and "read only, change nothing". It
does not hold your own guesses, because a reader confirms what it is told.
Results come back as a list: what goes wrong, for whom, how often, the quote or
`file:line`, the version it happened on, and what the reader did not look at.

## 1. Earlier fixes in real use

For each shipped item, look at sessions that loaded its version or a later one.
A session keeps the version it started with, so a failure on an older version
says nothing about the fix. `evidence` lists uses and failures per version.

- The failure is gone and the plugin was used where it would have come up: `works`.
- It is back: `failed`, and it goes to the top of the plan.
- Nobody met that situation: leave it `shipped`, and say so.

## 2. The plugin itself

- **Code:** what happens on bad input, an interrupted run, two sessions at
  once, a missing tool, a long wait, an outside service that says no? Does an
  error say what to do next? Do comments and docs still match the code?
- **Text for the model:** can an agent that knows nothing follow it? Two rules
  that disagree, a step that names no command, a rule without a reason, text
  that is loaded in every session but needed in few.
- **Code instead of text:** a step the model repeats by hand, or gets wrong, is
  better as a script. A rule that is broken often despite the text needs a
  check in code, or less friction.
- **Tests:** which promise in the README has no test?
- **Weight:** what is there that nobody used? Propose removing it.

## 3. Real use

Start from `evidence`: failures by number of sessions, what its hooks did, and
what the user typed. It is a list of leads. A non-zero exit can be the right
answer, and a hook that blocks often can be doing its job; the question is what
the agent or the user had to do next. A plugin that is only a hook has no uses,
only hook actions.

Read around each one that matters: `plugin-tuneup around <file> <time>` with the
file and time that `evidence` printed. Look at what was asked before it and what
the agent or the user did next. `evidence` names the newest case of each kind;
look at two or three more before you say what "usually" happens. If the agent-transcripts plugin is installed, its
`transcript-query` counts across sessions and its `transcript-analyze` reads a
whole one. A session in which someone worked on this plugin is not real use;
`evidence` leaves out the runs of this skill, and `--exclude <session>` the rest.

Look for:

- the user stepping in: a correction, a repeated request, an approval that was
  already given, "what is the status?"
- a workaround: another command after a refusal, a flag that switches a check
  off, the same thing done by hand
- a wait, a retry, a loop
- a time when the plugin should have been used and was not
- what went well and must survive the changes

Count sessions, not lines. One session with thirty failures is one problem.

## 4. Journeys

1. List who comes to the plugin and with what: the first use, the everyday use,
   coming back after a break, something went wrong, many things at once, giving
   up halfway, handing over to a person or another agent. Take them from what
   the user really typed; mark those you only imagine.
2. Walk each through the source, step by step: what the user says, what the
   plugin does, what they see, where they wait, what they must know or decide.
3. Mark each step as smooth, rough or missing. Rough: the user must remember,
   repeat, translate, check or wait. Missing: the journey stops there.
4. For each rough or missing step, ask what the best version would look like,
   then the smallest change that gets most of it. Include features nobody asked
   for when a journey shows the need; name the journey in the item.
5. Check the seams with other plugins and tools the user has: who does what,
   and what is done twice or by nobody.

## 5. Sharing

`show` lists what ties the plugin to one person or machine. For each lead ask:
someone installs this alone, on another machine, with other habits; what breaks?

- **Must fix:** private names, paths, addresses or secrets; a crash without
  the author's setup.
- **Setting:** a habit or a choice (approvals, tools, wording). Give it a
  default that suits a stranger, and let the user say theirs in plain words
  where the model reads it, or in a file outside the plugin.
- **Optional:** another plugin or program. Say what happens without it.
- **Fine:** what every user has, and what the README names as required.
