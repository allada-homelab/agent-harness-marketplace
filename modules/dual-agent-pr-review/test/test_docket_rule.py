"""Findings nobody rates blocking are not argued between the reviewers. A verdict made for
them, or a workflow that puts them back on a docket, brings back the rounds that rule saves."""
import json
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / "skills" / "dual-agent-pr-review"


def test_the_workflow_argues_only_blocking_findings():
    workflow = (SKILL / "WORKFLOW.md").read_text()
    assert "**Only what someone rates blocking is argued.**" in workflow
    assert '"not cross-checked"' in workflow


def test_what_sonnet_does_on_a_codex_run_is_not_passed_off_as_codex():
    workflow = " ".join((SKILL / "WORKFLOW.md").read_text().split())
    assert "It cannot withdraw what Codex raised" in workflow
    assert '(codex: "with a second Claude model")' in workflow


def test_no_verdict_is_left_for_a_minor_finding():
    schema = json.loads((SKILL / "schemas" / "verdicts.json").read_text())
    verdict = schema["properties"]["verdicts"]["items"]["properties"]["verdict"]
    assert verdict["enum"] == ["CONFIRM", "REJECT", "REVISE"]
