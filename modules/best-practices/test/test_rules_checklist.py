import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

RULES = Path(__file__).resolve().parents[1] / "tools" / "rules.py"
SKILL = "python-best-practices"


def run(*args, rules=RULES):
    return subprocess.run([sys.executable, str(rules), *args], text=True, capture_output=True)


def mark(path, status, evidence):
    """Fill Status and Evidence on every `todo` row."""
    row = re.compile(r"^(\|.*?)\| todo \| \|$", re.M)
    path.write_text(row.sub(rf"\1| {status} | {evidence} |", path.read_text()))


def set_row(path, rule_id, status, evidence):
    row = re.compile(rf"^(\| {rule_id} \|.*)\|[^|]*\|[^|]*\|$", re.M)
    path.write_text(row.sub(rf"\1| {status} | {evidence} |", path.read_text()))


def verify(out):
    return run("checklist", "--verify", str(out))


@pytest.fixture
def out(tmp_path):
    out = tmp_path / "cl"
    p = run("checklist", str(out), SKILL)
    assert p.returncode == 0, p.stderr
    return out


@pytest.fixture
def filled(out):
    """A checklist where every row is marked with evidence."""
    mark(out / "00-overview.md", "applies", "detect: matched")
    for f in (out / SKILL).glob("*.md"):
        mark(f, "pass", "pyproject.toml:1")
    return out


def test_fresh_checklist_fails_verify(out):
    p = verify(out)
    assert p.returncode == 1
    assert "still todo" in p.stderr


def test_fully_marked_checklist_passes_verify(filled):
    p = verify(filled)
    assert p.returncode == 0, p.stderr
    assert "0 problem(s)" in p.stdout


def test_na_tag_in_overview_exempts_that_tags_rows(filled):
    set_row(filled / "00-overview.md", "`pytest`", "n/a", "detect: no match")
    set_row(filled / SKILL / "testing.md", "PY-030", "todo", "")  # PY-030 sits under `When: pytest`
    p = verify(filled)
    assert p.returncode == 0, p.stderr
    assert "skipped" in p.stdout


def test_untagged_rows_stay_required_when_a_tag_is_na(filled):
    set_row(filled / "00-overview.md", "`pytest`", "n/a", "detect: no match")
    set_row(filled / SKILL / "testing.md", "PY-035", "todo", "")  # PY-035 applies to every project
    assert verify(filled).returncode == 1


def test_na_skill_needs_no_topic_files(out):
    mark(out / "00-overview.md", "n/a", "no python files")
    for f in (out / SKILL).glob("*.md"):
        f.unlink()
    p = verify(out)
    assert p.returncode == 0, p.stderr


def test_marked_row_without_evidence_fails(filled):
    set_row(filled / SKILL / "testing.md", "PY-030", "pass", "")
    p = verify(filled)
    assert p.returncode == 1
    assert "PY-030: pass without evidence" in p.stderr


def test_unknown_status_fails(filled):
    set_row(filled / SKILL / "testing.md", "PY-030", "ok", "x.py:1")
    p = verify(filled)
    assert p.returncode == 1
    assert "PY-030: status 'ok'" in p.stderr


def test_refuses_to_overwrite_a_checklist(out):
    p = run("checklist", str(out), SKILL)
    assert p.returncode != 0
    assert "not empty" in p.stderr


def test_refuses_unknown_skill(tmp_path):
    p = run("checklist", str(tmp_path / "cl"), "no-such-skill")
    assert p.returncode != 0
    assert "no rules in: no-such-skill" in p.stderr


@pytest.fixture(scope="module")
def flagged(tmp_path_factory):
    """A copy of the library with PY-030 marked optional, and its rules.py."""
    lib = tmp_path_factory.mktemp("lib")
    for d in ("tools", "skills"):
        shutil.copytree(RULES.parents[1] / d, lib / d)
    for f in ("index.md", "CONVENTIONS.md"):
        shutil.copy(RULES.parents[1] / f, lib / f)
    rule = next((lib / "skills" / SKILL / "references").rglob("PY-030--*.md"))
    rule.write_text(rule.read_text().replace("\n---\n", "\nx-bp-optional: true\n---\n", 1))
    return lib / "tools" / "rules.py", rule


def test_optional_rule_is_left_out_by_default(flagged, tmp_path):
    rules, _ = flagged
    p = run("checklist", str(tmp_path / "cl"), SKILL, rules=rules)
    assert p.returncode == 0, p.stderr
    assert "| PY-030 |" not in (tmp_path / "cl" / SKILL / "testing.md").read_text()
    assert "1 rule(s) marked `x-bp-optional: true` are left out" in (tmp_path / "cl" / "00-overview.md").read_text()


def test_include_optional_keeps_the_rule(flagged, tmp_path):
    rules, _ = flagged
    p = run("checklist", str(tmp_path / "cl"), SKILL, "--include-optional", rules=rules)
    assert p.returncode == 0, p.stderr
    assert "| PY-030 |" in (tmp_path / "cl" / SKILL / "testing.md").read_text()
    assert "left out" not in (tmp_path / "cl" / "00-overview.md").read_text()


def test_lint_accepts_true_and_rejects_other_values(flagged):
    rules, rule = flagged
    assert run("lint", rules=rules).returncode == 0
    text = rule.read_text()
    rule.write_text(text.replace("x-bp-optional: true", "x-bp-optional: yes-please"))
    try:
        p = run("lint", rules=rules)
    finally:
        rule.write_text(text)
    assert p.returncode == 1
    assert "x-bp-optional must be `true` (or omitted)" in p.stderr


@pytest.mark.parametrize(
    "cell, message",
    [
        ("`git grep -qE 'async def ' -- '*.py'`", "must print what it matched"),
        ("`git ls-files '*.py'`; or `git grep -l asyncio`", "must be one command in one code span"),
        ("`git ls-files '*.py' && git grep -l asyncio`", "must be one command in one code span"),
        ("`git grep -E asyncio --quiet -- '*.py'`", "must print what it matched"),
    ],
)
def test_lint_rejects_a_detect_cell_that_is_not_one_printing_command(flagged, cell, message):
    rules, _ = flagged
    skill_md = rules.parents[1] / "skills" / SKILL / "SKILL.md"
    text = skill_md.read_text()
    row = next(ln for ln in text.splitlines() if ln.startswith("| `asyncio` |"))
    skill_md.write_text(text.replace(row, f"| `asyncio` | The code uses asyncio | {cell} |"))
    try:
        p = run("lint", rules=rules)
    finally:
        skill_md.write_text(text)
    assert p.returncode == 1
    assert message in p.stderr
