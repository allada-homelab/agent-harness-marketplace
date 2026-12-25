"""Every setting there is, once. The reader (settings.py, facts.py), `software-factory check`, the settings skill and
`software-factory settings` all use this table: a setting that is not here doesn't exist."""
import json
import os
import re
from collections.abc import Callable
from typing import NamedTuple

VERSION = 1   # of the settings files
REPO = re.compile(r"\*/\*|[\w-]+/[\w.*-]+", re.ASCII)
LABEL = re.compile(r"label:.*\S")
# A deploy is found by how a changed path starts. "/site/", "./site/" and "site/**" would never be found, and the merge
# would deploy without asking.
FOLDER = re.compile(r"(?!\.?/)[^*]+")
PLAIN = re.compile(r"[\w-]+", re.ASCII)
CLONES = re.compile(r"~?/([^*]+/)?(\*|[^*/]+)")
REPOS = 'a list of one or more repos, each "owner/name", "owner/start*" or "owner/*", or "*/*" for every repo'

# The steps of the work, and what the words for each are about.
STEPS = {
    "read": "how a ticket is read in full, with its comments",
    "groom": "where related work is found, before approaches are proposed",
    "pick": "how the approaches are shown to you",
    "start": "what to do when work starts",
    "build": "how to set up, test and prove a change",
    "open": "the pull request: its text, its labels, which bots to call",
    "check": "what must be true before a worker hands its work back",
    "ready": "what you are shown before a pull request leaves draft",
    "ask": "how coworkers are asked for a review",
    "note": "how the state of the work is written back to the ticket",
    "file": "how a ticket is created",
    "land": "what to do before and after a merge",
    "live": "what to say when a merged change runs",
    "tell": "when and how you are told that something waits for you",
    "close": "what is owed when a ticket is done",
    "review-others": "how you review a teammate's pull request",
    "always": "what holds at every step",
}
CAN_BE_OFF = ("groom", "pick", "ask", "note", "file", "live", "tell", "review-others")


class Setting(NamedTuple):
    name: str                      # as written in the file: its heading, then the word before the `=`
    about: str
    values: str                    # what may stand there; also ends the sentence "It takes …" of a mistake
    default: object
    example: str
    loosens: str                   # what gets through, or is no longer shown, and after which change; "" when nothing
    ok: Callable[[object], bool]   # can this value be read?


def is_text(v):
    return isinstance(v, str) and bool(v.strip())


def is_repo(v):
    return isinstance(v, str) and bool(REPO.fullmatch(v))


def is_label(v):
    return isinstance(v, str) and bool(LABEL.fullmatch(v))


def is_repo_or_author(v):
    return is_text(v) and (is_repo(v) if "/" in v else "*" not in v)


def list_of(ok):
    return lambda v: isinstance(v, list) and all(map(ok, v))


def some_of(ok):
    return lambda v: v != [] and list_of(ok)(v)


def is_part(v):
    """The name of a part that is there."""
    from settings import part_folders   # settings.py needs this table, so it can't be loaded before it
    return isinstance(v, str) and v in part_folders()


def is_bots(v):
    return isinstance(v, dict) and all(
        is_text(name) and is_told(bot) and {"by"} <= set(bot) <= {"by", "starts", "call"} and PLAIN.fullmatch(bot["by"])
        for name, bot in v.items())


def is_told(v):
    """{"a check or a folder" = "what to tell you"}"""
    return isinstance(v, dict) and all(is_text(k) and is_text(said) for k, said in v.items())


SETTINGS = (
    Setting(
        "version",
        "For which version of these files yours is written. Each of the two files needs it, above every heading.",
        f"the number {VERSION}",
        None,
        f"version = {VERSION}",
        "",
        lambda v: type(v) is int and v == VERSION),
    Setting(
        "clones",
        "Where the clones of your repos are on your computer. Work on a repo starts from its clone; a repo without one "
        "is cloned into the first of these places. This line stands above every heading, as `version` does.",
        'a list of one or more folders, each starting with "~/" or "/": "~/code/*" for every folder in ~/code, '
        '"~/dotfiles" for that one alone',
        None,
        'clones = ["~/code/*", "~/dotfiles"]',
        "",
        some_of(lambda v: isinstance(v, str) and bool(CLONES.fullmatch(v)))),
    Setting(
        "[groups] <name>",
        "A name of your choice for a set of repos, so that the list can show one set without the others. Without any"
        " group the list shows every repo in which you have an open pull request.",
        REPOS,
        None,
        '[groups]\npersonal = ["octocat/*"]\nwork = ["example/*", "octocat/day-job"]',
        "Take out a repo, or its whole group, and its pull requests disappear from the list, unless no group is left. "
        "Put in a repo, and the steps that [steps] leaves out for this group are left out there too.",
        some_of(is_repo)),
    Setting(
        "[on] groups",
        "The groups whose pull requests the list shows, and whose items are suggested and started by themselves. "
        "Without this line all groups are on.",
        "a list of one or more names that stand under [groups]",
        None,
        '[on]\ngroups = ["personal"]',
        "Take out a name and the pull requests of that group disappear from the list; none of its items is suggested.",
        some_of(is_text)),
    Setting(
        "[on] parts",
        "The parts that are on. A part tells the factory about your tickets, or about what people say to you in a "
        "chat. The parts there are stand below the settings. Without this line none is on.",
        "a list of names of parts, [] for none",
        (),
        '[on]\nparts = ["linear", "slack"]',
        "Take out a part and its tickets or messages are no longer shown, and what it says about your repos no "
        "longer counts.",
        list_of(lambda v: isinstance(v, str) and bool(PLAIN.fullmatch(v)))),
    Setting(
        "[on] leave",
        "Pull requests that are not yours to work on: the list shows them in a part of their own, and one lands only"
        " when you name it.",
        'a list, [] for none; each entry is a repo ("octocat/notes", "octocat/*") or, without a "/", the end of a '
        'name ("(my-bot)"), which means every pull request whose first commit is by an author whose name ends so',
        (),
        '[on]\nleave = ["(my-bot)", "octocat/notes"]',
        'Take out an entry and its pull requests are offered like your own, so "the green ones" lands them too.',
        list_of(is_repo_or_author)),
    Setting(
        "[on] hide",
        "Pull requests the list does not show at all; its first line only says how many they are.",
        'a list, [] for none; each entry is a repo ("octocat/archive", "octocat/*") or, without a "/", the end of a '
        'name ("(noisy-bot)"), which means every pull request whose first commit is by an author whose name ends so',
        (),
        '[on]\nhide = ["(noisy-bot)", "octocat/archive"]',
        "Add an entry and its pull requests disappear from the list, also one that is broken or waits for you.",
        list_of(is_repo_or_author)),
    Setting(
        "[steps] <name>",
        "The steps of the work that are left out in the repos of a group; <name> is that group. A step that is left "
        "out counts as done.",
        f"{{off = [...]}} with any of {', '.join(map(json.dumps, CAN_BE_OFF))}; [] for none",
        None,
        '[steps]\npersonal = {off = ["groom", "pick", "ask"]}',
        'Add a step and nobody does it or tells you that it was skipped: with "pick", work starts without your choice '
        "of an approach.",
        lambda v: isinstance(v, dict) and set(v) == {"off"} and list_of(lambda step: step in CAN_BE_OFF)(v["off"])),
    Setting(
        "[part.*] <name>",
        "What one part has to know, such as the channel it reads. It is handed on to the part as it is; what a part "
        "takes stands in the files of its folder.",
        "whatever the part takes, under a heading with its name; never a password, because these lines are shown",
        None,
        '[part.slack]\nchannel = "C0EXAMPLE"',
        "Change what a part reads, such as its channel, and what it read before is no longer shown.",
        lambda v: True),
    Setting(
        "[[alone]] do",
        "What may happen without asking you. Each [[alone]] heading with its lines is one rule, and there may be "
        "several. What no rule names waits for your yes. Whatever a rule says, so does the merge of a pull request "
        "that is a draft, deploys, asks you something, leaves a step for after its merge, lacks a review its repo "
        "wants, goes into another branch than the default one, brings another one along, is still being worked on, or "
        "changes these settings, and of one on which you or somebody else wrote something, until they approve. So does "
        "work on one that somebody is at work on. A rule for \"land\" on a whole repo covers its hooks, workflows and "
        "permission settings too; one with `only` never does. A rule for \"repair\" also covers a draft, and one that "
        "deploys.",
        'one of "land" (merge a pull request of yours that is approved and green), "repair" (mend one of yours that '
        'you never named: a failed check, a conflict, a review thread in which only bots wrote), "ask" (repeat in the '
        'chat an approval you gave on GitHub), "file" (create a ticket for something found on the way) or '
        '"review-others" (look again at a teammate\'s pull request when its author pushed after your review; only you '
        "see the result)",
        None,
        '[[alone]]\ndo = "repair"\nrepos = ["octocat/*"]\nsaid = "you may fix red checks and conflicts on my PRs"',
        "Add a rule, or mend one that does not count, and what it names happens without asking you.",
        lambda v: v in ("land", "repair", "ask", "file", "review-others")),
    Setting(
        "[[alone]] repos",
        "The repos in which the rule holds.",
        REPOS,
        None,
        '[[alone]]\ndo = "file"\nrepos = ["example/*"]\nsaid = "file a ticket for what you find on the way"',
        "Add a repo and the rule holds there too.",
        some_of(is_repo)),
    Setting(
        "[[alone]] only",
        'For "land", if you like: the rule then covers only a pull request that changes nothing but these. Hooks, '
        "workflows and permission settings among them still wait for your yes.",
        'a list of one or more files ("AGENTS.md") or folders ("docs/"), each written from the top of the repo, '
        'without a "/" in front and without "*"',
        None,
        '[[alone]]\ndo = "land"\nrepos = ["octocat/*"]\nonly = ["docs/", "README.md"]\n'
        'said = "changes to the docs may merge once they are green"',
        "Take it out, or add a file or a folder, and more pull requests land without asking you.",
        some_of(lambda v: isinstance(v, str) and bool(FOLDER.fullmatch(v)))),
    Setting(
        "[[alone]] said",
        "The sentence in which you allowed this, word for word and with its exceptions. Claude reads it again, beside "
        "the change, each time before something happens by this rule.",
        "your own sentence, or that of a written rule you approved",
        None,
        '[[alone]]\ndo = "land"\nrepos = ["octocat/notes"]\n'
        'said = "my notes merge once they are green, unless a change deletes one"',
        "Take out an exception or a condition, and what it held back happens without asking you.",
        is_text),
    Setting(
        "[repo.*] must_run",
        "Checks that must be there and have passed before a pull request counts as green; until then it waits for "
        "them.",
        "a list of whole names of checks, letter for letter as GitHub shows them, [] for none",
        [],
        '[repo."octocat/hello"]\nmust_run = ["test", "lint"]',
        "Take out a check and a pull request can land although that check never ran.",
        list_of(is_text)),
    Setting(
        "[repo.*] start_ci",
        "The label that starts the checks on a draft. While a check that `must_run` names is missing there, the list "
        "says to add this label. Without this line the checks start by themselves.",
        '"label:<name>", with the name of the label as GitHub shows it',
        None,
        '[repo."octocat/hello"]\nstart_ci = "label:run-checks"',
        "",
        is_label),
    Setting(
        "[repo.*] approved_by",
        "What counts as the approval of a pull request: what GitHub says about its reviews, or a label.",
        '"github" (where the repo asks for no review, none is needed) or "label:<name>" (approved while that label '
        "is on)",
        "github",
        '[repo."octocat/hello"]\napproved_by = "label:owner-approved"',
        "Take out the label and a pull request can land without it, in a repo that asks for no review without any "
        "approval; put in a label, and whoever may add it can approve.",
        lambda v: v == "github" or is_label(v)),
    Setting(
        "[repo.*] owed_by",
        "The check whose text says who still has to approve; the list shows that text. It is no test, and it "
        "approves nothing.",
        "the whole name of one check, letter for letter as GitHub shows it",
        None,
        '[repo."octocat/hello"]\nowed_by = "owners"',
        "Name a check here and it no longer has to pass: a pull request can land while it is red.",
        is_text),
    Setting(
        "[repo.*] person_checks",
        "Checks that only a person can clear, and what the list tells you to do about each. The pull request waits for "
        "you until they are green.",
        '{"<whole name of the check>" = "<what you have to do>"}, {} for none',
        {},
        '[repo."octocat/hello"]\nperson_checks = {"UI Review" = "accept the new screenshots"}',
        "",
        is_told),
    Setting(
        "[repo.*] not_ci",
        "Checks that are neither a test nor yours to clear, such as a plan of what would change. While one runs the "
        "pull request waits; when one fails, the list tells you what to read.",
        '{"<how the name of the check starts>" = "<what you have to do when it fails>"}, {} for none',
        {},
        '[repo."octocat/hello"]\nnot_ci = {"plan/" = "read the failed plan"}',
        "Add a check and it no longer counts as a test: when it goes red, it is left for you to read and nobody "
        "repairs it.",
        is_told),
    Setting(
        "[repo.*] before_merge",
        'Something you have to do after the approval and before the merge; the list says it in place of "merge".',
        '{when = "<how the name of a check starts>", unless = "<whole name of a check>", say = "<what you have to '
        'do>"}, all three: you have to do it when a check `when` is there, until the check `unless` has passed',
        None,
        '[repo."octocat/hello"]\nbefore_merge = {when = "plan/", unless = "apply", say = "apply, then merge"}',
        "Take it out and a pull request can land although nobody did this; the list no longer reminds you.",
        lambda v: is_told(v) and set(v) == {"when", "unless", "say"}),
    Setting(
        "[repo.*] bots",
        "Programs that review pull requests in this repo. A worker calls each one that has a `call` on the pull "
        "request it builds, and what each said last is shown with the finished work.",
        '{"<name>" = {by = "<its GitHub account>", starts = "<how its comments start>", call = "<the comment that '
        'asks it for a review>"}}, {} for none. The account stands without "@" and without "[bot]"; `starts` is needed '
        "only where two of them write from one account, `call` only for one that waits to be asked",
        {},
        '[repo."octocat/hello"]\nbots = {"reviewer" = {by = "hubot", starts = "<!-- reviewer", call = "@reviewer"}}',
        "Take out a bot and a worker no longer calls it: you are asked for your yes without what it would have found.",
        is_bots),
    Setting(
        "[repo.*] no_reply",
        "Accounts from which only a program writes, although GitHub shows them as people: their comments need no "
        "answer.",
        'a list of names of GitHub accounts, letter for letter, without "@", [] for none',
        [],
        '[repo."octocat/hello"]\nno_reply = ["hubot"]',
        "Add an account and its comments no longer hold a pull request back: if a person writes from it, you are not"
        " told.",
        list_of(lambda v: isinstance(v, str) and bool(PLAIN.fullmatch(v)))),
    Setting(
        "[repo.*] review",
        "Which pull requests need a review of your own, a run of the dual-agent-pr-review plugin on their present "
        'code. One that lacks it is marked "no review" and is not among "the green ones".',
        '"each" (every change of code that runs, so not of docs or tests alone), "big" (more than 100 changed lines,'
        ' not counting tests, prose and lock files) or "off"',
        "off",
        '[repo."octocat/hello"]\nreview = "big"',
        'With "big", changes of up to 100 lines land without your review and without a word about it; with "off", or'
        " without this line, all do.",
        lambda v: v in ("each", "big", "off")),
    Setting(
        "[repo.*] ask",
        "The part through which people are asked to review your pull requests.",
        '"off", or the name of a part there is, such as "slack"',
        "off",
        '[repo."octocat/hello"]\nask = "slack"',
        "Name a part, and your yes to a finished draft also asks people there for a review.",
        lambda v: v == "off" or is_part(v)),
    Setting(
        "[repo.*] deploys",
        "What a merge changes that is running, such as a site or a service: the pull request is marked with it, and "
        "lands only when you agreed to that deploy too. A file .agents/deploys-on-merge in the repo itself says it "
        "for the whole repo, and counts whatever stands here.",
        'a few words when any merge deploys, or {"<how a changed path starts>" = "<what it deploys>"}, without a "/"'
        ' in front and without "*"; {} for nothing',
        {},
        '[repo."octocat/hello"]\ndeploys = {"site/" = "the public blog"}',
        "Take it out, or one of its folders, and such a merge deploys without asking you: the mark is gone, and a "
        "yes to the merge is enough.",
        lambda v: is_text(v) or is_told(v) and all(map(FOLDER.fullmatch, v))),
    Setting(
        "[repo.*] shared",
        "Files that most changes touch, such as a changelog. When one of them has changed on the default branch, the "
        "checks of a pull request that touches it too still count.",
        'a list of whole paths of files from the top of the repo, without a "/" in front and without "*", [] for none',
        [],
        '[repo."octocat/hello"]\nshared = ["CHANGELOG.md"]',
        "Add a file and a pull request can land on checks that ran before somebody else changed that file.",
        list_of(lambda v: isinstance(v, str) and bool(FOLDER.fullmatch(v)) and not v.endswith("/"))),
    Setting(
        "[repo.*] live",
        "The part that can tell whether a merged change of this repo runs yet.",
        "the name of a part there is",
        None,
        '[repo."octocat/hello"]\nlive = "my-deploys"',
        "Take it out and you are no longer told when a merged change runs, or that its deploy failed.",
        is_part),
)

# Not a line in a file but a file of its own, so it is no part of SETTINGS.
WORDS = Setting(
    "words/<name>/<step>.md",
    "Your own words for a step of the work: what Claude has to do or to know there, beside what the plugin itself "
    "says. Where the two differ, yours win. Each is a file of its own, in the folder in which the two files stand; "
    "<name> is one of your groups, or `all` for every repo.",
    "text, as you would say it. In build, open and check, a line that starts with `- [ ] ` has to be answered by the "
    "worker before it hands its work back: done, or skipped and why",
    None,
    "words/personal/check.md, with the line\n- [ ] update the changelog",
    "Take out what your words ask for, or write that something may be left out, and it is no longer done. Words can't "
    "say what may happen without asking you: only [[alone]] does.",
    is_text)

HOW = """\
The settings of software-factory stand in two text files (TOML): user.toml for all your computers, account.toml for this
account. Neither has to be there; where they belong stands at the end.
- The first line of a file is `version = 1`, above every heading.
- A heading, such as [on] or [repo."octocat/hello"], stands once in a file: a new line goes under the one that is there.
  Only [[alone]] stands there once for each rule, and the rules of both files count.
- [repo."owner/name"] is about one repo, [repo."owner/*"] about all of an owner, [repo."*/*"] about every repo. The
  quotes are needed. Inside a file an exact name wins over a pattern, and of two patterns the lower one wins.
- A line in account.toml wins over the same line in user.toml, and takes its place whole: lists are not joined.
- What stands in {} stays on one line.
- Under "Now" stands each line that counts today, with its file; of two about the same thing the lower one wins.
- To take a setting out, delete its line, and its heading when nothing is left below it.
- A line with a mistake counts as not there, and is named on top of the list until it is mended. In a rule under
  [[alone]] one mistake takes the whole rule out."""


def under(heading):
    """The settings below a heading, by the word before the `=`: under("[on]")["leave"]."""
    return {s.name.rpartition(" ")[2]: s for s in SETTINGS if s.name.rpartition(" ")[0] == heading}


def toml(value):
    """A value as it is written in a file."""
    if isinstance(value, dict):
        return "{" + ", ".join(line(k, v) for k, v in value.items()) + "}"
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(map(toml, value)) + "]"
    return json.dumps(value, ensure_ascii=False, default=str)


def line(word, value):
    return f"{word if PLAIN.fullmatch(word) else toml(word)} = {toml(value)}"


def fault(place, heading, word, value):
    """What is wrong with one line below a heading ("" for the top of the file), or ""."""
    known = under(heading)
    setting = known.get(word) or known.get("<name>")
    if not setting:
        names = known if heading else dict.fromkeys(s.name.split()[0] for s in SETTINGS)
        return f"{place}: there is no setting `{word}`, only {', '.join(names)}"
    return "" if setting.ok(value) else f"{place}: `{line(word, value)}` does not count. It takes {setting.values}"


def text(settings, repo=None):
    """For `software-factory settings`: all there is to know to write a correct line. With a repo: what holds there."""
    import facts   # facts.py and settings.py need the table above, so they can't be loaded before it
    import parts
    from settings import FILES, about, folder, part_folders
    if repo and (not is_repo(repo) or "*" in repo):
        return f"{repo} is not the name of a repo: write owner/name, such as octocat/hello"
    paths = {file: folder() / file for file in FILES}
    facts_of = {f"parts/{name}/repos.toml": path / "repos.toml" for name, path in part_folders().items()
                if (path / "repos.toml").exists()}
    mistakes = parts.mistakes(settings)
    if repo:
        mistakes = about(repo, mistakes)
        blocks = ["\n".join(_repo(repo, settings, facts.held(repo, settings)[0]))]
    else:
        blocks = [HOW, *("\n".join(_setting(s, _now(s, settings))) for s in SETTINGS),
                  "\n".join(_words(settings)), "\n".join(_parts(settings))]
    if mistakes:
        blocks.append("\n".join(["Mistakes, to be mended. Until then nothing happens without asking you: in the repos "
                                 "that one names, or in all when it names none.", *(f"- {m.text}" for m in mistakes)]))
    places = [f"{file}: {path}{_link(path)}{'' if os.path.exists(path) else ' (not there yet)'}"
              for file, path in (paths | facts_of).items()]
    return "\n\n".join([*blocks, "\n".join(["The files:", *places])])


def _link(path):
    real = os.path.realpath(path)
    return "" if real == os.path.abspath(path) else f", a link to {real}"


def _words(settings):
    yield from _setting(WORDS, [f"{path}{_link(path)}" for path in settings.words.values()])
    yield "  The steps:"
    yield from (f"    {step}: {what}" for step, what in STEPS.items())


def _parts(settings):
    from settings import part_folders, toml_of
    yield "The parts there are:"
    for name, path in part_folders().items():
        about = (toml_of(f"{name}/part.toml", path / "part.toml")[0] or {}).get("about", "it doesn't say what it does")
        yield f"- {name} ({'on' if name in settings.parts else 'off'}): {about}. Its folder: {path}{_link(path)}"


def _setting(s, now):
    yield s.name
    yield f"  What it does: {s.about}"
    yield f"  Takes: {s.values}"
    yield f"  Default: {toml(s.default) if s.default else 'none'}"
    yield "  Example:"
    yield from (f"    {row}" for row in s.example.splitlines())
    yield f"  Lets more through: {s.loosens or 'no change of it does'}"
    yield "  Now: " + ("\n       ".join(now) or "not set")


def _now(s, settings):
    """The lines about a setting that count today, each with its file, the weakest first."""
    heading, _, word = s.name.rpartition(" ")
    if heading == "[repo.*]":
        return [f"[repo.{toml(repo)}] {line(word, facts[word])}   {file}"
                for file, tables in settings.tables for repo, facts in tables.items()
                if word in facts and s.ok(facts[word])]
    if heading == "[[alone]]":
        return [f"{line(word, value)}   rule {rule.n} of {rule.file}" for rule in settings.alone
                if (value := getattr(rule, word))]
    if heading == "[part.*]":
        return [f"[part.{name}] {line(key, value)}   {file}" for file, head, name, its in settings.lines
                if head == heading for key, value in its.items()]
    return [f"{line(key, value)}   {file}" for file, head, key, value in settings.lines
            if head == heading and word in (key, "<name>")]


def _repo(repo, settings, held):
    from settings import fits
    groups = [f"{name} ({'on' if name in settings.on else 'off'})" for name, repos in settings.groups.items()
              if fits(repo, repos)]
    yield repo
    yield f"Groups: {', '.join(groups) or 'none'}"
    if fits(repo, settings.hide):
        yield "On the list: no, [on] hide names it"
    else:
        yield "On the list: " + ("yes" if settings.lists(repo) else "no, it is in no group that is on")
    yield "Left alone: " + ("yes, [on] leave names it" if fits(repo, settings.leave) else "no")
    yield f"Steps left out: {', '.join(settings.off(repo)) or 'none'}"
    words = [f"{name}/{step}.md" for name, step in settings.words
             if name == "all" or fits(repo, settings.groups.get(name, ()))]
    yield f"Your own words: {', '.join(words) or 'none'}"
    alone = [rule for rule in settings.alone if fits(repo, rule.repos)]
    for rule in alone:
        only = f", when nothing but {', '.join(rule.only)} changes" if rule.only else ""
        yield f"Without asking you: {rule.do}{only}, because you said {toml(rule.said)}   rule {rule.n} of {rule.file}"
    if not alone:
        yield "Without asking you: nothing"
    for word, s in under("[repo.*]").items():
        if word in held:
            value, file, name = held[word]
            yield f"{line(word, value)}   {file}, [repo.{toml(name)}]"
        else:
            yield f"{line(word, s.default)}   the default" if s.default else f"{word}: not set"
    yield "If the repo itself has a file .agents/deploys-on-merge, that counts and not the line `deploys`."
