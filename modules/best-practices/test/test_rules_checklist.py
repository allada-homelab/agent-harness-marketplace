import json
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


def copy_library(lib):
    """A copy of the rule library to edit in a test, with its own rules.py."""
    for d in ("tools", "skills"):
        shutil.copytree(RULES.parents[1] / d, lib / d)
    for f in ("index.md", "CONVENTIONS.md"):
        shutil.copy(RULES.parents[1] / f, lib / f)
    return lib


def mark(path, status, evidence):
    """Fill Status and Evidence on every `todo` row."""
    row = re.compile(r"^(\|.*?)\| todo \| \|$", re.M)
    path.write_text(row.sub(rf"\1| {status} | {evidence} |", path.read_text()))


def set_row(path, rule_id, status, evidence):
    row = re.compile(rf"^(\| {rule_id} \|.*)\|[^|]*\|[^|]*\|$", re.M)
    path.write_text(row.sub(rf"\1| {status} | {evidence} |", path.read_text()))


def verify(out):
    return run("checklist", "--verify", str(out))


@pytest.fixture(autouse=True)
def results_dir(tmp_path, monkeypatch):
    """Keep every verify's record out of the real results store."""
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    return tmp_path / "state" / "best-practices" / "results"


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
    lib = copy_library(tmp_path_factory.mktemp("lib"))
    rule = next((lib / "skills" / SKILL / "references").rglob("PY-030--*.md"))
    rule.write_text(rule.read_text().replace("\n---\n", "\nx-bp-optional: true\n---\n", 1))
    return lib / "tools" / "rules.py", rule


def test_optional_rule_is_left_out_by_default(flagged, tmp_path):
    rules, rule = flagged
    n = sum("\nx-bp-optional: true\n" in f.read_text() for f in rule.parents[1].rglob("PY-*.md"))
    p = run("checklist", str(tmp_path / "cl"), SKILL, rules=rules)
    assert p.returncode == 0, p.stderr
    assert "| PY-030 |" not in (tmp_path / "cl" / SKILL / "testing.md").read_text()
    assert f"{n} rule(s) marked `x-bp-optional: true` are left out" in (tmp_path / "cl" / "00-overview.md").read_text()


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
        (r"`git grep -lE '\basyncio' -- '*.py'`", r"no `\b`"),
        (r"`git grep -lE '^\s*import asyncio' -- '*.py'`", r"no `\s`"),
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


@pytest.fixture
def pinned(tmp_path):
    """A copy of the library whose uv set watches one local repo tagged v1.2.0 and v1.3.1."""
    lib = copy_library(tmp_path / "lib")
    repo = tmp_path / "upstream"
    git = lambda *a: subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True)
    repo.mkdir()
    git("init", "-q")
    git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "--allow-empty", "-m", "one")
    git("tag", "v1.2.0")
    git("tag", "v1.3.1")
    pins = lib / "skills" / "uv-best-practices" / "upstream.json"

    def pin(checked):
        pins.write_text(json.dumps({"checked": "2026-01-02", "sources": [
            {"name": "tool", "repo": str(repo), "tag_prefix": "v", "checked": checked}, {"name": "a doc site"}]}))
    return lib / "tools" / "rules.py", pin


@pytest.mark.parametrize("checked, rc, status", [("1.2.0", 1, "moved"), ("1.3", 0, "current")])
def test_pins_compares_each_pin_with_the_newest_release(pinned, checked, rc, status):
    rules, pin = pinned
    pin(checked)
    p = run("pins", "uv-best-practices", rules=rules)
    assert p.returncode == rc, p.stdout + p.stderr
    assert re.search(rf"tool +{re.escape(checked)} +1\.3\.1 +{status}", p.stdout)
    assert re.search(r"a doc site +not watched", p.stdout)


def test_render_writes_the_checked_paragraph_and_lint_rejects_a_bad_pin(pinned):
    rules, pin = pinned
    pin("1.2.0")
    assert run("render", "--check", rules=rules).returncode == 1
    assert run("render", rules=rules).returncode == 0
    skill_md = (rules.parents[1] / "skills" / "uv-best-practices" / "SKILL.md").read_text()
    assert "Rules were last checked on 2026-01-02 against tool 1.2.0 and a doc site." in skill_md
    pin("latest")
    p = run("lint", rules=rules)
    assert p.returncode == 1
    assert "with a repo, checked is a release" in p.stderr


def overview_row(out, group):
    """The overview row for a tag (`workspace`) or the `every project` row."""
    key = group if group == "every project" else f"`{group}`"
    return next(ln for ln in (out / "00-overview.md").read_text().splitlines() if ln.startswith(f"| {key} |"))


def test_repo_prefills_tag_rows_from_their_detect_commands(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "pyproject.toml").write_text('[project]\nname = "x"\n\n[tool.uv.workspace]\nmembers = ["pkgs/*"]\n')
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "add", "pyproject.toml"], check=True)
    out = tmp_path / "cl"
    p = run("checklist", str(out), "uv-best-practices", "--repo", str(repo))
    assert p.returncode == 0, p.stderr
    assert re.search(r"\| applies \| `pyproject.toml` \|$", overview_row(out, "workspace"))
    assert overview_row(out, "scripts").endswith("| n/a | detect: no match |")
    assert overview_row(out, "every project").endswith("| todo | |")  # a judgment, never prefilled
    assert re.search(r"prefilled .*: \d+ applies, \d+ n/a, 0 left todo", p.stdout)


def test_repo_leaves_a_failing_detect_todo_with_its_error(tmp_path):
    plain = tmp_path / "not-a-repo"
    plain.mkdir()
    out = tmp_path / "cl"
    p = run("checklist", str(out), "uv-best-practices", "--repo", str(plain))
    assert p.returncode == 0, p.stderr
    assert re.search(r"\| todo \| detect failed \(exit \d+\): .*not a git repository", overview_row(out, "workspace"))
    assert verify(out).returncode == 1


def first_rule(out):
    """The ID of the first rule row in the checklist's first topic file."""
    topic = sorted((out / SKILL).glob("*.md"))[0]
    return re.search(r"^\| ([A-Z]+-\d+) \|", topic.read_text(), re.M).group(1), topic


def records(results_dir):
    return [json.loads(f.read_text()) for f in sorted(results_dir.glob("*.json"))]


def test_verify_records_each_rules_status_outside_the_checkout(filled, results_dir):
    rule, topic = first_rule(filled)
    set_row(topic, rule, "fix", "pyproject.toml:3")
    assert verify(filled).returncode == 0
    (rec,) = records(results_dir)
    assert rec["rules"][rule] == "fix"
    assert set(rec["rules"].values()) == {"pass", "fix"}


def test_reverifying_a_checklist_replaces_its_record(filled, results_dir):
    rule, topic = first_rule(filled)
    assert verify(filled).returncode == 0
    set_row(topic, rule, "review", "who owns the lockfile?")
    assert verify(filled).returncode == 0
    (rec,) = records(results_dir)
    assert rec["rules"][rule] == "review"


def test_failed_verify_records_nothing(out, results_dir):
    assert verify(out).returncode == 1
    assert records(results_dir) == []


def test_rows_skipped_by_an_na_tag_are_recorded_as_skipped(filled, results_dir):
    overview = filled / "00-overview.md"
    tag = re.search(r"^\| `([a-z-]+)` \|", overview.read_text(), re.M).group(1)
    overview.write_text(re.sub(rf"^(\| `{tag}` \|.*\|) applies \| [^|]* \|$", r"\1 n/a | detect: no match |",
                               overview.read_text(), flags=re.M))
    assert verify(filled).returncode == 0
    (rec,) = records(results_dir)
    assert "skipped" in rec["rules"].values()


def test_checklist_repo_names_the_audited_commit_in_the_record(tmp_path, results_dir):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "pyproject.toml").write_text('[project]\nname = "x"\n')
    git = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com"]
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run([*git, "remote", "add", "origin", "https://token@example.com/org/x.git"], check=True)
    subprocess.run([*git, "add", "pyproject.toml"], check=True)
    subprocess.run([*git, "commit", "-qm", "x"], check=True)
    head = subprocess.run([*git, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    out = tmp_path / "cl"
    assert run("checklist", str(out), SKILL, "--repo", str(repo)).returncode == 0
    mark(out / "00-overview.md", "applies", "detect: matched")
    for f in (out / SKILL).glob("*.md"):
        mark(f, "pass", "pyproject.toml:1")
    assert verify(out).returncode == 0
    (rec,) = records(results_dir)
    assert (rec["repo"], rec["commit"]) == ("https://example.com/org/x.git", head)  # credentials dropped


def test_results_counts_each_rules_statuses_across_audits(tmp_path, results_dir):
    for name, status in (("a", "pass"), ("b", "n/a")):
        out = tmp_path / name
        assert run("checklist", str(out), SKILL).returncode == 0
        mark(out / "00-overview.md", "applies", "detect: matched")
        for f in (out / SKILL).glob("*.md"):
            mark(f, status, "pyproject.toml:1")
        assert verify(out).returncode == 0
    rule, _ = first_rule(tmp_path / "a")
    p = run("results")
    assert p.returncode == 0, p.stderr
    assert "2 audit(s) of 2 repo(s)" in p.stdout
    assert re.search(rf"^{rule}\s+2\s+1\s+0\s+0\s+1\s+0$", p.stdout, re.M)


def test_archived_rule_is_hidden_and_can_come_back(tmp_path):
    lib = copy_library(tmp_path / "lib")
    rules, refs = lib / "tools" / "rules.py", lib / "skills" / SKILL / "references"
    rule = next(refs.rglob("PY-044--*.md"))
    before = rule.read_text()
    other = next(refs.rglob("PY-043--*.md"))
    stub = rule.with_name("PY-998--retired.md")
    stub.write_text("---\ntype: Best-Practice Rule\ntitle: PY-998 (retired)\ndescription: Retired; folded into another rule.\n"
                    f"status: deprecated\nsuperseded_by: {rule.name}\n---\n\nRetired.\n")
    other.write_text(other.read_text() + f"\nSee [PY-044]({rule.name}).\n")

    assert run("archive", "PY-044", rules=rules).returncode == 0
    assert run("render", rules=rules).returncode == 0
    p = run("lint", rules=rules)
    assert p.returncode == 0, p.stderr
    kept = lib / "archive" / SKILL / "async" / rule.name
    assert kept.read_text() == before
    assert other.read_text().endswith("See PY-044.\n")
    assert "PY-044" not in (refs / "async" / "index.md").read_text()
    assert run("checklist", str(tmp_path / "cl"), SKILL, "--include-optional", rules=rules).returncode == 0
    assert "| PY-044 |" not in (tmp_path / "cl" / SKILL / "async.md").read_text()

    assert run("unarchive", "PY-044", rules=rules).returncode == 0
    assert rule.read_text() == before and not kept.exists()
    assert run("render", rules=rules).returncode == 0
    assert "PY-044" in (refs / "async" / "index.md").read_text()


def test_archived_number_is_not_reused(tmp_path):
    lib = copy_library(tmp_path / "lib")
    rules, refs = lib / "tools" / "rules.py", lib / "skills" / SKILL / "references"
    last = max(int(f.name[3:6]) for f in refs.rglob("PY-*.md"))
    assert run("archive", f"PY-{last:03d}", rules=rules).returncode == 0
    p = run("new", SKILL, "async", "PY", "next-rule", "Next rule", rules=rules)
    assert f"PY-{last + 1:03d}--next-rule.md" in p.stdout, p.stderr


@pytest.mark.parametrize("command, message", [("archive", "not an active rule"), ("unarchive", "not an archived rule")])
def test_unknown_id_moves_nothing(tmp_path, command, message):
    lib = copy_library(tmp_path / "lib")
    p = run(command, "PY-044", "PY-999", rules=lib / "tools" / "rules.py")
    assert p.returncode == 1 and message in p.stderr
    assert not (lib / "archive").exists()
