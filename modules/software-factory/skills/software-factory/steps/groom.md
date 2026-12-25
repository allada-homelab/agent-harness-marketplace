# groom: study an item, and return a brief

From this brief the user picks an approach, before anyone writes code. You only read: no edits, no branch, no PR,
nothing written to a tracker or a chat.

**A small item gets a small brief.** When it names the file and the fix, or the fix is one obvious change in one file:
do step 1, read that file and its tests, and return the brief with one approach, marked `single approach`. Do every step
when the change crosses services, touches a migration, auth, data or a public API, even if the item names the fix, or
when the item leaves the approach open. For a draft that nobody picked an approach for: what the draft does, and what is
left.

1. **Look around it: is it covered already, and how were problems like it solved?** Take what it belongs to, such as a
   project or a parent, whether that already sets the approach, and what must land first. Then search by symptom, not by
   key, for items and PRs of anyone, open and done, with 3 short queries: the symptom, the component, the error text.
   With `gh`: open PRs that touch the same files. With `switchboard find <key>`: a session already on it without a PR.
   - Open and about the same thing: a duplicate. Say so first; approach A becomes "fold into <url>". The item's own open
     PR is none: approach A becomes "finish <url>", with what it lacks.
   - Solved: for the one to three closest, read the merged change and its review threads, and look for a later fix or
     revert of the same lines (`git log -L`, or `git log -- <path>`, at the fetched default branch). Take what they
     changed, what the review pushed back on, and whether it held. "Do it like X" in the item is a claim: check X's code
     before you build on it.
2. **Read the code** at the fetched default branch: what the change touches and one level out (callers, users, tests),
   the guides that the repo has for those paths, and who owns them.
3. **Size it, then close the unknowns.** For a bug, first count who it hits, and say so under `Needs you` when it hits
   nobody. Then follow each unknown (code, docs, git history, data) until it is a fact with its source. For one that you
   can't close, say what would settle it and who can.
4. **Weigh the approaches and recommend one.** A is always the one that does least: the smallest change that meets the
   acceptance criteria, or "no code: close, or fold into <url>" when step 1 found it covered. Add one or two real
   alternatives; one that copies a solved case says which. Recommend the simplest one that is fully correct.
5. **Try it before the user picks it.** Name the one assumption that it fails without, and test that with a small
   script, query plan or test run at the size production has, in the scratchpad and never in the repo. An approach that
   nobody tried at the real size once had to be picked twice. If you can't test it, the brief says that the pick waits
   on it.
6. **Imagine that it shipped and failed:** the most likely cause, the constraint nobody confirmed, the question the user
   is not asking.
7. **Have it attacked.** Start one agent (`subagent_type: "general-purpose"`, `model: "opus"`) and wait for it. Its
   prompt: "Run `software-factory words attack` and do what it says", the item's text and your draft brief, and nothing
   about what you expect. Check each finding at its source, then change the brief or answer it. When the recommendation
   changes, do step 5 for the new one. One round only: what is open after it goes into the brief, for the user to judge.

**An item without code** asks for research and a procedure. Skip the approaches and the brief, and return its new text,
which the main session writes: one procedure, each step checked against its source; a table of facts with their sources
at the end; the open questions.

**An ask without an item:** put the text for a new one on top of the brief: where it goes, its title, and the ask in one
line.

**Return this brief and nothing else:**

```
**Factory brief** <key>
Recommended: <letter> <name>, <size>: <why, in one line>. If not A: what A fails.
Options: A <name> (<size, risk>) | B <name> (<size, risk>), or "single approach"
Needs you: <a question that changes which one wins> | only the pick | nothing: single approach, no risk area
Attacked: <verdict; what it changed, and what is still open> | not run: single approach
--- detail ---
Ask: <two sentences>
Around it: <what it belongs to, related items and PRs; duplicates: none | url>
Solved before: <url: what they did, whether it held, what this copies or avoids>, one per line | nothing close (<the queries>)
Facts: <fact (source)>, one per line
Tested: <the assumption, how, at what size, the result> | not tested: <why, and what the pick waits on>
Still unknown: <what would settle it, and who>
If it fails: <the most likely cause · the constraint nobody confirmed · the question not asked>
Approaches, each: <what changes · touch: path:symbol and its tests · what it could break and for whom · reviewers · what is left out>
Gaps: <outside this item, each with: what somebody does and `file:line`, what goes wrong, how sure, how big the fix is; or none>
Risk areas: <migration | auth | data | public API it reaches, or none>
Acceptance criteria: <what can be checked, each with its proof: tests | API | browser and flag states>
```

`Risk areas` counts what the change reaches, not only the files it edits: a schema or stored data, who may see or do
something, a write to or delete of customers' data, or any change to a field, webhook or tool of an interface that
others call, even when only your own frontend is known to use it.
