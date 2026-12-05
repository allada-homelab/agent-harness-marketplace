# okf-wiki on open models: the strict rules

Read this when you are not Claude: on pi, on dsh, or on any open-weights model. These rules
replace judgment calls in the other okf-wiki files with checks you run. Where this file is
stricter than another okf-wiki file, this file wins. Follow every rule. Do not skip a rule
because a concept "seems fine".

## Rule 0: when in doubt, DROP

A missing concept costs little. A wrong or duplicate concept costs every future session.
If any check below fails or you cannot run it, the verdict is DROP. Never land a concept to
reach a count the user asked for: "up to N" is a ceiling, not a target. In past ingests, most
candidates failed these checks. If more than half of your candidates pass, run the checks
again on the ones that passed.

## Rule 1: grep before you propose or write

For every candidate, pick two or three key terms from the claim (a symbol, a config key, an
error string, a product name) and one plain-words phrase a person would write for the same idea
("edit manually", "bytes per token", "runs nightly"). Run this one command, from the repository
root, with the file you would anchor on:

```
python3 <okf> dupcheck --anchor <the file you would anchor on> '<term1>' '<term2>' '<plain-words phrase>'
```

Each term is 1 to 3 words: a term is matched literally, so a sentence never matches and reads as
clean (dupcheck refuses one). The anchor is the code or config file that does the thing, never a
doc (Rule 6). When the last line says `hits`, the result is not clean: read every hit, and a
`term '<t>': 0 lines` line means that term needs a shorter or different spelling.

It searches the anchor file (printing the three lines above each hit, where the comment
usually is), every `*.md`, `*.rst` and `*.txt` file including the other concepts, `tests/`,
`.github/`, `.pre-commit-config.yaml`, `justfile` and `Makefile`. Do not replace it with your
own grep: in past ingests explorers grepped the docs and skipped the anchor file, and most
surviving duplicates were in a comment beside the code there. A hit in `tests/` or CI config
means a check already enforces the rule (Rule 2). An update to an existing concept is a
candidate too: run these rules on the text you add, not only on new concepts.

Then read the anchor file itself from the top: its header comment and the keys around the
symbol. A workflow's `on:` block that already shows it runs nightly states the claim too.

Read every hit. The candidate is a DROP when any hit states the same fact, even partly and
even without the reason. These all count as repository text: `docs/` (decision logs, ADRs,
tickets, plans, runbooks, e2e results), README, CONTRIBUTING, CHANGELOG, HANDOFF and
checklist files, skills under `.agents/` or `.claude/`, and comments or docstrings in the
code. "The doc states the conclusion but not the reason" is not an exception when any repo
file holds the reason. Run the grep for the reason's terms too.

## Rule 2: the candidate must be live and actionable

DROP the candidate when any of these is true:

- It describes a bug that is fixed and covered by a test, and no decision is left to keep.
- It says that a doc is stale or wrong, or that two docs contradict each other or "never
  reconcile". Fixing the doc is the right action, so report it to the user in one line instead
  of writing a concept. Before you report it, read the docs' other sections: they often
  reconcile the two already.
- It is about another repository's files (a plugin, a submodule, an upstream project) that
  nobody editing this repository can change.
- It depends on a number that changes with each release: an image size, a count of repos, a
  version "at time of writing".
- Its advice is generic ("re-check comments when X changes") and names no file, key or
  command.
- A CI check already fails loudly with a message that says what to do.
- A test already fails when someone breaks the rule (for example, a test asserts the log level
  or the error text). The test is the guard; a concept adds nothing.
- It is a policy you inferred from a few commits ("we always raise the floor"), and no doc or
  commit message states the policy. Run `git log --oneline --grep '<term>'` for a commit that
  did the opposite; one counterexample is a DROP.
- It records a one-time event (a past merge conflict, a migration already done, a failure that a
  dependency bump fixed and the lockfile now carries) and no rule is left that a future change
  could break.
- It is general knowledge about a language, library or tool (a Gomega, bash, Go or Python
  rule that its own docs state) and this repo adds no twist. Keep it only when the concept
  names the repo's file, value or command that makes the rule matter here, and the code
  near that spot does not already show the pattern. Test: would the claim's sentence be true
  in every repository that uses the tool ("Docker named volumes are created root-owned",
  "`copier update --data` sets an answer")? Then it is general knowledge: DROP.

## Rule 3: every source must state the claim

For each commit or PR you cite, run `git show <sha>` or `gh pr view <n> --json title,body`
now. Copy the exact sentence you rely on into your notes. If you cannot copy a sentence that
states the claim, remove that source. If no source is left, the claim is inferred: tag it
`inferred:`, and if the concept depends on it, DROP the concept. Never cite a PR from memory
of a list of PRs.

When the claim is that a tool, hook, script or command in this repository does or does not
do something, run it on a small input and copy the output. A commit message that mentions the
behaviour can be read backwards; the run cannot. If you cannot run it, DROP. Put the command and
its output in the concept's Example: "reproduced in a scratch repo" with no command is a claim
nobody can re-run, so a reviewer must treat it as `inferred:`.

A PR merged into another branch (a stacked PR) may never have reached the default branch. For
each PR, `gh pr view <n> --json baseRefName,mergeCommit`; when the base is not the default branch,
check that the code it describes is in the tree today, and DROP what is not. For a commit,
`git merge-base --is-ancestor <sha> origin/<default branch>` must succeed.

A commit or PR describes the repository as it was then. Check every version, count, path and
"matches X" claim against the current tree before you write it; drop what is no longer true.

If you run a command to reproduce a behaviour and its output disagrees with a source, the
output wins. Write what the output shows, or DROP. Advice you made up yourself ("re-run once
the pods are back") is `inferred:`; label it so or leave it out.

Write each source `resource` as `commit:<sha>` for a commit in this repository, or a full
URL for a PR or for a commit in any other repository (a submodule, an upstream project).
`okf.py validate` errors on a `commit:<sha>` this repository does not contain.

## Rule 4: copy, never retype

Code, config lines, commands and error text in a concept must be copied from the file or the
command output, for example with `sed -n '<a>,<b>p' <file>`. Do not type them from memory.
Do not paraphrase a snippet and present it as code.

## Rule 5: write no filler

These phrases are forbidden in a concept: "version not recorded", "cause unconfirmed", "not
confirmed durable", "at time of writing", "nothing in the repo records this", "may change in
the future". If the concept needs a hedge to be true, it fails Rule 0: DROP it.

Write only the sections the concept's type has (`Rejected alternatives` belongs to `decision`
alone). A decision whose evidence records no alternative gets "none recorded" in that section;
never invent one, and never add the section to another type. The same holds for every sentence
in Why, Symptom and Example: a consequence ("the first start fails", "it would double-start")
that no source states and no command you ran showed is invented. Label it `inferred:` or cut it.

## Rule 6: anchor on the claim's literal

The Verify anchor must sit in the code, config or artifact that does the thing, not in a doc
that describes it, and must be the exact text the claim depends on: the config value, the function
that does the thing, or a regex with an exact count (`/package-ecosystem: "docker"/ => 0`).
Never anchor on one common word (`before`, `include_`, `replace`, `dependencies`). If the
claim is that something is absent, use a `=> 0` regex.

## Rule 7: verification pass (ingest)

When you verify concepts another agent wrote, start each verdict at DROP. Change it to KEEP
only when you ran Rules 1 to 6 on the concept and each check passed. Return one block per
concept and nothing else:

```
<id>: KEEP | FIX | DROP
dupcheck: <the `okf.py dupcheck --anchor` command from Rule 1> -> <"clean", or the file:line that states it>
sources: <each source -> the copied sentence, or "missing">
anchor: <anchor> -> <"specific" or "vacuous">
fix: <exact change, only for FIX>
```

A verdict without the dupcheck line and the sources line is invalid. Redo it.
