"""What the skills and the README tell people to type must exist: a wrong name there is an error in somebody's session."""
import argparse
import re
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

MODULE = Path(__file__).resolve().parent.parent
LINT = MODULE.parent.parent / "bin" / "lint-skills.py"
SKILLS = {p.parent.name: p for p in sorted(MODULE.glob("skills/*/SKILL.md"))}
DOCS = {**SKILLS, "README": MODULE / "README.md"}
each_skill = pytest.mark.parametrize("skill", SKILLS)
each_doc = pytest.mark.parametrize("doc", DOCS)
FENCE = re.compile(r"^ *```.*?\n(.*?)^ *```", re.M | re.S)


@pytest.fixture
def commands(load, monkeypatch):
    """{name: its parser} of cli.py, caught where cli.py would read the command line."""
    caught = []

    def catch(parser):
        caught.append(parser)
        raise SystemExit
    with monkeypatch.context() as m, pytest.raises(SystemExit):
        m.setattr(argparse.ArgumentParser, "parse_args", catch)
        load("cli").main()
    return next(a.choices for a in caught[0]._actions if a.choices)


def code(text):
    """Every line of a fenced block and every code span, without a ` # comment` behind it."""
    lines = [line for block in FENCE.findall(text) for line in block.splitlines()]
    spans = re.findall(r"`([^`]+)`", FENCE.sub("", text))
    return [re.sub(r"\s# .*", "", " ".join(c.split())) for c in lines + spans]


def refused(line, commands, capsys):
    """Why cli.py would not take this line, or None. `<…>` stands for one word, `[…]` for what may be left out."""
    name, *rest = shlex.split(re.sub(r"[\[\]]", "", re.sub(r"<[^>]*>", "x", line)))[1:]
    if name not in commands:
        return "no such command"
    if rest:   # a name alone, as in "what `software-factory yes` prints", only has to be there
        try:
            commands[name].parse_args(rest)
        except SystemExit as e:
            return capsys.readouterr().err if e.code else None


def test_the_repos_own_lint_passes_every_skill_without_a_warning():
    p = subprocess.run([sys.executable, str(LINT), str(MODULE)], capture_output=True, text=True, timeout=30)
    assert (p.returncode, p.stdout.strip()) == (0, f"ok ({len(SKILLS)} skills)"), p.stdout + p.stderr


@each_skill
def test_the_user_and_claude_can_both_start_it_and_only_claude_code_loads_it(skill):
    head = SKILLS[skill].read_text().split("\n---\n")[0]
    assert "\nharness: [claude]" in head
    assert "disable-model-invocation: true" not in head and "user-invocable: false" not in head


@each_skill
def test_loading_it_runs_nothing(skill):
    """Claude Code runs a command written as bang and backtick when it loads a skill, and the lint allows that here."""
    text = SKILLS[skill].read_text()
    assert "!`" not in text and "```!" not in text


def test_the_settings_skill_names_no_setting_itself(load):
    """A name written there would outlive the setting, and Claude would write it into the user's file."""
    names = {re.findall(r"\w+", s.name)[-1] for s in load("table").SETTINGS} - {"version", "name"}
    assert not names & {word for span in code(SKILLS["settings"].read_text()) for word in re.findall(r"\w+", span)}


@each_doc
def test_every_command_it_names_is_one_cli_takes(doc, commands, capsys):
    lines = [c for c in code(DOCS[doc].read_text()) if c.startswith("software-factory ")]
    wrong = {line: why for line in lines if (why := refused(line, commands, capsys))}
    assert lines and not wrong


@each_doc
def test_every_option_it_names_by_itself_exists(doc, commands):
    known = {option for c in commands.values() for option in re.findall(r"--[a-z-]+", c.format_help())}
    named = {c.split()[0] for c in code(DOCS[doc].read_text()) if c.startswith("--")}
    assert named <= known


@each_doc
def test_every_skill_it_names_is_there(doc):
    named = set(re.findall(r"/software-factory:([a-z-]+)", DOCS[doc].read_text()))
    assert named <= set(SKILLS)
