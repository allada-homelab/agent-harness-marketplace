"""Reads the user's two settings files; table.py declares what may stand in them. A line with a mistake counts as not
there, and in a file that can't be read nothing counts. Each is named, with its place."""
import os
import tomllib
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path
from typing import NamedTuple

import table

FILES = ("user.toml", "account.toml")   # a line of the second wins over the same line of the first


class Mistake(NamedTuple):
    text: str
    repos: tuple[str, ...] | None   # the names or patterns it is about; None: everything


@dataclass(frozen=True)
class Settings:
    groups: dict[str, tuple[str, ...]]
    on: tuple[str, ...]
    leave: tuple[str, ...]
    hide: tuple[str, ...]
    tables: tuple[tuple[str, dict], ...]   # (file, its [repo.*] tables), weakest first: patterns before exact names
    mistakes: tuple[Mistake, ...]          # without those inside the [repo.*] tables: facts.mistakes finds them
    lines: tuple[tuple, ...]               # (file, heading, word, value) of the other lines that count, for table.text

    def patterns(self, group=None):
        """The repos of a group, or of all groups that are on. () means every repo."""
        names = [group] if group else self.on
        return tuple(dict.fromkeys(repo for name in names for repo in self.groups[name]))


def folder():
    return Path(os.environ.get("SOFTWARE_FACTORY_CONFIG") or Path.home() / ".config/software-factory")


def state():
    """The folder for what the plugin itself writes: the lists it showed, the user's answers, the day's nudge."""
    return Path(os.environ.get("SOFTWARE_FACTORY_STATE") or Path.home() / ".local" / "state" / "software-factory")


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
    found, wrong, lines, tables = {}, [], [], []
    for file in FILES:
        found[file], fault = _read(file)
        wrong += [fault] if fault else []
    # Also a group whose own line can't be read: `[on] groups` may name it, or one mistake would be told as two.
    named = {group: None for sections in found.values() for group in sections["[groups]"]}
    for file, sections in found.items():
        for heading in ("", "[groups]", "[on]"):
            for word, value in sections[heading].items():
                if fault := _fault(file, heading, word, value, named):
                    wrong.append(fault)
                else:
                    lines.append((file, heading, word, value))
        repos = {}
        for name, facts in sorted(sections["[repo]"].items(), key=lambda item: "*" not in item[0]):
            if table.is_repo(name) and isinstance(facts, dict):
                repos[name] = facts
            else:
                wrong.append(f"{file}: [repo.{table.toml(name)}] is about no repo. Write [repo.\"owner/name\"] or "
                             "[repo.\"owner/*\"], with its lines below it")
        tables.append((file, repos))
    groups, on = {}, {word: setting.default for word, setting in table.under("[on]").items()}
    for _, heading, word, value in lines:   # those of account.toml come last and win
        if heading:
            (groups if heading == "[groups]" else on)[word] = tuple(value)
    return Settings(groups=groups, on=tuple(g for g in on["groups"] or groups if g in groups), leave=on["leave"],
                    hide=on["hide"], tables=tuple(tables), mistakes=tuple(Mistake(said, None) for said in wrong),
                    lines=tuple(lines))


def _read(file):
    """(the lines of a file by heading, "" for those above every heading; why it can't be read, or ""). A file that is
    not there is empty."""
    sections, path = {"": {}, "[groups]": {}, "[on]": {}, "[repo]": {}}, folder() / file
    try:
        whole = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        if any(p.is_symlink() and not p.exists() for p in (path, path.parent)):
            return sections, f"{file} can't be read: it is a link to {path.resolve()}, which is not there"
        return sections, ""
    except (OSError, ValueError) as e:
        return sections, f"{file} can't be read, so nothing in it counts: {e}"
    for word, value in {"version": None, **whole}.items():
        if f"[{word}]" in sections and isinstance(value, dict):
            sections[f"[{word}]"] = value
        else:
            sections[""][word] = value
    return sections, ""


def _fault(file, heading, word, value, named):
    """What is wrong with a line that is not about a repo, or ""."""
    place = f"{file}, {heading}" if heading else file
    fault = table.fault(place, heading, word, value)
    if fault and (heading, word) == ("", "version"):
        if isinstance(value, int) and value > table.VERSION:
            return (f"{place}: `version = {value}` is written for a newer factory, so not all of it may count: update "
                    "the software-factory plugin")
        return f"{place}: its first line has to be `version = {table.VERSION}`"
    if not fault and (heading, word) == ("[on]", "groups") and (strange := [g for g in value if g not in named]):
        return (f"{place}: `{table.line(word, value)}` does not count. Under [groups] there is no "
                f"{' or '.join(strange)}, only {', '.join(named) or 'nothing'}")
    return fault
