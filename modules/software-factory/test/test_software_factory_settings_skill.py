"""The settings skill leaves the list of settings to `software-factory settings`."""
import re
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent / "skills/settings/SKILL.md"


def test_the_skill_names_no_setting_itself(load):
    """A name written there would outlive the setting, and Claude would write it into the user's file."""
    names = {re.findall(r"\w+", s.name)[-1] for s in load("table").SETTINGS} - {"version", "name"}
    code = [set(re.findall(r"\w+", span)) for span in re.findall(r"`([^`]+)`", SKILL.read_text())]
    assert code and not [span for span in code if span & names]
