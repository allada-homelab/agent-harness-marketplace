"""The user's settings, and what holds without them, so a default stands nowhere else.

They are in two files: user.toml for all of the user's computers, and account.toml for this one, which wins line by
line. Neither is ever read from the repository under review. A flag wins over the environment, and that over the files."""

import json
import os
import re
import shlex
import sys
import tomllib
from fnmatch import fnmatchcase
from pathlib import Path

FOLDER = Path(os.environ.get("DUAL_REVIEW_CONFIG") or "~/.config/dual-review").expanduser()
FILES = ("user.toml", "account.toml")
HOME = Path.home() / ".claude/dual-review"
OLD = HOME / "settings.json"  # what this plugin read before it had a list of reviewers

TEXTS = {
    "label": "[AI-Review]",  # in front of every comment on a line
    "closing": "",  # the last sentence of a review that has comments
    "runs": str(HOME / "runs"),
    "worktrees": "~/.cache/dual-review/worktrees",  # checkouts of the PRs, removed when a review is finished
}
FOLDERS = {"runs": "DUAL_REVIEW_RUNS", "worktrees": "DUAL_REVIEW_WORKTREES"}
ORDER = ["opus", "codex", "sonnet"]  # the first two that can work review; the third takes over from one that runs out
REVIEWERS = {
    "opus": {"tool": "claude", "model": "opus", "effort": "medium"},
    "sonnet": {"tool": "claude", "model": "sonnet", "effort": "high"},
    # A Codex account runs out within days when it reads every PR and every round.
    "codex": {"tool": "codex", "model": "gpt-6.2-sol", "effort": "medium", "min_lines": 300, "first_review_only": True},
    "agy": {"tool": "agy", "model": "gemini-4-neon-medium"},  # its effort is part of the name
}
TOOLS = ("claude", "codex", "agy", "pi")
EFFORTS = ("none", "off", "minimal", "low", "medium", "high", "xhigh", "max", "ultra")  # each tool and model knows some of them
KINDS = {"tool": str, "model": str, "effort": str, "min_lines": int, "first_review_only": bool}
SAID = {str: "a text", int: "a number", bool: "true or false"}


def stop(path, text):
    sys.exit(f"ERROR: {path}: {text}")


def listed(path, place, value):
    """An order: the names of reviewers, each once."""
    if not isinstance(value, list) or not value or not all(isinstance(name, str) for name in value) or len({*value}) < len(value):
        stop(path, f"{place} is a list of the names of reviewers, each once, such as {json.dumps(ORDER)}")


def checked(path, given):
    """The settings of one file, or a stop that names the place of the first mistake."""
    if given.pop("version", None) != 1:
        stop(path, "it begins with the line `version = 1`")
    for key, value in given.items():
        if key in TEXTS:
            if not isinstance(value, str) or not value and key in FOLDERS:
                stop(path, f"{key} is a text{', and not empty' if key in FOLDERS else ''}")
        elif key == "order":
            listed(path, key, value)
        elif key not in ("reviewer", "repo") or not isinstance(value, dict) or not all(isinstance(table, dict) for table in value.values()):
            stop(path, f"{key!r} is no setting. There are {', '.join(TEXTS)}, order, [reviewer.<name>] and [repo.\"<owner>/<repo>\"]")
    above = "; a line for everything stands above the first [table]"
    for name, table in given.get("reviewer", {}).items():
        if not re.fullmatch(r"(?!(diff|run|values)\b)[a-z0-9][a-z0-9_-]*", name):  # its files lie beside diff.patch, run.pid and values.json
            stop(path, f"[reviewer.{name}]: a name has only small letters, digits, - and _, and does not begin with the word diff, run or values")
        for key, value in table.items():
            choice = {"tool": TOOLS, "effort": EFFORTS}.get(key)
            if type(value) is not KINDS.get(key) or value == "" or choice and value not in choice:
                stop(path, f"[reviewer.{name}] {key}: " + (f"no such setting. There are {', '.join(KINDS)}{above}" if key not in KINDS
                     else f"one of {', '.join(choice)}" if choice else f"it is {SAID[KINDS[key]]}"))
    for name, table in given.get("repo", {}).items():
        if not re.fullmatch(r"[\w.*-]+/[\w.*-]+", name):
            stop(path, f"[repo.\"{name}\"]: a repository is written \"<owner>/<repo>\", and * stands for any text")
        if [*table] != ["order"]:
            stop(path, f"[repo.\"{name}\"] has one line, its own order{above}")
        listed(path, f"[repo.\"{name}\"] order", table["order"])
    return given


def from_old():
    """The settings from before the list, as a file would hold them now, or None when there are none."""
    wish, peer = os.environ.get("DUAL_REVIEW_PEER"), ""
    try:
        old = json.loads(OLD.read_text())
        peer = old.pop("peer", "")
        found = {"version": 1, "reviewer": {}, **{key: old.pop(key) for key in TEXTS if key in old}}
        for key, value in old.items():
            name, _, part = key.partition("_")
            found["reviewer"].setdefault({"claude": "opus"}.get(name, name), {})[part] = value
    except FileNotFoundError:
        found = {"version": 1, "reviewer": {}}
        if not wish:
            return None
    except (ValueError, AttributeError, TypeError) as error:
        stop(OLD, f"it is not one JSON object of texts: {error}")
    peer = wish or peer
    if peer and peer not in ("codex", "agy", "sonnet"):
        stop("DUAL_REVIEW_PEER" if wish else OLD, f"the peer is codex, agy or sonnet, not {peer!r}")
    if peer:  # it read every PR; Sonnet was behind it
        found["order"] = [*dict.fromkeys(["opus", peer, "sonnet"])]
        found["reviewer"].setdefault(peer, {}).update(min_lines=0, first_review_only=False)
    return checked(OLD, found)


def load():
    """All that holds: the texts, `order`, `reviewer` by name, `repo` with the orders for some repositories, weakest
    first, `files`, those that say so, and `built_in`, true as long as nobody has chosen an `order` for all repositories."""
    given = {}
    for path in (FOLDER / name for name in FILES):
        try:
            given[path] = checked(path, tomllib.loads(path.read_text()))
        except FileNotFoundError:
            if path.is_symlink():
                stop(path, f"it is a link to {path.resolve()}, which is not there")
        except (OSError, ValueError) as error:
            stop(path, f"it can't be read: {error}")
    if not given and (old := from_old()):
        given[OLD] = old
    found = {**TEXTS, "order": ORDER, "reviewer": {name: dict(one) for name, one in REVIEWERS.items()}, "files": [*map(str, given)],
             "built_in": OLD not in given and not any("order" in file for file in given.values())}
    for file in given.values():
        found.update({key: value for key, value in file.items() if key not in ("reviewer", "repo")})
        for name, table in file.get("reviewer", {}).items():
            before = found["reviewer"].get(name, {})
            # What holds for one tool says nothing about another.
            found["reviewer"][name] = {**(before if table.get("tool", before.get("tool")) == before.get("tool") else {}), **table}
    found["repo"] = [(name, table["order"]) for exact in (False, True) for file in given.values()
                     for name, table in file.get("repo", {}).items() if ("*" not in name) == exact]
    where = " and ".join(found["files"])
    for name, one in found["reviewer"].items():
        if not one.get("tool") or not one.get("model"):
            stop(where, f"[reviewer.{name}] needs a tool and a model")
    for name in {name for order in (found["order"], *(order for _, order in found["repo"])) for name in order} - {*found["reviewer"]}:
        stop(where, f"the order names {name}, but there is no [reviewer.{name}]")
    for key, variable in FOLDERS.items():
        found[key] = os.path.expanduser(os.environ.get(variable) or found[key])
    return found


def order(found, owner_repo):
    """The names of the reviewers for a repository, the preferred one first."""
    fits = [names for pattern, names in found["repo"] if fnmatchcase(owner_repo.lower(), pattern.lower())]
    return fits[-1] if fits else found["order"]


def built_in(found, owner_repo):
    """Whether nobody has chosen the list that holds for a repository."""
    return found["built_in"] and order(found, owner_repo) is found["order"]


if __name__ == "__main__":  # for dual_review.sh
    print("\n".join(f"{key.upper()}={shlex.quote(value)}" for key, value in load().items() if key in FOLDERS))
