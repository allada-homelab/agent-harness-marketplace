"""The skill `software-factory` and its steps, which a session reads as its orders: what they name must exist, and nothing in
them may belong to one company. Whether SKILL.md's commands are written right, test_software_factory_skills.py checks."""
import re
from pathlib import Path

import pytest

MODULE = Path(__file__).resolve().parent.parent
SKILL = MODULE / "skills" / "software-factory" / "SKILL.md"
STEPS = {p.stem: p for p in sorted((SKILL.parent / "steps").glob("*.md"))}
# The words of the parts are printed below those of a step, so the same holds for them.
TEXTS = {p.relative_to(MODULE).as_posix(): p.read_text()
         for p in (SKILL, *STEPS.values(), *sorted(MODULE.glob("parts/*/words/*.md")))}
each_text = pytest.mark.parametrize("name", TEXTS)

VERBS = set("alone board check done evidence items land list live needs nudge packet pause reads report reviews set settings"
            " sidebar start tell watch words workers yes".split())
# What a text may be about: invented names, and what is written the same way everywhere.
ITEMS = r"(?:EX|CC|CX|OLD)-\d+"  # CC-1, CX-2 and OLD-1 number the findings of a dual review
REPOS = r"(?:octocat|example)/[\w.-]+"
PULLS = r"(?:octocat/)?(?:hello|notes|blog)#\d+"
FOLDERS = r"~/\.(?:config|local/state)/software-factory/"


@pytest.fixture
def known(load):
    """The steps that the settings know, which have a text of the core each. `always` has none: that is SKILL.md."""
    return set(load("table").STEPS) - {"always"}


def named_steps(text):
    """The step in each `software-factory words <step>` of a text."""
    return set(re.findall(r"software-factory words ([\w-]+)", text))


def strangers(text):
    """What could only be somebody's own: a ticket, repo, pull request, channel, id, person's folder or address."""
    found = [w for w in re.findall(r"\b[A-Z][A-Z0-9]+-\d+\b", text) if not re.fullmatch(ITEMS, w)]
    found += [w for w in re.findall(r"github\.com/([\w.-]+/[\w.-]+)", text) if not re.fullmatch(REPOS, w)]
    found += [w for w in re.findall(r"(?:[\w.-]+/)?[\w.-]*#\d+", text) if not re.fullmatch(PULLS, w)]
    found += re.findall(r"(?<![\w(<])#[a-z][\w-]*_[\w-]+", text)                 # a chat's channel
    found += re.findall(r"\b[CDGTUW]0[A-Z0-9]{8,}\b", text)                      # an id in Slack
    found += re.findall(r"\b[\w.+-]+@[\w-]+\.\w+", text)
    found += [w for w in re.findall(r"~/[\w./-]*|/(?:Users|home)/\w+", text) if not re.match(FOLDERS, w)]
    return found


@pytest.mark.parametrize("readme", ["README.md", "parts/README.md"])
def test_every_part_that_comes_with_it_is_named(readme):
    text = (MODULE / readme).read_text()
    assert [p.parent.name for p in MODULE.glob("parts/*/part.toml") if f"`{p.parent.name}" not in text] == []


@each_text
def test_every_command_it_names_is_there(name):
    named = set(re.findall(r"`software-factory ([\w-]+)|^software-factory ([\w-]+)", TEXTS[name], re.M))
    assert {a or b for a, b in named} <= VERBS


@each_text
def test_what_is_filled_in_stands_in_single_quotes(name):
    """In double ones the shell would run what the title of an issue has between backticks."""
    assert re.findall(r'(?:gh|git|switchboard|software-factory) [^`\n]*"[^"\n]*<[^"\n]*"', TEXTS[name]) == []


def test_every_step_has_its_text(known):
    assert set(STEPS) >= known


def test_every_step_is_named_where_a_session_comes_across_it(known):
    """A step of the settings stands in SKILL.md. Any other text of `steps/` is read when a text says so, with its command."""
    skill = TEXTS["skills/software-factory/SKILL.md"]
    assert {step for step in known if f"`{step}`" not in skill} == set()
    assert set(STEPS) - known <= set().union(*map(named_steps, TEXTS.values()))


@each_text
def test_every_step_it_sends_to_is_there(name):
    assert named_steps(TEXTS[name]) <= set(STEPS) | {"always"}


def test_every_link_inside_the_skill_leads_to_a_heading():
    text = TEXTS["skills/software-factory/SKILL.md"]
    headings = {re.sub(r"[^\w -]", "", h.lower()).replace(" ", "-") for h in re.findall(r"^#+ (.*)", text, re.M)}
    assert set(re.findall(r"\]\(#([^)]+)\)", text)) <= headings


def test_the_whole_skill_is_kept_when_a_conversation_is_summed_up():
    """Claude Code then keeps the first 5,000 tokens of a skill, about 20,000 characters, and drops the rest."""
    assert len(TEXTS["skills/software-factory/SKILL.md"]) < 19_000


@each_text
def test_nothing_in_it_belongs_to_one_company(name):
    assert strangers(TEXTS[name]) == []


@pytest.mark.parametrize("text", [
    "see ABC-123", "https://github.com/acme/shop/pull/7", "merge #7", "merge shop#7", "acme/hello#7", "post in #team_prs",
    "channel C0AB12CD3EF", "ask mona@acme.com", "in ~/code/shop", "in /Users/mona/shop"])
def test_what_belongs_to_somebody_is_found(text):
    assert strangers(text)
