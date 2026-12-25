"""Reads the user's two settings files, what their parts say about repos, and which words of their own they have for the
steps. table.py declares what may stand there. A line with a mistake counts as not there, and in a file that can't be
read nothing counts. Each is named, with its place."""
import os
import tomllib
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from pathlib import Path
from typing import NamedTuple

import table

FILES = ("user.toml", "account.toml")   # a line of the second wins over the same line of the first


class Mistake(NamedTuple):
    text: str
    repos: tuple[str, ...] | None   # the names or patterns it is about; None: everything
    lands: bool = False             # whether the user's own yes counts all the same: their words change no fact


class Rule(NamedTuple):
    """One thing that may happen without asking the user; alone.py says whether it does."""
    do: str
    repos: tuple[str, ...]
    only: tuple[str, ...]   # a change to nothing but these files and folders; () for any change
    said: str               # the user's own sentence
    file: str
    n: int                  # the first, second … rule of that file


@dataclass(frozen=True)
class Settings:
    groups: dict[str, tuple[str, ...]]
    on: tuple[str, ...]
    leave: tuple[str, ...]
    hide: tuple[str, ...]
    tables: tuple[tuple[str, dict], ...]   # (file, its [repo.*] tables), weakest first: patterns before exact names
    mistakes: tuple[Mistake, ...]          # without those inside the [repo.*] tables: facts.mistakes finds them
    lines: tuple[tuple, ...]               # (file, heading, word, value) of the other lines that count, for table.text
    clones: tuple[str, ...] = ()           # "/Users/mona/code/*", "/Users/mona/dotfiles"
    parts: tuple[str, ...] = ()            # the names of those that are on, also of one that is not there
    part: dict[str, dict] = field(default_factory=dict)                # {name of a part: its own settings}
    steps: dict[str, tuple[str, ...]] = field(default_factory=dict)    # {group: the steps that are left out}
    alone: tuple[Rule, ...] = ()
    words: dict[tuple[str, str], Path] = field(default_factory=dict)   # {(group or "all", step): the user's own file}

    def patterns(self, group=None):
        """The repos of a group, or of all groups that are on. () means every repo."""
        names = [group] if group else self.on
        return tuple(dict.fromkeys(repo for name in names for repo in self.groups[name]))

    def lists(self, repo):
        """Whether the repo is in a group that is on. None, for an item that names no repo, is in none that is off."""
        listed = self.patterns()
        return not (repo and listed) or fits(repo, listed)

    def off(self, repo):
        """The steps that are left out for a repo. One of its groups that says so is enough."""
        out = {step for name, steps in self.steps.items() if fits(repo, self.groups.get(name, ())) for step in steps}
        return tuple(step for step in table.STEPS if step in out)


def folder():
    return Path(os.environ.get("SOFTWARE_FACTORY_CONFIG") or Path.home() / ".config/software-factory")


def state():
    """The folder for what the plugin itself writes: the lists it showed, the user's answers, the day's nudge."""
    return Path(os.environ.get("SOFTWARE_FACTORY_STATE") or Path.home() / ".local" / "state" / "software-factory")


def part_folders():
    """{name: folder} of every part there is, on or not: the plugin's, and the user's own, which wins over one of the
    same name."""
    ours = Path(__file__).resolve().parent.parent / "parts"
    return {path.name: path for home in (ours, folder() / "parts") for path in sorted(home.glob("*"))
            if path.is_dir() or path.is_symlink()}   # a link to nothing must not bring the plugin's back


def fits(repo, patterns):
    """Whether `repo` is one of these. Without patterns it is not."""
    return any(fnmatchcase(repo.lower(), pattern.lower()) for pattern in patterns)


def about(repo, mistakes):
    """Those of these mistakes that are about `repo`, or about everything."""
    return [m for m in mistakes if m.repos is None or fits(repo, m.repos)]


def scope(patterns):
    """These repos for a GitHub search; "" for every repo. A search doesn't know the start of a name, so such a pattern
    takes in all of its owner."""
    if "*/*" in patterns:
        return ""
    return " ".join(dict.fromkeys(f"org:{p.split('/')[0]}" if "*" in p else f"repo:{p}" for p in patterns))


def load():
    found, wrong, lines = {}, [], []
    for file in FILES:
        found[file], fault = _read(file, folder() / file)
        wrong += [fault] if fault else []
    # Also a group whose own line can't be read: `[on] groups` may name it, or one mistake would be told as two.
    named = {group: None for sections in found.values() for group in sections["[groups]"]}
    part, alone, not_rules, tables = {}, [], [], []
    for file, sections in found.items():
        for heading in ("", "[groups]", "[on]", "[steps]"):
            for word, value in sections[heading].items():
                if fault := _fault(file, heading, word, value, named):
                    wrong.append(fault)
                else:
                    lines.append((file, heading, word, value))
        for name, its in sections["[part]"].items():
            if table.PLAIN.fullmatch(name) and isinstance(its, dict):
                part[name] = {**part.get(name, {}), **its}
                lines.append((file, "[part.*]", name, its))
            else:
                wrong.append(f"{file}: [part.{table.toml(name)}] is about no part. Write [part.<its name>], with its "
                             "lines below it")
        for n, its in enumerate(sections["alone"], 1):
            rule, faults = _rule(file, n, its)
            alone += [rule] if rule else []
            not_rules += faults
        tables.append((file, _repos(file, sections["[repo]"], wrong)))
    holds = {"": {}, "[groups]": {}, "[steps]": {},
             "[on]": {word: setting.default for word, setting in table.under("[on]").items()}}
    for _, heading, word, value in lines:   # those of account.toml come last and win
        if heading in holds:
            holds[heading][word] = tuple(value) if isinstance(value, list) else value
    groups, on, steps = holds["[groups]"], holds["[on]"], holds["[steps]"]
    parts = tuple(dict.fromkeys(on["parts"]))
    tables, (words, unread) = [*_of_parts(parts, wrong), *tables], _words(named)
    return Settings(groups=groups, on=tuple(g for g in on["groups"] or groups if g in groups), leave=on["leave"],
                    hide=on["hide"], tables=tuple(tables),
                    mistakes=(*(Mistake(said, None) for said in wrong), *not_rules, *unread), lines=tuple(lines),
                    clones=tuple(map(os.path.expanduser, holds[""].get("clones", ()))), parts=parts, part=part,
                    steps={group: tuple(value["off"]) for group, value in steps.items()}, alone=tuple(alone),
                    words=words)


def _read(file, path):
    """(the lines of a file by heading, "" for those above every heading, and the rules under "alone"; why it can't be
    read, or ""). A file that is not there is empty."""
    sections = {"": {}, "[groups]": {}, "[on]": {}, "[steps]": {}, "[part]": {}, "[repo]": {}, "alone": []}
    whole, fault = toml_of(file, path)
    if whole is None:
        return sections, fault
    for word, value in {**({"version": None} if file in FILES else {}), **whole}.items():
        if f"[{word}]" in sections and isinstance(value, dict):
            sections[f"[{word}]"] = value
        elif word == "alone" and isinstance(value, list) and all(isinstance(rule, dict) for rule in value):
            sections["alone"] = value
        else:
            sections[""][word] = value
    return sections, ""


def toml_of(file, path):
    """(what the TOML file at `path` holds, or None; why it can't be read, or "" also when it is not there). `file` is
    what the user knows it by."""
    try:
        return tomllib.loads(path.read_text(encoding="utf-8")), ""
    except FileNotFoundError:
        if any(p.is_symlink() and not p.exists() for p in (path, path.parent)):
            return None, f"{file} can't be read: it is a link to {path.resolve()}, which is not there"
        return None, ""
    except (OSError, ValueError) as e:
        return None, f"{file} can't be read, so nothing in it counts: {e}"


def _fault(file, heading, word, value, named):
    """What is wrong with a line that is not about a repo, or ""."""
    place = f"{file}, {heading}" if heading else file
    fault = table.fault(place, heading, word, value)
    if fault and (heading, word) == ("", "version"):
        if isinstance(value, int) and value > table.VERSION:
            return (f"{place}: `version = {value}` is written for a newer factory, so not all of it may count: update "
                    "the software-factory plugin")
        return f"{place}: its first line has to be `version = {table.VERSION}`"
    groups = value if (heading, word) == ("[on]", "groups") else [word] if heading == "[steps]" else []
    if not fault and (strange := [g for g in groups if g not in named]):
        return (f"{place}: `{table.line(word, value)}` does not count. Under [groups] there is no "
                f"{' or '.join(strange)}, only {', '.join(named) or 'nothing'}")
    return fault


def _rule(file, n, lines):
    """(a rule under [[alone]], []), or (None, what is wrong with it): one mistake, and nothing happens by it."""
    place, known = f"{file}, [[alone]] rule {n} does not count", table.under("[[alone]]")
    wrong = [fault for word, value in lines.items() if (fault := table.fault(place, "[[alone]]", word, value))]
    wrong += [f"{place}: it has no `{word}`" for word in ("do", "repos", "said") if word not in lines]
    if "only" in lines and known["do"].ok(lines.get("do")) and lines["do"] != "land":
        wrong.append(f'{place}: `only` goes with `do = "land"`, not with `{table.line("do", lines["do"])}`')
    repos = tuple(lines["repos"]) if known["repos"].ok(lines.get("repos")) else None
    if wrong:
        return None, [Mistake(said, repos) for said in wrong]
    return Rule(lines["do"], repos, tuple(lines.get("only", ())), lines["said"], file, n), []


def _repos(file, tables, wrong):
    """The [repo.*] tables of a file that are about a repo, patterns before exact names. The others go to `wrong`."""
    repos = {}
    for name, facts in sorted(tables.items(), key=lambda item: "*" not in item[0]):
        if table.is_repo(name) and isinstance(facts, dict):
            repos[name] = facts
        else:
            wrong.append(f"{file}: [repo.{table.toml(name)}] is about no repo. Write [repo.\"owner/name\"] or "
                         "[repo.\"owner/*\"], with its lines below it")
    return repos


def _of_parts(parts, wrong):
    """(file, its [repo.*] tables) of each of these parts. parts.py says when one of them is not there."""
    there = part_folders()
    for name in (name for name in parts if name in there and there[name].is_dir()):
        file = f"parts/{name}/repos.toml"
        sections, fault = _read(file, there[name] / "repos.toml")
        wrong += [fault] if fault else []
        strange = [*sections.pop(""), *(heading for heading, its in sections.items() if its and heading != "[repo]")]
        wrong += [f'{file}: `{word}` does not belong there, only [repo."owner/name"] does' for word in strange]
        yield file, _repos(file, sections["[repo]"], wrong)


def _words(groups):
    """({(group or "all", step): file} of the user's own words, a Mistake for each file that no step would ever read)."""
    found, wrong, top, known = {}, [], folder() / "words", ("all", *groups)
    for path in sorted([top, *top.glob("*"), *top.glob("*/*")]):
        name = path.relative_to(folder())
        if path.is_symlink() and not path.exists():
            wrong.append(f"{name} can't be read: it is a link to {path.resolve()}, which is not there")
        elif path == top or path.name.startswith(".") or path.suffix == ".before":   # the settings skill's copy
            continue
        elif path.parent == top:
            if path.name not in known:
                wrong.append(f"{name} is read at no step. Your own words stand in words/<name>/<step>.md, and <name> "
                             f"is {' or '.join(known)}")
        elif path.suffix != ".md" or path.stem not in table.STEPS:
            wrong.append(f"{name} is read at no step. Its name has to be <step>.md, and <step> is one of "
                         f"{', '.join(table.STEPS)}")
        elif path.parent.name in known:
            found[path.parent.name, path.stem] = path
    return found, [Mistake(said, None, lands=True) for said in wrong]
