"""bin/render.py: one plugin.json per module in, every other manifest out."""
import importlib.util
import json
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("render", ROOT / "bin" / "render.py")
render = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(render)


class Repo:
    def __init__(self, root):
        self.root = root
        self.write("package.json", json.dumps({"name": "r", "repository": "github:o/r", "pi": {"skills": []}}))
        self.write(".claude-plugin/marketplace.json", json.dumps({"name": "r", "plugins": [{"name": "gone"}]}))
        self.write("README.md", "# r\n\n" + "\n".join(render.TABLE) + "\n\nend\n")

    def write(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def module(self, folder, harnesses, skill=None, hooks=False, **source):
        """`skill` is the skill's own `harness:` value, "" for none; None for a module without skills."""
        ours = {"harnesses": harnesses, **source.pop("ours", {})}
        self.write(f"modules/{folder}/plugin.json", json.dumps(
            {"version": "1.0.0", "description": "Does it. And more.", "license": "MIT",
             "extensions": {render.NAMESPACE: ours}} | source))
        if skill is not None:
            scope = f"harness: {skill}\n" if skill else ""
            self.write(f"modules/{folder}/skills/{folder}/SKILL.md", f"---\nname: {folder}\ndescription: Helps.\n{scope}---\nHi\n")
        if hooks:
            self.write(f"modules/{folder}/hooks/hooks.json", "{}")

    def read(self, rel):
        text = (self.root / rel).read_text()
        return json.loads(text) if rel.endswith(".json") else yaml.safe_load(text) if rel.endswith(".yaml") else text

    def problems(self):
        return "\n".join(render.outputs(self.root)[1])


@pytest.fixture
def repo(tmp_path):
    return Repo(tmp_path)


def test_a_version_is_written_once_and_reaches_every_manifest(repo):
    repo.module("a", ["claude", "pi", "dsh"], skill="", version="4.5.6")
    assert render.main(["--write"], repo.root) == 0
    assert {repo.read(f"modules/a/{f}")["version"] for f in ("plugin.json", ".claude-plugin/plugin.json", "package.json")} == {"4.5.6"}
    assert [(p["name"], p["version"]) for p in repo.read(".claude-plugin/marketplace.json")["plugins"]] == [("a", "4.5.6")]
    assert repo.read("modules/index.yaml")["modules"][0]["version"] == "4.5.6"
    assert render.main(["--check"], repo.root) == 0


def test_a_hooks_only_module_is_listed_where_it_says_it_runs(repo):
    """edit-lint and sleep-guard were missing from pi's list, because pi was guessed from skills."""
    repo.module("guard", ["claude", "pi"], hooks=True)
    assert render.main(["--write"], repo.root) == 0
    assert repo.read("modules/index.yaml")["modules"][0]["harness"] == ["claude", "pi"]
    assert repo.read("modules/guard/plugin.json")["keywords"] == ["claude-code", "pi"]


def test_a_claude_only_module_promises_nothing_to_the_others(repo):
    repo.module("solo", ["claude"], skill="[claude]")
    repo.module("wide", ["pi", "hermes"], skill="")
    assert render.main(["--write"], repo.root) == 0
    assert repo.read("modules/solo/plugin.json")["keywords"] == ["agent-skills", "claude-code"]
    assert repo.read("package.json")["pi"]["skills"] == ["modules/*/skills/*", "!modules/solo/**"]
    assert [p["name"] for p in repo.read(".claude-plugin/marketplace.json")["plugins"]] == ["solo"]
    assert not (repo.root / "modules/wide/.claude-plugin").exists()
    assert "| [wide](modules/wide/README.md) | pi, hermes | Does it. |" in repo.read("README.md")


def test_claude_settings_reach_only_claudes_manifest(repo):
    repo.module("a", ["claude"], skill="", ours={"claude": {"userConfig": {"url": {"type": "string"}}}})
    assert render.main(["--write"], repo.root) == 0
    assert repo.read("modules/a/.claude-plugin/plugin.json")["userConfig"] == {"url": {"type": "string"}}
    assert set(repo.read("modules/a/plugin.json")) <= set(render.FIELDS)


def test_the_schema_is_the_one_hermes_loads(repo):
    repo.module("a", ["hermes"], skill="")
    assert render.main(["--write"], repo.root) == 0
    assert repo.read("modules/a/plugin.json")["$schema"] == "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"


@pytest.mark.parametrize("given, says", [
    ({"harnesses": []}, "must be a list drawn from"),
    ({"harnesses": ["claude", "vim"]}, "must be a list drawn from"),
    ({"harnesses": ["claude", "pi"], "skill": "[claude]"}, "names pi, but no skill is for pi"),
    ({"harnesses": ["claude"], "skill": "[claude, pi]"}, "is for ['pi'], which the module does not name"),
    ({"harnesses": ["claude"], "version": "1.0"}, "is not X.Y.Z"),
    ({"harnesses": ["claude"], "license": ""}, "license is missing"),
    ({"harnesses": ["claude"], "name": "b"}, "!= directory"),
    ({"harnesses": ["claude"], "hooks_dir": "x"}, "outside the closed schema"),
    ({"harnesses": ["pi"], "ours": {"claude": {"types": "x"}}}, "does not run on claude"),
    ({"harnesses": ["claude"], "ours": {"claude": {"version": "2.0.0"}}}, "repeats ['version']"),
])
def test_a_wrong_source_is_named_and_nothing_is_written(repo, capsys, given, says):
    repo.module("a", **given)
    before = {p: p.read_text() for p in repo.root.rglob("*") if p.is_file()}
    assert render.main(["--write"], repo.root) == 1
    assert says in capsys.readouterr().out
    assert {p: p.read_text() for p in repo.root.rglob("*") if p.is_file()} == before


def test_a_hand_edit_of_a_generated_file_fails_the_check(repo, capsys):
    repo.module("a", ["claude"], skill="")
    render.main(["--write"], repo.root)
    repo.write("modules/a/.claude-plugin/plugin.json", json.dumps({"name": "a", "version": "9.9.9"}))
    assert render.main(["--check"], repo.root) == 1
    assert "modules/a/.claude-plugin/plugin.json is stale" in capsys.readouterr().out


def test_leftovers_that_nothing_generates_are_named(repo):
    repo.module("a", ["pi"], skill="")
    repo.write("modules/a/.claude-plugin/plugin.json", "{}")
    repo.write("modules/a/.mcp.json", "{}")
    (repo.root / "modules/stray").mkdir()
    found = repo.problems()
    for part in ("modules/a/.claude-plugin/plugin.json: nothing generates it", "modules/a/.mcp.json: nothing generates it",
                 "modules/stray: no plugin.json"):
        assert part in found


def test_a_source_that_is_not_json_is_named(repo):
    repo.write("modules/a/plugin.json", "{,}")
    with pytest.raises(SystemExit, match=r"modules/a/plugin\.json: not valid JSON"):
        render.main(["--check"], repo.root)
