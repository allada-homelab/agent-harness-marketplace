from okf_testlib import GOOD_BODY, GOOD_META, concept, okf, run


def findings(repo):
    return okf.check_bundle(repo / ".wiki", okf.load(repo / ".wiki"))


def msgs(repo, level):
    return [f"{f.id}: {f.msg}" for f in findings(repo) if f.level == level]


def test_good_concept_is_clean(repo):
    concept(repo, "pnpm-peer-trap")
    assert findings(repo) == []
    r = run(repo, "validate")
    assert r.returncode == 0
    assert r.stdout.splitlines()[-1] == "okf: validate ok 1 concepts, 0 warnings"


def test_unknown_type_is_an_error(repo):
    concept(repo, "b", meta="type: Gotcha\ntitle: B\n")
    assert any(e.startswith("b: type 'Gotcha' is not one of") for e in msgs(repo, "error"))
    assert run(repo, "validate").returncode == 1


def test_md_without_type_is_not_a_concept_and_only_warns(repo):
    concept(repo, "a", meta="title: A\n")
    (repo / ".wiki" / "README.md").write_text("# About this wiki\n")
    assert okf.load(repo / ".wiki") == []
    assert msgs(repo, "warn") == ["README: not a concept (no frontmatter `type`); consumers skip it",
                                  "a: not a concept (no frontmatter `type`); consumers skip it"]
    assert run(repo, "validate").returncode == 0


def test_bad_frontmatter_is_an_error(repo):
    (repo / ".wiki" / "broken.md").write_text("---\ntype: [x\n---\nbody\n")
    assert any("frontmatter:" in e for e in msgs(repo, "error"))


def test_bad_id_is_an_error(repo):
    concept(repo, "Bad_Name")
    assert any("id segment 'Bad_Name'" in e for e in msgs(repo, "error"))


def test_unfilled_template_is_an_error(repo):
    concept(repo, "t", body=GOOD_BODY + "\n<fill: symptom>\n")
    assert any("unfilled" in e for e in msgs(repo, "error"))


def test_secrets_are_errors_but_placeholders_are_not(repo):
    concept(repo, "leak", body=GOOD_BODY + "\nexport AWS_KEY=AKIAABCDEFGHIJKLMNOP\n")
    concept(repo, "cred", body=GOOD_BODY + "\npassword: hunter22hunter\n")
    concept(repo, "fine", body=GOOD_BODY + "\nset token: <your-token> or $TOKEN\n")
    errs = msgs(repo, "error")
    assert any(e.startswith("leak: looks like a secret (aws-access-key)") for e in errs)
    assert any(e.startswith("cred: looks like a secret (credential-assignment)") for e in errs)
    assert not any(e.startswith("fine:") for e in errs)


def test_date_only_timestamps_are_valid(repo):
    concept(repo, "ts", meta=GOOD_META + "generated: {by: okf-wiki/haiku, at: 2026-06-30}\n"
            "stale_after: \"2026-12-31\"\n")
    assert msgs(repo, "error") == []


def test_date_time_without_offset_is_an_error(repo):
    concept(repo, "ts", meta=GOOD_META + "stale_after: 2026-12-31T10:00:00\n")
    assert msgs(repo, "error") == ["ts: stale_after '2026-12-31T10:00:00' is not an RFC 3339 "
                                   "date-time with an offset or a date"]


def test_date_only_means_start_of_day_utc():
    assert okf.parse_ts("2026-06-30") == okf.parse_ts("2026-06-30T00:00:00Z")


def test_empty_values_count_as_absent(repo):
    concept(repo, "e", meta=GOOD_META + "stale_after:\nverified: []\nstatus: null\n")
    assert msgs(repo, "error") == []


def test_verified_event_needs_at(repo):
    concept(repo, "v", meta=GOOD_META + "verified: {by: okf-wiki/haiku}\n")
    assert msgs(repo, "error") == ["v: `verified` must be a mapping or a list of mappings, each with `by` and `at`"]


def test_bare_verified_mapping_is_accepted(repo):
    concept(repo, "v", meta=GOOD_META + "verified: {by: human:dave, at: 2026-07-01T09:00:00+02:00}\n")
    assert msgs(repo, "error") == []


def test_warnings(repo):
    concept(repo, "good")
    long_desc = "x" * 201
    concept(repo, "w", meta=f"type: gotcha\ntitle: W\ndescription: {long_desc}\n",
            body="\nSee [missing](./nope.md) and [abs](/x.md) and [root](/good.md) and [^s9].\n")
    warns = msgs(repo, "warn")
    assert "w: description is 201 chars, 1 over 200 — advisory: keep one claim" in warns
    assert "w: no `## Verify` section" in warns
    assert "w: broken link ./nope.md" in warns
    assert "w: broken link /x.md" in warns
    assert "w: footnote [^s9] has no matching sources[].id" in warns


def test_verify_needs_an_anchor_or_none(repo):
    concept(repo, "n", body="\n## Verify\n\n- none: vendor behaviour, not in this repo\n")
    concept(repo, "e", body="\n## Verify\n\nrun the thing\n")
    warns = msgs(repo, "warn")
    assert not any(w.startswith("n: ") and "Verify" in w for w in warns)
    assert "e: unparsed Verify line: run the thing" in warns
    assert "e: `## Verify` has no anchor and no `- none: <reason>` line" in warns


def test_hidden_dirs_and_reserved_files_are_not_concepts(repo):
    concept(repo, "a")
    (repo / ".wiki" / ".cache").mkdir()
    (repo / ".wiki" / ".cache" / "x.md").write_text("junk")
    (repo / ".wiki" / "log.md").write_text("# Log\n")
    assert [c.id for c in okf.load(repo / ".wiki")] == ["a"]


def test_index_keeps_bundle_metadata_and_bumps_okf_version(repo):
    concept(repo, "a")
    (repo / ".wiki" / "index.md").write_text('---\nokf_version: "0.2"\ntitle: Acme  # hand-set\nlicense: MIT\n---\n')
    run(repo, "index")
    head = (repo / ".wiki" / "index.md").read_text().split("---\n")[1]
    assert head == 'okf_version: "0.3"\ntitle: Acme  # hand-set\nlicense: MIT\n'
    assert findings(repo) == []


def test_index_key_outside_bundle_metadata_warns_unless_extension(repo):
    concept(repo, "a")
    (repo / ".wiki" / "index.md").write_text('---\nowner: me\nx-acme-team: b\n---\n')
    run(repo, "index")
    assert msgs(repo, "warn") == ["index: root index.md key 'owner' is not OKF bundle metadata; "
                                  "name your own keys x-<producer>-<name>"]


def test_superseded_by_needs_deprecated_and_a_target(repo):
    concept(repo, "new")
    concept(repo, "old", meta=GOOD_META + "superseded_by: ./gone.md\n")
    assert msgs(repo, "warn") == ["old: superseded_by means nothing without status: deprecated",
                                  "old: superseded_by ./gone.md does not resolve to a file"]


def test_unknown_status_is_not_current(repo):
    concept(repo, "a", meta=GOOD_META + "status: archived\n")
    assert not okf._current(okf.load(repo / ".wiki")[0])


def test_validate_refuses_without_a_bundle(tmp_path):
    r = run(tmp_path, "validate")
    assert r.returncode == 2
    assert r.stdout.splitlines()[-1].startswith("okf: validate refused no .wiki/")


def test_regex_classes_in_code_are_not_footnotes(repo):
    concept(repo, "rx", body=GOOD_BODY + "\nMatch `[^\\s]` and `[^:@\\s/]` and `[^/]`.\n")
    assert not any("footnote" in w for w in msgs(repo, "warn"))


def test_bom_and_crlf_files_load_cleanly(repo):
    raw = ("﻿---\r\n" + GOOD_META.replace("\n", "\r\n") + "---\r\n" + GOOD_BODY.replace("\n", "\r\n"))
    (repo / ".wiki" / "win.md").write_bytes(raw.encode("utf-8"))
    assert msgs(repo, "error") == []


def test_non_utf8_file_is_an_error_not_a_crash(repo):
    (repo / ".wiki" / "latin.md").write_bytes(b"---\ntype: gotcha\ntitle: caf\xe9\n---\n")
    assert any(e.startswith("latin: frontmatter:") for e in msgs(repo, "error"))


def test_identifiers_and_env_lookups_are_not_secrets(repo):
    body = GOOD_BODY + ('\n`token = os.getenv("GH_TOKEN")` and `secret: app-db-credentials` and '
                        '`api_key=settings.OPENAI_KEY` and `password: ${DB_PASSWORD}`\n')
    concept(repo, "code", body=body)
    assert not any("secret" in e for e in msgs(repo, "error"))


def test_stale_index_is_an_error(repo):
    concept(repo, "a")
    assert run(repo, "index").returncode == 0
    assert msgs(repo, "error") == []
    idx = repo / ".wiki" / "index.md"
    idx.write_text(idx.read_text().replace("add them to", "<fill: one-sentence claim>"))
    assert "index: index.md is out of date; run `okf.py index`" in msgs(repo, "error")


def test_validate_rejects_a_cited_commit_that_does_not_exist(repo):
    real = okf.head_commit(repo)[:12]
    concept(repo, "real", meta=GOOD_META.replace('"package.json"', f'"commit:{real}"'))
    concept(repo, "invented", meta=GOOD_META.replace('"package.json"', '"commit:0123456789ab"'))
    concept(repo, "loose", meta=GOOD_META.replace('"package.json"', f'"commit {real} (repo)"'))
    r = run(repo, "validate")
    assert r.returncode == 1
    assert "ERROR invented: source commit:0123456789ab does not exist in this repository" in r.stdout
    assert "real:" not in r.stdout
    assert "WARN loose: source" in r.stdout and "write one in this repo as `commit:<sha>`" in r.stdout
    one = run(repo, "validate", "invented")  # the scribe's per-concept call
    assert one.returncode == 1 and "commit:0123456789ab does not exist" in one.stdout
