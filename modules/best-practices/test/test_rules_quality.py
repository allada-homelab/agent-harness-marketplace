from pathlib import Path

import pytest
from test_rules_checklist import SKILL, copy_library, run


@pytest.fixture
def lib(tmp_path):
    """A copy of the library and its PY-030 rule file."""
    lib = copy_library(tmp_path / "lib")
    return lib / "tools" / "rules.py", next((lib / "skills" / SKILL / "references").rglob("PY-030--*.md"))


def add_to_how(rule: Path, text: str) -> None:
    rule.write_text(rule.read_text().replace("**When NOT to apply.**", f"{text}\n\n**When NOT to apply.**", 1))


def test_lint_warns_on_a_dated_statement_now_in_the_past(lib):
    rules, rule = lib
    add_to_how(rule, "The old API is scheduled to shut down on 2001-02-03.")
    p = run("lint", rules=rules)
    assert p.returncode == 0, p.stderr
    assert "PY-030--" in p.stderr and "'scheduled to shut down on 2001-02-03' is now in the past" in p.stderr


def test_lint_reports_a_source_line_with_no_url(lib):
    rules, rule = lib
    add_to_how(rule, "Source:\n\n> Use pytest.raises as a context manager.")
    p = run("lint", rules=rules)
    assert p.returncode == 1
    assert "PY-030--" in p.stderr and "a `Source:` has no URL after it" in p.stderr


def test_lint_warns_when_two_rule_sets_share_a_description(lib):
    rules, rule = lib
    uv_rule = next((rules.parents[1] / "skills" / "uv-best-practices" / "references").rglob("UVP-001--*.md"))
    desc = next(ln for ln in rule.read_text().splitlines() if ln.startswith("description: "))
    uv_text = uv_rule.read_text()
    uv_old = next(ln for ln in uv_text.splitlines() if ln.startswith("description: "))
    uv_rule.write_text(uv_text.replace(uv_old, desc, 1))
    p = run("lint", rules=rules)
    assert p.returncode == 0, p.stderr
    assert "description nearly matches" in p.stderr and "PY-030--" in p.stderr and "UVP-001--" in p.stderr


@pytest.fixture
def cited(lib, tmp_path):
    """PY-030 cites a local page through a Source line; returns rules.py and a function setting the quote."""
    rules, rule = lib
    for other in rule.parents[1].rglob("*--*.md"):  # the set's real citations would need the network
        other.write_text(other.read_text().replace("Source: ", "Source (offline): "))
    page = tmp_path / "page.html"
    page.write_text("<p>Use <code>pytest.raises</code> as a\n<em>context manager</em> , then check the message.</p>")
    text = rule.read_text()

    def quote(q, cite="Source: {url}\n\n> {q}"):
        rule.write_text(text)
        add_to_how(rule, cite.format(url=page.as_uri(), q=q))
    return rules, quote


def test_quotes_matches_a_quote_across_markup_spacing_and_an_ellipsis(cited):
    rules, quote = cited
    quote("Use `pytest.raises` as a context manager, … check the message. — pytest docs")
    p = run("quotes", SKILL, rules=rules)
    assert p.returncode == 0, p.stdout + p.stderr
    assert "1 quote(s) from 1 page(s): 0 missing, 0 unchecked" in p.stdout


def test_quotes_reads_text_after_a_bare_angle_bracket(cited):
    rules, quote = cited
    page = next(Path(rules.parents[2]).glob("page.html"))
    page.write_text("- Fixed sorting when a < b\n- Use pytest.raises as a context manager\n- Exit codes > 0 now fail\n")
    quote("Use pytest.raises as a context manager")
    p = run("quotes", SKILL, rules=rules)
    assert p.returncode == 0, p.stdout + p.stderr


def test_quotes_reports_a_quote_its_source_does_not_contain(cited):
    rules, quote = cited
    quote("Use pytest.raises as a decorator.")
    p = run("quotes", SKILL, rules=rules)
    assert p.returncode == 1
    assert "[MISSING]" in p.stdout and "PY-030--" in p.stdout


def test_quotes_checks_a_quote_cited_mid_sentence_in_a_list_item(cited):
    rules, quote = cited
    quote("Use pytest.raises as a decorator.", cite="- Check the message (Source: {url}):\n\n  > {q}")
    p = run("quotes", SKILL, rules=rules)
    assert p.returncode == 1
    assert "[MISSING]" in p.stdout and "PY-030--" in p.stdout
