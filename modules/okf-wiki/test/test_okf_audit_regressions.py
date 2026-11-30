import json
import sqlite3

import pytest
from okf_testlib import GOOD_META, concept, git, hook, okf, run


# 1. _migrate_verify() on empty `## Verify` and `## Verify\n\n## Next`
def test_migrate_verify_handles_empty_verify_and_following_section(repo):
    empty_end = "\n# Title\n\nBody.\n\n## Verify\n"
    out = okf._migrate_verify(empty_end, repo)
    assert out.startswith("\n# Title\n\nBody.\n\n## Verify\n\n- none:")
    assert out.count("## Verify") == 1

    empty_eof = "\n# Title\n\nBody.\n\n## Verify"
    out_eof = okf._migrate_verify(empty_eof, repo)
    assert out_eof.startswith("\n# Title\n\nBody.\n\n## Verify\n\n- none:")
    assert out_eof.count("## Verify") == 1

    with_next = "\n# Title\n\nBody.\n\n## Verify\n\n## Next\n\nKeep this.\n"
    out_next = okf._migrate_verify(with_next, repo)
    assert out_next.startswith("\n# Title\n\nBody.\n\n## Verify\n\n- none:")
    assert "\n\n## Next\n\nKeep this.\n" in out_next
    assert out_next.count("## Verify") == 1


# 2. parse_ts() / validate rejecting invalid calendar dates
@pytest.mark.parametrize("bad_ts", [
    "2026-02-31",
    "2026-02-31T00:00:00Z",
    "2026-13-01",
    "2026-04-31T12:00:00+00:00",
    "2026-01-01T25:00:00Z",
])
def test_parse_ts_rejects_invalid_calendar_dates(bad_ts):
    assert okf.parse_ts(bad_ts) is None


def test_validate_rejects_invalid_calendar_dates(repo):
    meta = (
        GOOD_META
        + "generated: {by: okf-wiki/haiku, at: 2026-02-31}\n"
        + "verified:\n  - {by: okf-wiki/haiku, at: 2026-02-31T00:00:00Z, commit: abcdef1}\n"
        + "stale_after: 2026-04-31\n"
    )
    concept(repo, "bad-dates", meta=meta)
    r = run(repo, "validate", "bad-dates")
    assert r.returncode == 1
    assert "ERROR bad-dates: generated.at '2026-02-31'" in r.stdout
    assert "ERROR bad-dates: verified.at '2026-02-31T00:00:00Z'" in r.stdout
    assert "ERROR bad-dates: stale_after '2026-04-31'" in r.stdout
    # current_verification must not crash on invalid dates either
    c = okf.load(repo / ".wiki")[0]
    assert okf.current_verification(c.meta) is None


# 3. validate / stamp accepting finished concepts mentioning <fill: in prose/code
def test_validate_and_stamp_accept_finished_concept_quoting_fill_slot(repo):
    body = (
        "\n# Template syntax\n\n"
        "The template uses `<fill: ...>` slots; replace every <fill: x> marker.\n\n"
        "```py\nplaceholder = '<fill: symptom>'\n```\n\n"
        "## Verify\n\n- `src/app.py` :: `resolve_peers`\n"
    )
    concept(repo, "template-docs", body=body)
    v = run(repo, "validate", "template-docs")
    assert v.returncode == 0, v.stdout
    s = run(repo, "stamp", "template-docs", "--by", "okf-wiki/haiku", "--generated", "--verified")
    assert s.returncode == 0, s.stdout
    d = run(repo, "digest")
    assert d.returncode == 0 and "template-docs" in d.stdout

    # Meanwhile an actual unfilled slot at line start still fails validate and stamp
    unfilled = "\n# Unfilled\n\n## Symptom\n\n<fill: symptom>\n\n## Verify\n\n- `src/app.py` :: `resolve_peers`\n"
    concept(repo, "unfilled", body=unfilled)
    assert run(repo, "validate", "unfilled").returncode == 1
    assert run(repo, "stamp", "unfilled", "--by", "okf-wiki/haiku", "--generated").returncode == 2


# 4. transcript_stats() ignoring injected GAP: messages
SCHEMA = """
CREATE TABLE sessions (id INTEGER PRIMARY KEY, harness TEXT, native_id TEXT, file_id INTEGER,
  cwd TEXT, project_key TEXT, kind TEXT, parent_native_id TEXT, started_at TEXT, ended_at TEXT,
  model TEXT, title TEXT);
CREATE TABLE messages (id INTEGER PRIMARY KEY, session_id INTEGER, ord INTEGER, native_id TEXT,
  parent_native_id TEXT, on_main_path INTEGER, role TEXT, ts TEXT, text TEXT, model TEXT,
  stop_reason TEXT, input_tokens INTEGER, output_tokens INTEGER, raw TEXT, injected INTEGER,
  norm_key TEXT, harness TEXT);
CREATE TABLE tool_calls (id INTEGER PRIMARY KEY, message_id INTEGER, call_id TEXT, name TEXT,
  arguments TEXT, result_message_id INTEGER, is_error INTEGER, harness TEXT);
CREATE VIRTUAL TABLE messages_fts USING fts5(text, content='messages', content_rowid='id');
CREATE TRIGGER messages_fts_ai AFTER INSERT ON messages BEGIN
  INSERT INTO messages_fts(rowid, text) VALUES (new.id, new.text); END;
"""


def test_transcript_stats_ignores_injected_and_user_gaps(repo, tmp_path):
    concept(repo, "a")
    d = tmp_path / "transcripts"
    d.mkdir()
    conn = sqlite3.connect(d / "transcripts.db")
    conn.executescript(SCHEMA)
    conn.execute(
        "INSERT INTO sessions (id, harness, native_id, file_id, cwd, kind, started_at) "
        "VALUES (1, 'claude', '1', 1, ?, 'main', '2999-01-01T00:00:00Z')",
        (str(repo),),
    )
    msgs = [
        (1, "user", 1, "Skill body: add a line GAP: <question> when nothing covers it"),
        (1, "assistant", 1, "Injected text quoting GAP: should not count"),
        (1, "user", 0, "User asking about GAP: behavior"),
        (1, "assistant", 0, "GAP: real missing concept"),
    ]
    for i, (sid, role, injected, text) in enumerate(msgs, 1):
        conn.execute(
            "INSERT INTO messages (id, session_id, ord, on_main_path, role, text, raw, injected) "
            "VALUES (?, ?, ?, 1, ?, ?, '{}', ?)",
            (i, sid, i, role, text, injected),
        )
    conn.commit()
    conn.close()

    r = run(repo, "stats")
    assert r.returncode == 0, r.stderr
    data = json.loads(r.stdout.rsplit("\n", 2)[0])
    assert data["transcripts"]["gaps"] == 1


# 5. mv removing the last concept from a subdirectory cleans up <subdir>/index.md
def test_mv_removes_orphaned_subdir_index_and_empty_dir(repo):
    concept(repo, "sub/nested/only-one")
    run(repo, "index")
    assert (repo / ".wiki/sub/index.md").exists()
    assert (repo / ".wiki/sub/nested/index.md").exists()

    r = run(repo, "mv", "sub/nested/only-one", "top-level")
    assert r.returncode == 0, r.stdout
    assert (repo / ".wiki/top-level.md").exists()
    assert not (repo / ".wiki/sub/nested/index.md").exists()
    assert not (repo / ".wiki/sub/index.md").exists()
    assert not (repo / ".wiki/sub").exists()
    assert (repo / ".wiki/index.md").exists()
    assert "Subdirectories" not in (repo / ".wiki/index.md").read_text()


# 6. _scalar() rejecting malformed double-quoted strings
@pytest.mark.parametrize("raw", [
    'title: "hello\\"\n',
    'title: "hello\\\\\\"\n',
    'title: "a" "b"\n',
    'title: "unterminated\n',
])
def test_scalar_rejects_malformed_double_quoted_strings(raw):
    with pytest.raises(okf.FrontmatterError):
        okf.parse_frontmatter(raw)


def test_scalar_accepts_valid_escaped_double_quoted_strings():
    fm = okf.parse_frontmatter('a: "hello\\\\"\nb: "say \\"hi\\""\nc: ""\n')
    assert fm == {"a": "hello\\", "b": 'say "hi"', "c": ""}


# 7. FOOTNOTE_RE and LINK_RE ignore code blocks / inline code spans
def test_footnote_and_link_checks_ignore_code_blocks_and_spans(repo):
    body = (
        "\n# Regex and markdown examples\n\n"
        "Use `[^a-z]` or `[^missing]` in a regex, and cite real[^s1].\n\n"
        "```markdown\n"
        "Example [^code-ref] and [broken link](./does-not-exist.md).\n"
        "```\n\n"
        "~~~python\n"
        "pat = r'[^0-9]+'  # [also-ignored](./nope.md)\n"
        "~~~\n\n"
        "## Verify\n\n- `src/app.py` :: `resolve_peers`\n"
    )
    concept(repo, "code-examples", body=body)
    r = run(repo, "validate", "code-examples")
    assert r.returncode == 0, r.stdout
    assert "WARN" not in r.stdout


def test_relink_skips_links_inside_fenced_code_blocks(repo):
    concept(repo, "target")
    body = (
        "\n# Referrer\n\n"
        "Real link: [target](./target.md).\n\n"
        "```markdown\n"
        "Example link: [target](./target.md)\n"
        "```\n\n"
        "## Verify\n\n- `src/app.py` :: `resolve_peers`\n"
    )
    concept(repo, "referrer", body=body)
    r = run(repo, "mv", "target", "moved-target")
    assert r.returncode == 0, r.stdout
    updated = (repo / ".wiki/referrer.md").read_text()
    assert "Real link: [target](./moved-target.md)." in updated
    assert "Example link: [target](./target.md)" in updated


# 8. migrate --dry-run detecting intra-batch slug collisions
def test_migrate_dry_run_detects_intra_batch_slug_collisions(repo, tmp_path):
    src = tmp_path / "legacy"
    src.mkdir()
    fm = "---\ntype: gotcha\ntitle: Collide\ndescription: Same normalized slug.\n---\n\nBody.\n"
    (src / "Foo_Bar.md").write_text(fm)
    (src / "foo-bar.md").write_text(fm)

    dry = run(repo, "migrate", str(src), "--dry-run")
    assert dry.returncode == 0, dry.stdout
    assert "1 migrated, 0 need review, 1 skipped" in dry.stdout.splitlines()[-1]
    assert not (repo / ".wiki/foo-bar.md").exists()

    real = run(repo, "migrate", str(src))
    assert real.returncode == 0, real.stdout
    assert "1 migrated, 0 need review, 1 skipped" in real.stdout.splitlines()[-1]
    assert (repo / ".wiki/foo-bar.md").exists()


# 9. git_stats() excludes log.md but keeps concepts ending with -index.md
def test_git_stats_excludes_log_md_and_keeps_concept_ending_in_index(repo):
    concept(repo, "my-index")
    (repo / ".wiki/log.md").write_text("# Log\n")
    run(repo, "index")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "add concepts and log")
    gs = okf.git_stats(repo, 60)
    assert gs["added"] == ["my-index"]


# 10. hook_stop skips index rebuild on clean turns
def test_hook_stop_skips_index_rebuild_on_clean_turn(repo):
    concept(repo, "a")
    run(repo, "index")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "wiki")
    idx = repo / ".wiki/index.md"
    before_mtime = idx.stat().st_mtime_ns
    r = hook(repo, "hook-stop", {"session_id": "s1", "cwd": str(repo)})
    assert r.returncode == 0 and r.stdout == ""
    assert idx.stat().st_mtime_ns == before_mtime


@pytest.mark.parametrize("body", [
    "\n# <fill: short title>\n\n## Symptom\n\nDone.\n\n## Verify\n\n- `src/app.py` :: `resolve_peers`\n",
    "\n# Title\n\n## Symptom\n\nDone.\n\n## Verify\n\n- `src/app.py` :: `<fill: symbol or literal text>`\n",
])
def test_validate_and_stamp_refuse_a_template_slot_in_a_heading_or_anchor(repo, body):
    concept(repo, "half-filled", body=body)
    r = run(repo, "validate", "half-filled")
    assert r.returncode == 1 and "unfilled" in r.stdout
    assert run(repo, "stamp", "half-filled", "--by", "okf-wiki/haiku", "--generated").returncode == 2


def test_mv_relinks_after_a_line_that_starts_with_a_triple_backtick_span(repo):
    concept(repo, "target")
    body = ("\n# Linker\n\n## Symptom\n\n```inline triple``` opens this line. "
            "Real link: [target](./target.md).\n\n## Verify\n\n- `src/app.py` :: `resolve_peers`\n")
    concept(repo, "linker", body=body)
    r = run(repo, "mv", "target", "moved-target")
    assert r.returncode == 0, r.stdout
    assert "[target](./moved-target.md)" in (repo / ".wiki/linker.md").read_text()


def test_index_keeps_a_subdir_index_while_its_only_concept_does_not_parse(repo):
    concept(repo, "sub/only")
    run(repo, "index")
    (repo / ".wiki/sub/only.md").write_text("---\ntype: [unclosed\n---\n\n# Half-edited\n")
    run(repo, "index")
    assert (repo / ".wiki/sub/index.md").exists()


def test_index_keeps_a_hand_written_index_in_a_dir_without_concepts(repo):
    concept(repo, "top")
    notes = repo / ".wiki/notes/index.md"
    notes.parent.mkdir()
    notes.write_text("# Notes\n\nFree-form notes kept beside the wiki.\n")
    run(repo, "index")
    assert notes.read_text() == "# Notes\n\nFree-form notes kept beside the wiki.\n"
