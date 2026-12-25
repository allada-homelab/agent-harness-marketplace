"""`software-factory check`: what the set-up has or lacks, a line each, `ok` or `!`. A `!` line also says what to do."""
import json
import os
import platform
import re
import shutil
import subprocess
from pathlib import Path

import my_prs
import parts
import settings
import ship
import store
import tools

LANDING = ("landing needs pr-flow, or merge on GitHub yourself. A worker needs it too. "
           "To get it: `/plugin install pr-flow@agent-harness-marketplace`, then `/reload-plugins`")
OWNER = "repositories(first:1,ownerAffiliations:OWNER){totalCount} ... on Organization{viewerIsAMember}"


def run(*cmd):
    """(exit code, output, what it complained about in one line) of a program."""
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        return 1, "", f"{cmd[0]} timed out after 60 seconds"
    except OSError as e:
        return 1, "", f"{cmd[0]} does not start: {e.strerror}"
    return p.returncode, p.stdout, " ".join(p.stderr.split())


def owners(patterns):
    return sorted({p.split("/")[0] for p in patterns} - {"*"})


def sign_in(names):
    """Your login, and for each owner what GitHub shows you of it and what it said against it. Raises ship.Fail."""
    gh = os.environ.get("SOFTWARE_FACTORY_GH", "gh")
    if not shutil.which(gh):
        raise ship.Fail(ship.GONE)
    version = re.search(r"(\d+)\.(\d+)", run(gh, "--version")[1])
    if version and tuple(map(int, version.groups())) < ship.GH:
        raise ship.Fail(ship.TOO_OLD)
    asks = " ".join(f"owner{i}:repositoryOwner(login:{json.dumps(name)}){{{OWNER}}}" for i, name in enumerate(names))
    # The exit code is not read: gh also ends with 1 when GitHub refuses one owner and answers the rest.
    _, out, complaint = run(gh, "api", "graphql", "-f", f"query=query{{viewer{{login}} {asks}}}")
    try:
        answer = json.loads(out)
        login = answer["data"]["viewer"]["login"]
    except (ValueError, KeyError, TypeError):
        raise ship.Fail(f'GitHub did not say who you are, gh reports "{complaint}": run `gh auth login`, '
                        "or try again later") from None
    refused = {e["path"][0]: e["message"] for e in answer.get("errors", []) if e.get("path")}
    return login, {name: (answer["data"][f"owner{i}"], refused.get(f"owner{i}")) for i, name in enumerate(names)}


def pr_flow():
    if not shutil.which("pr-flow"):
        return False, f"pr-flow is not installed: {LANDING}"
    code, options, complaint = run("pr-flow", "watch", "--help")
    if code:
        return False, f'pr-flow does not run, "{complaint}": {LANDING}'
    if "--into" not in options:
        return False, "pr-flow is too old, 0.7.0 or newer is needed: update that plugin"
    return True, "pr-flow is there"


def switchboard():
    if not shutil.which("switchboard"):
        return False, f"{tools.NO_CLAIMS}. Only the list and landing work without it"
    return True, "switchboard is there"


def files(mine):
    """The settings files there are, the parts that are on and how the last read of each went, then every mistake."""
    folder = settings.folder()
    there = [folder / name for name in settings.FILES if os.path.lexists(folder / name)]
    found = [(True, f"settings file {path}") for path in there]
    if not there:
        found.append((True, f"no settings file in {folder}: none is needed"))
    reads = store.load(store.READS()).get("parts", {})
    for part in parts.active(mine):   # one of the user's own takes the place of the plugin's part of that name
        found.append((True, f"part {part.name}{', your own' if folder in part.folder.parents else ''}: {part.folder}"))
        its = reads.get(part.name, {})
        if "error" in its:
            found.append((False, f"part {part.name}: its last read failed. {its['error']}"))
        elif its.get("said"):
            found.append((True, f"part {part.name}, its last read: {its['said']}"))
    every = settings.part_folders()
    for file, heading, name, _ in mine.lines:
        if heading == "[part.*]" and name not in every:
            found.append((False, f"{file}: the lines under [part.{name}] do nothing, because there is no such part, only "
                                 f"{', '.join(every)}. Correct the name, or take them out"))
        elif heading == "[part.*]" and name not in mine.parts:
            found.append((True, f"{file}: the lines under [part.{name}] wait until that part is on"))
    for mistake in parts.mistakes(mine):
        found.append((False, f"{mistake.text}. `/software-factory:settings` helps to mend it"))
    return found


def rule():
    """Whether the user's yes is enough for Claude Code too. Both are fine, so this line is never a `!`."""
    file = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "settings.json"
    try:
        allowed = any(re.fullmatch(r"Bash\(software-factory( land)?[ :]?\*\)", line)
                      for line in json.loads(file.read_text())["permissions"]["allow"])
    except (OSError, ValueError, KeyError, TypeError):
        allowed = False
    if allowed:
        return True, f"Claude Code lands what you said yes to without a question of its own: {file} allows it"
    return True, ("Claude Code asks you, or judges by itself, before it lands what you said yes to. If your yes is to "
                  f'be enough, add "Bash(software-factory land *)" to permissions.allow in {file}')


def count(mine, where, group=None):
    """How many open pull requests of yours there are, read the way the list reads them."""
    try:
        n = len(my_prs.search(mine, group))
    except ship.Fail as e:
        return False, f"{where}: its pull requests could not be read. {e}"
    return True, f"{where}: {n} open pull request{'' if n == 1 else 's'} of yours"


def groups(mine, login, seen):
    """Each group's pull requests, and its owners that you can't see: for those GitHub says "none", not "no access"."""
    if not mine.groups:
        return [count(mine, "no groups set, so every repo counts")]
    found = []
    for name, patterns in mine.groups.items():
        on = name in (mine.on or mine.groups)   # with none that is on, the list shows every repo
        fine, said = count(mine, f"group {name}", name)
        found.append((fine, said if on else f"{said}, left off the list by [on] groups"))
        for owner in owners(patterns):
            shown, refusal = seen[owner]
            if not shown or not shown["repositories"]["totalCount"]:
                # No fault in a group that is off: one user.toml may serve computers with different sign-ins.
                because = f" ({refusal})" if refusal else ""
                found.append((not on, f"group {name}: GitHub shows {login} no repo of {owner}{because}, so none of its "
                              "pull requests can be listed. To list them, sign in with an account that may see them "
                              "(`gh auth login`), or correct the name under [groups]"))
            elif shown.get("viewerIsAMember") is False:
                found.append((True, f"group {name}: {login} is not a member of {owner} on GitHub, "
                              "so its private repos may be missing here"))
    return found


def report():
    """The text, and whether all is well."""
    mine = settings.load()
    try:
        login, seen = sign_in(owners(p for patterns in mine.groups.values() for p in patterns))
        gh, yours = (True, f"gh is signed in to GitHub as {login}"), groups(mine, login, seen)
    except ship.Fail as e:
        gh, yours = (False, str(e)), []
    found = [(True, f"Python {platform.python_version()}"), gh, pr_flow(), switchboard(), rule(), *files(mine), *yours]
    return "\n".join(("ok  " if fine else "!   ") + said for fine, said in found), all(fine for fine, _ in found)
