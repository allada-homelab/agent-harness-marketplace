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
        "[groups] <name>",
        "A name of your choice for a set of repos, so that the list can show one set without the others. Without any"
        " group the list shows every repo in which you have an open pull request.",
        'a list of one or more repos, each "owner/name", "owner/start*" or "owner/*", or "*/*" for every repo',
        None,
        '[groups]\npersonal = ["octocat/*"]\nwork = ["example/*", "octocat/day-job"]',
        "Take out a repo, or its whole group, and its pull requests disappear from the list, unless no group is left.",
        some_of(is_repo)),
    Setting(
        "[on] groups",
        "The groups whose pull requests the list shows. Without this line all groups are on.",
        "a list of one or more names that stand under [groups]",
        None,
        '[on]\ngroups = ["personal"]',
        "Take out a name and the pull requests of that group disappear from the list.",
        some_of(is_text)),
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
)

HOW = """\
The settings of software-factory stand in two text files (TOML): user.toml for all your computers, account.toml for this
account. Neither has to be there; where they belong stands at the end.
- The first line of a file is `version = 1`, above every heading.
- A heading, such as [on] or [repo."octocat/hello"], stands once in a file: a new line goes under the one that is there.
- [repo."owner/name"] is about one repo, [repo."owner/*"] about all of an owner, [repo."*/*"] about every repo. The
  quotes are needed. Inside a file an exact name wins over a pattern, and of two patterns the lower one wins.
- A line in account.toml wins over the same line in user.toml, and takes its place whole: lists are not joined.
- What stands in {} stays on one line.
- Under "Now" stands each line that counts today, with its file; of two about the same thing the lower one wins.
- To take a setting out, delete its line, and its heading when nothing is left below it.
- A line with a mistake counts as not there, and is named on top of the list until it is mended."""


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
    from settings import FILES, folder
    if repo and (not is_repo(repo) or "*" in repo):
        return f"{repo} is not the name of a repo: write owner/name, such as octocat/hello"
    paths, link = {file: folder() / file for file in FILES}, {}
    for file, path in paths.items():
        real = os.path.realpath(path)
        link[file] = "" if real == os.path.abspath(path) else f", a link to {real}"
    if repo:
        held, wrong = facts.held(repo, settings)
        blocks = ["\n".join(_repo(repo, settings, held, link))]
    else:
        wrong = [m.text for m in facts.mistakes(settings)]
        blocks = [HOW, *("\n".join(_setting(s, _now(s, settings, link))) for s in SETTINGS)]
    if wrong := [*(m.text for m in settings.mistakes), *wrong]:
        blocks.append("\n".join(["Mistakes, to be mended:", *(f"- {said}" for said in wrong)]))
    places = [f"{file}: {path}{link[file]}{'' if os.path.exists(path) else ' (not there yet)'}"
              for file, path in paths.items()]
    return "\n\n".join([*blocks, "\n".join(["The files:", *places])])


def _setting(s, now):
    yield s.name
    yield f"  What it does: {s.about}"
    yield f"  Takes: {s.values}"
    yield f"  Default: {toml(s.default) if s.default else 'none'}"
    yield "  Example:"
    yield from (f"    {row}" for row in s.example.splitlines())
    yield f"  Lets more through: {s.loosens or 'no change of it does'}"
    yield "  Now: " + ("\n       ".join(now) or "not set")


def _now(s, settings, link):
    """The lines about a setting that count today, each with its file, the weakest first."""
    heading, _, word = s.name.rpartition(" ")
    if heading == "[repo.*]":
        return [f"[repo.{toml(repo)}] {line(word, facts[word])}   {file}{link[file]}"
                for file, tables in settings.tables for repo, facts in tables.items()
                if word in facts and s.ok(facts[word])]
    return [f"{line(key, value)}   {file}{link[file]}" for file, head, key, value in settings.lines
            if head == heading and word in (key, "<name>")]


def _repo(repo, settings, held, link):
    from settings import fits
    groups = [f"{name} ({'on' if name in settings.on else 'off'})" for name, repos in settings.groups.items()
              if fits(repo, repos)]
    shown = settings.patterns()
    yield repo
    yield f"Groups: {', '.join(groups) or 'none'}"
    if fits(repo, settings.hide):
        yield "On the list: no, [on] hide names it"
    else:
        yield "On the list: " + ("yes" if not shown or fits(repo, shown) else "no, it is in no group that is on")
    yield "Left alone: " + ("yes, [on] leave names it" if fits(repo, settings.leave) else "no")
    for word, s in under("[repo.*]").items():
        if word in held:
            value, file, name = held[word]
            yield f"{line(word, value)}   {file}{link[file]}, [repo.{toml(name)}]"
        else:
            yield f"{line(word, s.default)}   the default" if s.default else f"{word}: not set"
    yield "If the repo itself has a file .agents/deploys-on-merge, that counts and not the line `deploys`."
