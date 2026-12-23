"""pr_facts.py tells the reviewers what they cannot look up: which questions this diff raises,
and which version of a library is installed beside the one the PR locks. A question on every
small PR is noise, and a wrong version makes a false claim look proven."""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parents[1] / "skills" / "dual-agent-pr-review"
spec = importlib.util.spec_from_file_location("pr_facts", SKILL / "scripts" / "pr_facts.py")
pr_facts = importlib.util.module_from_spec(spec)
sys.dont_write_bytecode = True  # another test reads every file of the skill as text
spec.loader.exec_module(pr_facts)


def diff(path, removed=(), added=(), new=False):
    old = "/dev/null" if new else f"a/{path}"
    head = [f"diff --git a/{path} b/{path}", *(["new file mode 100644"] if new else []), f"--- {old}", f"+++ b/{path}", "@@ -1 +1 @@"]
    return "\n".join([*head, *(f"-{line}" for line in removed), *(f"+{line}" for line in added)]) + "\n"


def topics(text):
    titles = [q.split("**")[1] for q in pr_facts.questions(text)]
    return [topic for title in titles for topic in ("Tests", "query", "route", "code files") if topic in title]


@pytest.mark.parametrize(
    ("text", "want"),
    [
        (diff("app.py", ["x = 1"], ["x = 2"]), []),
        (diff("tests/test_a.py", ["def test_gone():", "def test_kept(a):"], ["def test_kept(b):"]), ["Tests"]),
        (diff("a.test.ts", ["  it('keeps the draft', () => {"]), ["Tests"]),
        (diff("dao.py", [], ["    return session.query(User).filter(User.id == i)"]), ["query"]),
        (diff("report.sql", [], ["SELECT id FROM users"]), ["query"]),
        (diff("dao.py", ["    q = s.query(User)"], ["        q = s.query(User)"]), []),
        (diff("list.ts", [], ["const names = users.filter((u) => u.active)"]), []),
        (diff("tests/test_dao.py", [], ["    session.query(User).all()"]), []),
        (diff("text.py", [], ['    return "".join(parts)']), []),
        (diff("routes.py", [], ['@api.router.post("/files")']), ["route"]),
        (diff("tools.py", [], ["@tool(NAME)"]), ["route"]),
        (diff("models.py", [], ["class Input(MyBaseToolInput):"]), []),
        (diff("pricing/rules.py", [], ["RATE = 2"], new=True), ["code files"]),
        (diff("tests/test_new.py", [], ["def test_new():"], new=True), []),
        (diff("docs/new.md", [], ["SELECT a page"], new=True), []),
    ],
)
def test_a_question_only_where_the_diff_raises_one(text, want):
    assert topics(text) == want


def test_a_question_names_what_raised_it():
    text = diff("tests/test_a.py", [f"def test_{n}():" for n in "abcdefg"])
    assert "`test_a`, `test_b`, `test_c`, `test_d`, `test_e` and 2 more" in pr_facts.questions(text)[0]


def write(path, text=""):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def python_package(env, name, version, files, own=False):
    write(env / f"{name}-{version}.dist-info" / "RECORD", "".join(f"{f},sha256=x,1\n" for f in files))
    if own:
        write(env / f"{name}-{version}.dist-info" / "direct_url.json", '{"url": "file:///repo/lib"}')


@pytest.fixture
def repo(tmp_path):
    """A main checkout with dependencies, a second worktree without, and the PR's worktree."""
    main = tmp_path / "main"
    write(main / "README")
    for args in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@example.test", "commit", "-qm", "x"], ["worktree", "add", "-q", "--detach", str(tmp_path / "second")]):
        subprocess.run(["git", "-C", str(main), *args], check=True)
    env = main / "svc" / ".venv" / "lib" / "python3.12" / "site-packages"
    python_package(env, "pydantic", "2.9.1", ["pydantic/__init__.py", "pydantic/fields.py"])
    python_package(env, "PyYAML", "6.0.2", ["yaml/__init__.py"])
    python_package(env, "google_storage", "3.0", ["google/cloud/storage/__init__.py"])
    for other in "abc":
        python_package(env, f"google_{other}", "1.0", [f"google/cloud/{other}/__init__.py"])
    python_package(env, "ourlib", "0.1", ["ourlib/__init__.py"], own=True)
    for name, version in (("react", "18.3.1"), ("@scope/ui", "2.0.0")):
        write(main / "web" / "node_modules" / name / "package.json", json.dumps({"name": name, "version": version}))
    pr = tmp_path / "pr"
    write(pr / "svc" / "uv.lock", '[[package]]\nname = "pydantic"\nversion = "2.11.0"\n\n[[package]]\nname = "pyyaml"\nversion = "6.0.2"\n')
    write(pr / "svc" / "app" / "a.py", "import os\nimport yaml\nfrom pydantic.fields import Field\nfrom google.cloud import storage\nfrom google.cloud import (\n    a,\n)\nfrom ourlib import x\nfrom . import y\n")
    write(pr / "web" / "src" / "a.tsx", "import React from 'react'\nimport { B } from '@scope/ui/button'\nimport x from './x'\nimport p from 'products/a'\n")
    write(pr / "web" / "bun.lock", '    "react": ["react@18.3.1", "", {}],\n    "@scope/ui": ["@scope/ui@2.1.0", "", {}],\n')
    return tmp_path


def table(repo, checkout, changed):
    return {name: (version, pins) for _, rows in pr_facts.libraries(repo / checkout, repo / "pr", changed) for name, version, pins in rows}


@pytest.mark.parametrize("checkout", ["main", "second"])
def test_installed_beside_locked(repo, checkout):
    assert table(repo, checkout, ["svc/app/a.py", "gone.py"]) == {
        "pydantic": ("2.9.1", ["2.11.0"]),
        "PyYAML": ("6.0.2", ["6.0.2"]),
        "google_storage": ("3.0", []),
    }


@pytest.mark.parametrize(
    ("lock", "text"),
    [
        ("bun.lock", None),
        ("pnpm-lock.yaml", "packages:\n\n  '@scope/ui@2.1.0':\n    x: 1\n\n  react@18.3.1:\n    x: 1\n"),
        ("package-lock.json", '{"packages": {"node_modules/react": {\n "version": "18.3.1"}, "node_modules/@scope/ui": {\n "version": "2.1.0"}}}'),
        ("yarn.lock", '"@scope/ui@^2.0.0":\n  version "2.1.0"\n\nreact@^18.0.0:\n  version "18.3.1"\n'),
    ],
)
def test_node_locks(repo, lock, text):
    if text:
        (repo / "pr" / "web" / "bun.lock").unlink()
        write(repo / "pr" / "web" / lock, text)
    assert table(repo, "main", ["web/src/a.tsx"]) == {"react": ("18.3.1", ["18.3.1"]), "@scope/ui": ("2.0.0", ["2.1.0"])}


def test_the_table_says_when_the_source_is_another_version(repo, capsys):
    out = repo / "libraries.md"
    pr_facts.write_libraries(repo / "main", repo / "pr", ["svc/app/a.py"], out)
    text = out.read_text()
    assert "- pydantic 2.9.1, but the PR locks 2.11.0: this source is another version" in text
    assert "- PyYAML 6.0.2, same as the PR locks" in text
    assert "- google_storage 3.0, no locked version found" in text
    env = str(repo / "main" / "svc" / ".venv" / "lib" / "python3.12" / "site-packages")
    assert capsys.readouterr().out.strip() == env and env in text


def test_every_brief_carries_the_facts_and_the_merge_base():
    for brief in ("review", "reconciliation", "comment"):
        text = (SKILL / "references" / f"{brief}-brief.md").read_text()
        for fact in ("{{MERGE_BASE}}", "{{RUN_DIR}}/checks.md", "{{RUN_DIR}}/libraries.md"):
            assert fact in text, (brief, fact)


def test_an_authorization_gap_blocks_until_a_guard_is_cited():
    for text in ("references/review-brief.md", "references/reconciliation-brief.md", "WORKFLOW.md"):
        flat = " ".join((SKILL / text).read_text().lower().replace("*", "").split())
        assert "authorization gap" in flat and "guard" in flat.split("authorization gap", 1)[1][:200], text


def test_every_finding_says_who_hits_it():
    finding = json.loads((SKILL / "schemas" / "findings.json").read_text())["properties"]["findings"]["items"]
    assert "impact" in finding["required"]
    # Codex accepts a schema only when it requires every property.
    assert set(finding["required"]) == set(finding["properties"])
