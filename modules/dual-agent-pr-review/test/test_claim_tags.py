"""Every reviewer output must tag claims about external behaviour CONFIRMED (<cite>) or
INFERRED, because the judge keeps an INFERRED or untagged claim out of Blocking. A brief or
schema that drops the rule lets an unchecked claim about a library or CLI block a merge."""
import json
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parents[1] / "skills" / "dual-agent-pr-review"


@pytest.mark.parametrize("schema, items", [
    ("findings", "findings"), ("verdicts", "verdicts"), ("comment-verdicts", "assessments"),
])
def test_every_output_schema_requires_tagged_evidence(schema, items):
    s = json.loads((SKILL / "schemas" / f"{schema}.json").read_text())
    evidence = s["properties"][items]["items"]["properties"]["evidence"]["description"]
    assert "CONFIRMED (" in evidence and "INFERRED" in evidence


@pytest.mark.parametrize("brief", ["review-brief.md", "reconciliation-brief.md", "comment-brief.md"])
def test_every_reviewer_brief_states_the_tags(brief):
    text = (SKILL / "references" / brief).read_text()
    assert "CONFIRMED (<cite>)" in text and "INFERRED" in text


def test_the_judge_never_counts_an_inferred_claim_as_blocking():
    assert "**An external-behaviour claim blocks only when CONFIRMED.**" in (SKILL / "SKILL.md").read_text()
    assert "- **needs-check**: it rests on a claim about external behaviour that is tagged `INFERRED`" in (SKILL / "WORKFLOW.md").read_text()


def test_the_retired_spellings_are_gone():
    texts = [p.read_text() for p in SKILL.rglob("*") if p.is_file()]
    assert not any("UNVERIFIED-RUNTIME" in t or "unverifiable: external" in t for t in texts)
