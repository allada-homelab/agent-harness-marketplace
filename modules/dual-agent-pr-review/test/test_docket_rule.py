"""Findings nobody would fix before the merge are not argued between the reviewers. A verdict made for
them, or a workflow that puts them back on a docket, brings back the rounds that rule saves."""
import json
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / "skills" / "dual-agent-pr-review"


def test_the_workflow_argues_only_what_someone_would_fix_before_the_merge():
    workflow = " ".join((SKILL / "WORKFLOW.md").read_text().split())
    assert "**Only what someone would fix before the merge is argued:** a finding rated blocking, or one whose `action` is `fix-before-merge`." in workflow
    assert '"not cross-checked"' in workflow


def test_what_sonnet_does_on_a_codex_run_is_not_passed_off_as_codex():
    workflow = " ".join((SKILL / "WORKFLOW.md").read_text().split())
    assert "It cannot withdraw what Codex raised" in workflow
    assert '(codex: "with a second Claude model")' in workflow


def test_a_verdict_can_only_confirm_reject_or_revise():
    schema = json.loads((SKILL / "schemas" / "verdicts.json").read_text())
    verdict = schema["properties"]["verdicts"]["items"]["properties"]["verdict"]
    assert verdict["enum"] == ["CONFIRM", "REJECT", "REVISE"]
