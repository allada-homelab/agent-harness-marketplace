"""`software-factory check` against a fake `gh`, a fake `pr-flow`, and stand-ins for the settings and the search. Then
what comes with the plugin, and what an old Python says."""
import json
import runpy
import subprocess
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

SEES = {"repositories": {"totalCount": 8}, "viewerIsAMember": True}
MODULE = Path(__file__).resolve().parent.parent


@pytest.fixture
def computer(load, world):
    """A computer where all is well. A test breaks one thing and reads `lines()`: what check says, whether all is well.
    `prs`: what the search gives for a group (None: for no group), a list or the error it ends with."""
    class Fail(Exception):
        pass

    mine = SimpleNamespace(groups={"personal": ("octocat/*",)}, on=("personal",), mistakes=(), parts=(), lines=())
    here = SimpleNamespace(mine=mine, prs={"personal": [{}, {}, {}]}, parts=[], wrong=[],
                           searched=[], Fail=Fail, world=world)

    def search(settings, group=None):
        assert settings is mine
        here.searched.append(group)
        if isinstance(here.prs[group], Exception):
            raise here.prs[group]
        return here.prs[group]

    def github(errors=(), **owners):
        """What GitHub says to octocat about each owner; `None`: there is no such owner."""
        data = {"viewer": {"login": "octocat"}, **{f"owner{i}": owners[name] for i, name in enumerate(sorted(owners))}}
        world.answers({"data": data, "errors": list(errors)}, "viewer{login}", rc=1 if errors else 0)

    def lines():
        said, well = load("check").report()
        return said.splitlines(), well

    here.github, here.lines, here.pr_flow = github, lines, world.gh.parent / "pr-flow"
    here.pr_flow.write_text('#!/bin/sh\n[ "$*" = "watch --help" ] && echo "--into BRANCH"\n')
    here.pr_flow.chmod(0o755)
    here.switchboard = here.pr_flow.with_name("switchboard")
    here.switchboard.write_text("#!/bin/sh\n")
    here.switchboard.chmod(0o755)
    with pytest.MonkeyPatch.context() as patch:   # undone before `load` puts other modules' names back
        for name, holds in {"settings": {"load": lambda: mine, "folder": lambda: world.config,
                                         "state": lambda: world.state, "FILES": ("user.toml", "account.toml"),
                                         "part_folders": lambda: {"linear": world.tmp, "slack": world.tmp}},
                            "parts": {"active": lambda settings: here.parts,
                                      "mistakes": lambda settings: [*mine.mistakes, *here.wrong]},
                            "ship": {**vars(load("ship")), "Fail": Fail}, "my_prs": {"search": search}}.items():
            stand_in = ModuleType(name)
            vars(stand_in).update(holds)
            patch.setitem(sys.modules, name, stand_in)
        patch.setenv("PATH", str(here.pr_flow.parent))
        here.patch = patch
        yield here


def wrong(lines):
    assert all(line.startswith(("ok  ", "!   ")) for line in lines), lines
    return [line for line in lines if line.startswith("!")]


def mistake(text):
    return SimpleNamespace(text=text, repos=None)


def test_all_is_well(computer):
    computer.github(octocat=SEES)
    computer.world.settings(user="version = 1\n")
    lines, well = computer.lines()
    assert well
    assert lines == [
        f"ok  Python {sys.version.split()[0]}",
        "ok  gh is signed in to GitHub as octocat",
        "ok  pr-flow is there",
        "ok  switchboard is there",
        f"ok  Claude Code asks you, or judges by itself, before it lands what you said yes to. If your yes is to be enough, "
        f'add "Bash(software-factory land *)" to permissions.allow in {computer.world.claude}/settings.json',
        f"ok  settings file {computer.world.config}/user.toml",
        "ok  group personal: 3 open pull requests of yours",
    ]


def test_without_gh_the_rest_is_still_checked(computer):
    computer.patch.setenv("SOFTWARE_FACTORY_GH", "no-such-gh")
    lines, well = computer.lines()
    assert not well
    assert wrong(lines) == ["!   `gh` is not installed: see https://cli.github.com, then run `gh auth login`"]
    assert "ok  pr-flow is there" in lines
    assert computer.searched == []


@pytest.mark.parametrize("out, err, rc", [
    ("", "To get started with GitHub CLI, please run:  gh auth login\nAlternatively, use a token.\n", 4),
    ('{"message": "Bad credentials", "status": "401"}', "gh: Bad credentials (HTTP 401)\n", 1),
    ('{"data": null, "errors": [{"message": "Something went wrong"}]}', "gh: Something went wrong\n", 1),
])
def test_a_sign_in_that_does_not_work_is_one_line_with_what_gh_said(computer, out, err, rc):
    computer.world.answers(out, "viewer{login}", err=err, rc=rc)
    lines, well = computer.lines()
    assert not well
    [line] = wrong(lines)
    assert " ".join(err.split()) in line and "run `gh auth login`" in line
    assert computer.searched == []   # it would say the same once more for every group


@pytest.mark.parametrize("version, well", [("2.45.0", False), ("2.50.0", True), ("3.0.1", True)])
def test_a_gh_that_is_too_old_is_named_with_the_version_it_takes(computer, version, well):
    computer.github(octocat=SEES)
    computer.world.answers(f"gh version {version} (2026-01-01)\n", "--version")
    lines, all_well = computer.lines()
    assert all_well == well
    assert ("!   your `gh` is too old, 2.50 or newer is needed: see https://cli.github.com" in lines) == (not well)


def test_a_gh_that_does_not_start_is_a_line_and_not_a_crash(computer):
    computer.world.gh.write_text("#!/no/such/python\n")
    [line] = wrong(computer.lines()[0])
    assert "does not start" in line


def test_a_program_that_hangs_is_a_line_and_not_a_crash(computer):
    def hang(cmd, timeout, **_):
        raise subprocess.TimeoutExpired(cmd, timeout)
    computer.patch.setattr(subprocess, "run", hang)
    lines, well = computer.lines()
    assert not well
    assert ["timed out" in line for line in wrong(lines)] == [True, True]   # gh and pr-flow


def test_without_pr_flow_the_line_says_how_to_land(computer):
    computer.github(octocat=SEES)
    computer.pr_flow.unlink()
    lines, well = computer.lines()
    assert not well
    [line] = wrong(lines)
    assert "landing needs pr-flow, or merge on GitHub yourself" in line and "/plugin install pr-flow@" in line


def test_without_switchboard_the_line_says_what_still_works(computer):
    computer.github(octocat=SEES)
    computer.switchboard.unlink()
    lines, well = computer.lines()
    assert not well
    [line] = wrong(lines)
    assert "/plugin install switchboard@" in line and "Only the list and landing work without it" in line


def test_a_pr_flow_that_does_not_run_says_why(computer):
    computer.github(octocat=SEES)
    computer.pr_flow.write_text("#!/bin/sh\necho 'python3: not found' >&2\nexit 127\n")
    [line] = wrong(computer.lines()[0])
    assert "python3: not found" in line and "landing needs pr-flow, or merge on GitHub yourself" in line


@pytest.mark.parametrize("settings, there", [
    ('{"permissions": {"allow": ["Bash(ls *)", "Bash(software-factory land *)"]}}', True),
    ('{"permissions": {"allow": ["Bash(software-factory land:*)"]}}', True),
    ('{"permissions": {"allow": ["Bash(software-factory *)"]}}', True),
    ('{"permissions": {"allow": ["Bash(software-factory list *)", "Bash(software-factory yes *)", "Bash(*)"]}}', False),
    ('{"permissions": {"deny": ["Bash(software-factory land *)"]}}', False),
    ('{"permissions": {"allow": null}}', False), ("[]", False), ("not JSON", False)])
def test_it_says_whether_claude_code_lets_a_landing_through(computer, settings, there):
    computer.github(octocat=SEES)
    file = computer.world.claude / "settings.json"
    file.write_text(settings)
    lines, well = computer.lines()
    assert well and (f"ok  Claude Code lands what you said yes to without a question of its own: {file} allows it" in lines) == there
    assert there or any('add "Bash(software-factory land *)" to permissions.allow' in line for line in lines)


def test_a_pr_flow_too_old_to_land_the_named_commit_is_not_well(computer):
    computer.github(octocat=SEES)
    computer.pr_flow.write_text("#!/bin/sh\necho 'usage: pr-flow watch [--merge]'\n")
    [line] = wrong(computer.lines()[0])
    assert "pr-flow is too old, 0.7.0 or newer is needed" in line


def test_every_mistake_in_the_files_is_a_line_with_the_way_out(computer):
    computer.github(octocat=SEES)
    computer.mine.mistakes = (mistake("user.toml: [on] leaves is not a setting"),)
    computer.wrong = [mistake('account.toml: [repo."octocat/hello"] review = 7'), mistake("there is no part slak")]
    lines, well = computer.lines()
    assert not well
    first, second, third = wrong(lines)
    assert "user.toml: [on] leaves is not a setting" in first
    assert 'account.toml: [repo."octocat/hello"] review = 7' in second
    assert "there is no part slak" in third
    assert all("`/software-factory:settings`" in line for line in (first, second, third))


def test_both_files_are_named_also_one_that_links_to_nothing(computer):
    computer.github(octocat=SEES)
    computer.world.settings(user="version = 1\n")
    (computer.world.config / "account.toml").symlink_to(computer.world.tmp / "gone.toml")
    lines, _ = computer.lines()
    assert lines[5:7] == [f"ok  settings file {computer.world.config}/{name}.toml" for name in ("user", "account")]


def test_each_part_that_is_on_is_named_and_whether_it_is_your_own(computer):
    computer.github(octocat=SEES)
    own, ours = computer.world.config / "parts/slack", computer.world.tmp / "plugin/parts/linear"
    computer.parts = [SimpleNamespace(name="slack", folder=own), SimpleNamespace(name="linear", folder=ours)]
    lines, well = computer.lines()
    assert well
    assert lines[6:8] == [f"ok  part slack, your own: {own}", f"ok  part linear: {ours}"]


def test_the_last_read_of_a_part_is_told_and_one_that_failed_is_not_well(computer, load):
    computer.github(octocat=SEES)
    computer.parts = [SimpleNamespace(name=name, folder=computer.world.tmp / name) for name in ("linear", "slack")]
    store = load("store")
    store.save(store.READS(), {"parts": {"linear": {"said": "27 open"},
                                         "slack": {"said": "2 replies", "error": "say which channel"}}})
    lines, well = computer.lines()
    assert "ok  part linear, its last read: 27 open" in lines
    assert not well and wrong(lines) == ["!   part slack: its last read failed. say which channel"]


def test_settings_for_a_part_that_is_off_wait_and_for_an_unknown_one_are_not_well(computer):
    computer.github(octocat=SEES)
    computer.mine.parts = ("linear",)
    computer.mine.lines = [("user.toml", "[part.*]", name, {}) for name in ("linear", "slack", "slak")]
    lines, well = computer.lines()
    assert "ok  user.toml: the lines under [part.slack] wait until that part is on" in lines
    assert not well and wrong(lines) == ["!   user.toml: the lines under [part.slak] do nothing, because there is no such "
                                         "part, only linear, slack. Correct the name, or take them out"]


def test_no_files_and_no_groups_are_fine_and_every_repo_counts(computer):
    computer.github()
    computer.mine.groups, computer.mine.on, computer.prs = {}, (), {None: [{}]}
    lines, well = computer.lines()
    assert well
    assert lines[5:] == [f"ok  no settings file in {computer.world.config}: none is needed",
                         "ok  no groups set, so every repo counts: 1 open pull request of yours"]


def test_a_failed_read_is_never_a_count(computer):
    computer.github(octocat=SEES, example=SEES)
    computer.mine.groups = {"personal": ("octocat/*",), "work": ("example/*",)}
    computer.prs = {"personal": computer.Fail("GitHub is down: try again"), "work": [{}]}
    lines, well = computer.lines()
    assert not well
    assert wrong(lines) == ["!   group personal: its pull requests could not be read. GitHub is down: try again"]
    assert any(line.startswith("ok  group work: 1 open pull request of yours") for line in lines)


@pytest.mark.parametrize("nothing", [None, {"repositories": {"totalCount": 0}, "viewerIsAMember": False}])
def test_an_owner_this_sign_in_cannot_see_is_named(computer, nothing):
    computer.github(octocat=SEES, exmaple=nothing)
    computer.mine.groups = {"personal": ("octocat/*", "exmaple/app")}
    lines, well = computer.lines()
    assert not well
    [line] = wrong(lines)
    assert line.startswith("!   group personal: GitHub shows octocat no repo of exmaple,")
    assert "`gh auth login`" in line and "[groups]" in line
    assert "ok  group personal: 3 open pull requests of yours" in lines


def test_the_reason_github_gives_for_an_owner_stands_there(computer):
    computer.github(errors=[{"path": ["owner0"], "message": "Resource protected by organization SAML enforcement."}],
                 example=None, octocat=SEES)
    computer.mine.groups = {"personal": ("octocat/*", "example/*")}
    [line] = wrong(computer.lines()[0])
    assert "no repo of example (Resource protected by organization SAML enforcement.)" in line


def test_a_group_that_is_off_says_so_and_what_it_cannot_see_is_no_fault(computer):
    computer.github(octocat=SEES, example=None)
    computer.mine.groups = {"personal": ("octocat/*",), "work": ("example/*",)}
    computer.prs["work"] = []
    lines, well = computer.lines()
    assert well
    assert "ok  group work: 0 open pull requests of yours, left off the list by [on] groups" in lines
    assert any(line.startswith("ok  group work: GitHub shows octocat no repo of example,") for line in lines)


def test_without_on_every_group_is_on(computer):
    computer.github(example=None)
    computer.mine.groups, computer.mine.on, computer.prs = {"work": ("example/*",)}, (), {"work": []}
    lines, well = computer.lines()
    assert not well
    assert "ok  group work: 0 open pull requests of yours" in lines


def test_an_organization_you_are_no_member_of_is_no_fault_but_is_said(computer):
    computer.github(octocat={"repositories": {"totalCount": 8}}, example={**SEES, "viewerIsAMember": False})
    computer.mine.groups = {"personal": ("octocat/*", "example/*")}
    lines, well = computer.lines()
    assert well
    assert lines[-1] == ("ok  group personal: octocat is not a member of example on GitHub, "
                         "so its private repos may be missing here")


def test_every_repo_as_a_pattern_asks_github_for_no_owner(computer):
    computer.github()
    computer.mine.groups = {"personal": ("*/*",)}
    assert computer.lines()[1]
    assert "repositoryOwner" not in computer.world.asked()[0]


def test_an_owner_is_asked_for_once_and_all_in_one_call(computer):
    computer.github(example=SEES, octocat=SEES)
    computer.mine.groups = {"personal": ("octocat/*", "octocat/hello", "example/app")}
    assert computer.lines()[1]
    [call] = [asked for asked in computer.world.asked() if "graphql" in asked]
    assert call.count("repositoryOwner") == 2


# On a computer that has none of this yet

def test_the_plugins_that_it_calls_are_installed_with_it_and_can_be_left_out():
    """Under `dependencies` the whole plugin would stop loading without one of them, and the list needs neither."""
    manifest = json.loads((MODULE / ".claude-plugin/plugin.json").read_text())
    market = json.loads((MODULE.parent.parent / ".claude-plugin/marketplace.json").read_text())
    assert manifest["optionalDependencies"] == ["pr-flow", "switchboard"] and "dependencies" not in manifest
    assert {*manifest["optionalDependencies"]} <= {plugin["name"] for plugin in market["plugins"]}


def test_a_python_that_is_too_old_says_where_to_get_a_newer_one(monkeypatch):
    monkeypatch.setattr(sys, "version_info", (3, 9, 6))
    with pytest.raises(SystemExit) as end:
        runpy.run_path(str(MODULE / "bin/software-factory"))
    assert "3.11 or newer" in end.value.code and "is 3.9" in end.value.code
    assert "https://www.python.org/downloads" in end.value.code
