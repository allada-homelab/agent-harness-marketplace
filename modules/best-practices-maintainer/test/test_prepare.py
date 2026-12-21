import json
import subprocess
import sys
from pathlib import Path

import pytest

PREPARE = Path(__file__).resolve().parents[1] / "skills" / "rules-sweep" / "scripts" / "prepare.py"


def git(cwd, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args], cwd=cwd, check=True, capture_output=True)


def release(repo, tag, files):
    for name, text in files.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", tag)
    git(repo, "tag", tag)


def changelog(*versions):
    return "# Changelog\n\n" + "".join(f"## {v}\n\n- change in {v}\n\n" for v in versions)


@pytest.fixture
def upstream(tmp_path):
    """A tool with releases 1.0.0, 1.1.0 and 1.2.0; 1.1.0 changes docs/a.md, 1.2.0 changes docs/b.md."""
    repo = tmp_path / "upstream"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    release(repo, "1.0.0", {"docs/a.md": "# A\n\nUse --old.\n", "docs/b.md": "# B\n", "CHANGELOG.md": changelog("1.0.0")})
    release(repo, "1.1.0", {"docs/a.md": "# A\n\nUse --new.\n", "CHANGELOG.md": changelog("1.1.0", "1.0.0")})
    release(repo, "1.2.0", {"docs/b.md": "# B\n\nMore.\n", "CHANGELOG.md": changelog("1.2.0", "1.1.0", "1.0.0")})
    domain = tmp_path / "tool.json"
    domain.write_text(json.dumps({
        "domain": "tool", "subject": "a tool", "out_of_scope": "", "live": "tool {tool}", "floors": "",
        "sources": [{"name": "tool", "repo": repo.as_uri(), "ref": "latest-tag", "paths": ["docs"], "changelog": ["CHANGELOG.md"]}],
    }))
    rules = tmp_path / "rules"
    (rules / "references" / "topic").mkdir(parents=True)
    (rules / "upstream.json").write_text(json.dumps({"checked": "2026-12-01", "sources": [{"name": "Tool", "repo": repo.as_uri(), "checked": "1.0.0"}]}))
    return domain, rules


def prepare(tmp_path, domain, rules, *extra):
    return subprocess.run([sys.executable, "-I", str(PREPARE), str(domain), str(tmp_path / "work"), str(rules), *extra],
                          text=True, capture_output=True)


def pieces(stdout):
    return [f for s in json.loads(stdout)["shards"] for f in s["files"]]


def test_delta_reads_changed_docs_as_diffs_and_changelog_entries_after_the_base(tmp_path, upstream):
    p = prepare(tmp_path, *upstream, "--delta", "tool=1.1.0")
    assert p.returncode == 0, p.stderr
    args = json.loads(p.stdout)
    assert args["mode"] == "delta"
    assert {k: args["sources"][0][k] for k in ("ref", "base")} == {"ref": "1.1.0", "base": "1.0.0"}
    [doc, log] = pieces(p.stdout)
    assert doc["path"] == "tool/docs/a.md"  # b.md did not change before 1.1.0
    assert "+Use --new." in Path(doc["diff"]).read_text()
    lines = (Path(args["root"]) / "tool/CHANGELOG.md").read_text().splitlines()
    assert lines[log["start"] - 1 : log["end"]] == ["## 1.1.0", "", "- change in 1.1.0", ""]


def test_full_mode_reads_every_doc_and_no_changelog(tmp_path, upstream):
    p = prepare(tmp_path, *upstream)
    assert p.returncode == 0, p.stderr
    assert json.loads(p.stdout)["mode"] == "full"
    assert [f["path"] for f in pieces(p.stdout)] == ["tool/docs/a.md", "tool/docs/b.md"]


def test_delta_skips_a_source_without_a_pin_and_reads_the_pinned_ones(tmp_path, upstream):
    domain, rules = upstream
    unpinned = tmp_path / "unpinned"
    unpinned.mkdir()
    git(unpinned, "init", "-q", "-b", "main")
    release(unpinned, "2.0.0", {"docs/c.md": "# C\n"})
    descriptor = json.loads(domain.read_text())
    descriptor["sources"].append({"name": "unpinned", "repo": unpinned.as_uri(), "ref": "latest-tag", "paths": ["docs"]})
    descriptor["live"] = "tool {tool}, unpinned {unpinned}"
    domain.write_text(json.dumps(descriptor))
    p = prepare(tmp_path, domain, rules, "--delta")
    assert p.returncode == 0, p.stderr
    assert "skipping unpinned: " in p.stderr
    args = json.loads(p.stdout)
    assert [s["name"] for s in args["sources"]] == ["tool"]
    assert args["live"] == "tool 1.2.0, unpinned 2.0.0"  # a skipped source still fills its version placeholder


def test_delta_with_no_pinned_source_fails(tmp_path, upstream):
    domain, rules = upstream
    (rules / "upstream.json").write_text(json.dumps({"checked": "2026-12-01", "sources": []}))
    p = prepare(tmp_path, domain, rules, "--delta")
    assert p.returncode != 0
    assert "skipping tool: " in p.stderr


def test_delta_matches_a_pin_whose_repo_url_ends_in_git(tmp_path, upstream):
    domain, rules = upstream
    pins = json.loads((rules / "upstream.json").read_text())
    pins["sources"][0]["repo"] += ".git"
    (rules / "upstream.json").write_text(json.dumps(pins))
    p = prepare(tmp_path, domain, rules, "--delta")
    assert p.returncode == 0, p.stderr
