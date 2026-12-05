from okf_testlib import run


def test_dupcheck_shows_the_comment_above_a_hit_in_the_anchor_file(repo):
    (repo / "ci.yml").write_text("steps:\n  # GitHub's own cache service is not used here.\n  # Keyed per repo.\n"
                                 "  - uses: tespkg/actions-cache@v1\n")
    r = run(repo, "dupcheck", "--anchor", "ci.yml", "actions-cache")
    assert r.returncode == 0, r.stderr
    assert "ci.yml-2-  # GitHub's own cache service is not used here." in r.stdout
    assert r.stdout.rstrip().endswith("okf: dupcheck hits 4 lines")


def test_dupcheck_searches_docs_tests_and_ci_but_not_the_index(repo):
    (repo / "docs").mkdir()
    (repo / "docs/ops.md").write_text("Never edit the answers file manually.\n")
    (repo / "tests").mkdir()
    (repo / "tests/test_x.py").write_text("# answers file manually checked\n")
    (repo / "src.py").write_text("answers file manually\n")  # not a place dupcheck reads
    (repo / ".wiki/index.md").write_text("answers file manually\n")
    r = run(repo, "dupcheck", "answers file manually")
    assert r.returncode == 0, r.stderr
    assert "docs/ops.md:1:" in r.stdout and "tests/test_x.py:1:" in r.stdout
    assert "src.py" not in r.stdout and "index.md" not in r.stdout


def test_dupcheck_reports_clean_and_refuses_a_missing_anchor_file(repo):
    r = run(repo, "dupcheck", "no-such-phrase-anywhere")
    assert (r.returncode, r.stdout.strip().splitlines()) == (
        0, ["term 'no-such-phrase-anywhere': 0 lines", "okf: dupcheck clean"])
    r = run(repo, "dupcheck", "--anchor", "missing.yml", "x")
    assert r.returncode == 2 and "anchor file missing.yml does not exist" in r.stdout


def test_dupcheck_refuses_a_sentence_and_counts_hits_per_term(repo):
    (repo / "pyproject.toml").write_text('# warnings fail the run\nfilterwarnings = ["error"]\n')
    r = run(repo, "dupcheck", "wait_for_logs is deprecated upstream")
    assert r.returncode == 2 and "has 4 words; pass terms of 1-3 words" in r.stdout
    r = run(repo, "dupcheck", "filterwarnings", "wait_for_logs")
    assert "pyproject.toml:2:" in r.stdout
    assert "term 'filterwarnings': 1 lines" in r.stdout and "term 'wait_for_logs': 0 lines" in r.stdout
