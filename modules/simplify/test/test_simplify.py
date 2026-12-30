import json
import re
from pathlib import Path

import yaml

MODULE = Path(__file__).resolve().parents[1]
REPO = MODULE.parents[1]
SKILL_MD = MODULE / "skills" / "simplify" / "SKILL.md"
REVIEWER_MD = MODULE / "agents" / "reviewer.md"


def _frontmatter(path: Path) -> tuple[dict, str]:
    text = path.read_text(encoding="utf-8")
    assert text.startswith("---\n"), f"{path} missing frontmatter"
    end = text.index("\n---", 4)
    return yaml.safe_load(text[4:end]), text[end + 4 :]


def test_skill_and_agent_lenses_match():
    _, skill_body = _frontmatter(SKILL_MD)
    _, agent_body = _frontmatter(REVIEWER_MD)

    m = re.search(r"dispatched once\s+per lens:\s+([^\n.]+)", skill_body)
    assert m, "SKILL.md must list the lenses dispatched to simplify:reviewer"
    skill_lenses = re.findall(r"`([a-z]+)`", m.group(1))

    lenses_section = agent_body.split("## Lenses", 1)[1].split("## Not a finding", 1)[0]
    agent_lenses = re.findall(r"^\*\*([a-z]+)\*\*$", lenses_section, re.M)

    assert skill_lenses == ["reuse", "simplification", "efficiency", "altitude"]
    assert agent_lenses == skill_lenses, f"lens mismatch: SKILL={skill_lenses}, agent={agent_lenses}"


def test_skill_relative_agent_path_resolves():
    _, skill_body = _frontmatter(SKILL_MD)
    refs = set(re.findall(r"`(\./\.\./\.\./agents/[^`]+)`", skill_body))
    assert refs == {"./../../agents/reviewer.md"}
    for ref in refs:
        resolved = (SKILL_MD.parent / ref).resolve()
        assert resolved == REVIEWER_MD.resolve() and resolved.is_file()


def test_reviewer_agent_matches_contract():
    fm, body = _frontmatter(REVIEWER_MD)
    spec = json.loads((REPO / "agent-contract" / "fields.json").read_text(encoding="utf-8"))
    assert fm["name"] == "reviewer"
    for req in spec["required"]:
        assert str(fm.get(req, "")).strip()
    assert "model" not in fm, "portable agents must inherit the session model"
    tools = [t.strip() for t in fm["tools"].split(",")]
    assert all(t in spec["claudeTools"] for t in tools)
    assert "--stat" in body
    assert "proposal-only" in body
    assert "**Skip if**" in body


def test_skill_covers_pr_flow_untracked_and_fallback_disclosure():
    fm, body = _frontmatter(SKILL_MD)
    assert fm["name"] == "simplify"
    module = json.loads((MODULE / "plugin.json").read_text(encoding="utf-8"))
    assert "claude" not in module["extensions"]["io.github.allada-homelab"]["harnesses"], "Claude Code has a /simplify of its own"
    assert "pr-flow start --pr" in body
    assert "ls-files" in body and "--others" in body
    assert "single-pass" in body
