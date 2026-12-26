"""Who reviews a PR: the first two on the user's list that can work, and what happens when one of them cannot go on."""

import json

import pytest
from test_dual_review_command import URL, blocking, finding, saved, verdict, world  # noqa: F401

# Codex that is signed in, with the 5-hour window filled to $CODEX_USED percent, and that finds nothing in round 1, or answers as a test says.
CODEX = r'''#!/usr/bin/env bash
case "$1" in
  login) exit "${CODEX_LOGIN:-0}" ;;
  app-server) read -r _; echo "{\"id\":2,\"result\":{\"rateLimits\":{\"primary\":{\"usedPercent\":${CODEX_USED:-0},\"windowDurationMins\":300}}}}"; exit ;;
  exec) ;;
  *) exit 0 ;;
esac
[[ -z "${CODEX_EMPTY:-}" ]] || { echo "ERROR: Your workspace is out of credits." >&2; exit 1; }
while [[ $# -gt 0 ]]; do [[ "$1" == --output-last-message ]] && out="$2"; shift; done
printf 'exec\n/bin/bash -lc "sed -n 1,9p app.txt" in /wt\n succeeded in 3ms:\n' >&2
answer="$ANSWERS/codex-$(basename "$(dirname "$out")").json"
if [[ -f "$answer" ]]; then cp "$answer" "$out"; else echo '{"summary": "s", "findings": []}' > "$out"; fi
'''
ALL = 'order = ["opus", "codex", "sonnet"]'


@pytest.fixture
def three(world):
    """A user with the built-in list, and a PR of 300 changed lines, which Codex reads."""
    (world.root / "bin/codex").write_text(CODEX)
    (world.root / "bin/codex").chmod(0o755)
    world.env["CODEX_BIN"] = str(world.root / "bin/codex")
    world.settings(ALL)
    world.pull(additions=299)
    world.found()
    return world


def limit(world, model, said="You've hit your weekly limit · resets Dec 29, 4am"):
    """Claude Code refuses this model from now on."""
    claude = world.root / "bin/claude"
    refusal = json.dumps({"is_error": True, "num_turns": 1, "result": said})
    claude.write_text(claude.read_text().replace("path = Path(", f"if model == {model!r}: sys.exit(print({refusal!r}) or 1)\npath = Path(", 1))


def chosen(world):
    picked = json.loads((world.run / "reviewers.json").read_text())
    return [one["name"] for one in picked["sides"]], (picked["reserve"] or {}).get("name"), picked["skipped"]


# ── the first two that can work ──
def test_the_first_two_of_the_list_review_and_the_third_is_the_reserve(three):
    out = three.call("start", URL)
    assert chosen(three) == (["opus", "codex"], "sonnet", [])
    assert "reviewers: opus (opus/medium) and codex (gpt-6.2-sol/medium); sonnet (sonnet/high) takes over from one that runs out of quota" in out


@pytest.mark.parametrize("env, why", [
    ({"CODEX_LOGIN": "1"}, "is not logged in. Run: "),
    ({"CODEX_USED": "95"}, "the Codex limit has no room: 5 hours 95% used"),
])
def test_one_that_cannot_work_is_left_out_with_the_reason(three, env, why):
    out = three.call("start", URL, **env)
    sides, reserve, [skipped] = chosen(three)
    assert (sides, reserve) == (["opus", "sonnet"], None)
    assert skipped.startswith("codex: ") and why in skipped and f"not used: {skipped}" in out


def test_a_small_pr_spares_the_codex_limit(three):
    three.pull(additions=298)
    three.call("start", URL)
    assert chosen(three) == (["opus", "sonnet"], None, ["codex: 299 changed lines, and it reads PRs from 300"])


def test_a_re_review_spares_it_too(three):
    three.call("start", URL)
    three.decide(body=["Fine."])
    three.call("finish", three.run)
    three.run.rename(three.run.with_name("shop-pr7-20260101-000000"))
    three.call("start", URL, "--force")
    assert chosen(three) == (["opus", "sonnet"], None, ["codex: this PR was reviewed before, and it reads only first reviews"])


def test_the_rule_that_spares_a_limit_is_a_setting(three):
    three.settings(ALL + "\n[reviewer.codex]\nmin_lines = 10")
    three.pull(additions=9)
    three.call("start", URL)
    assert chosen(three)[0] == ["opus", "codex"]


def test_claude_need_not_be_one_of_the_two(three):
    three.settings('order = ["codex", "deep", "opus"]\n[reviewer.deep]\ntool = "codex"\nmodel = "gpt-deep"')
    out = three.call("start", URL)
    assert chosen(three)[0] == ["codex", "deep"] and "round1 deep: ok" in out


def test_two_models_of_one_tool_whose_names_begin_alike_are_two(three):
    three.settings('order = ["codex", "mini"]\n[reviewer.mini]\ntool = "codex"\nmodel = "gpt-6.2-sol-mini"')
    three.call("start", URL)
    assert chosen(three)[0] == ["codex", "mini"]


@pytest.mark.parametrize("model", ["opus", "claude-opus-5-6", "opus[1m]", "claude-opus-5-6-20261001[1m]"])
def test_one_model_does_not_review_twice(three, model):
    """An alias, the full name, one with a date and one with a longer context can be the same model."""
    three.settings(f'order = ["opus", "again", "sonnet"]\n[reviewer.again]\ntool = "claude"\nmodel = "{model}"\neffort = "max"')
    three.call("start", URL)
    assert chosen(three) == (["opus", "sonnet"], None, ["again: the same model as opus, and one model twice agrees with itself"])


def test_the_reserve_is_neither_of_the_two_once_more(three):
    three.settings('order = ["opus", "sonnet", "again"]\n[reviewer.again]\ntool = "claude"\nmodel = "sonnet"\neffort = "low"')
    three.call("start", URL)
    assert chosen(three)[:2] == (["opus", "sonnet"], None)


def test_nobody_on_the_list_can_work(three):
    three.settings('order = ["codex"]')
    out = three.call("start", URL, rc=1, CODEX_LOGIN="1")
    assert "nobody on the list can review" in out and "- codex: " in out and "Run: " in out
    assert not list((three.root / "runs").iterdir()), "sonnet could, but the user did not put it on the list"


# ── whom the user names ──
def test_whom_the_user_names_comes_first_whatever_it_costs(three):
    three.pull(additions=1)
    three.call("start", URL, "--reviewers", "codex:gpt-9/max", CODEX_USED="99")
    picked = json.loads((three.run / "reviewers.json").read_text())
    assert [one["name"] for one in picked["sides"]] == ["codex", "opus"]
    assert (picked["sides"][0]["model"], picked["sides"][0]["effort"]) == ("gpt-9", "max")


@pytest.mark.parametrize("named, sides", [
    ("sonnet,opus", ["sonnet", "opus"]), ("claude", ["opus", "sonnet"]), ("claude,claude", ["opus", "sonnet"]), ("sonnet", ["sonnet", "opus"]),
])
def test_a_name_or_a_tool_stands_for_a_reviewer(three, named, sides):
    three.pull(additions=1)
    three.call("start", URL, "--reviewers", named)
    assert chosen(three)[0] == sides


def test_a_tool_stands_for_the_entry_on_the_list_before_the_built_in_one(three):
    three.settings('order = ["opus", "gpt"]\n[reviewer.gpt]\ntool = "codex"\nmodel = "gpt-mine"')
    three.call("start", URL, "--reviewers", "codex")
    assert chosen(three)[0] == ["gpt", "opus"]


@pytest.mark.parametrize("named, complaint", [
    ("codex", "the user named codex, which cannot review: codex ("), ("gemini", "'gemini' is no reviewer. There are opus, sonnet, codex, agy, and the tools claude, codex, agy"),
    ("opus,sonnet:opus", "the user named sonnet, which cannot review: the same model as opus"),
])
def test_one_that_the_user_names_and_that_cannot_review_stops_it(three, named, complaint):
    assert complaint in three.call("start", URL, "--reviewers", named, rc=1, CODEX_LOGIN="1")
    assert not list((three.root / "runs").iterdir())


# ── one runs out of quota ──
def test_the_reserve_takes_over_and_the_review_says_so(three):
    three.found([finding("A-1", "non-blocking")])
    out = three.call("start", URL, CODEX_EMPTY="1")
    three.decide(**{"A-1": blocking("non-blocking")})
    three.call("finish", three.run)
    assert "round1 codex: ok — by sonnet, sonnet/high: codex is out of quota" in out
    assert "— two AI reviewers of one model family, which is weaker evidence than two" in three.posted["body"]


@pytest.mark.parametrize("order, kin", [
    ('"opus", "codex"', "of different model families"),
    ('"codex", "o"', "of one model family, which is weaker evidence than two"),
    ('"opus", "bedrock"', "of one model family, which is weaker evidence than two"),
])
def test_two_reviewers_of_one_maker_count_as_weaker_evidence(three, order, kin):
    three.settings(f'order = [{order}]\n[reviewer.o]\ntool = "codex"\nmodel = "o5"\n'
                   '[reviewer.bedrock]\ntool = "claude"\nmodel = "us.anthropic.claude-sonnet-5-v1:0"')
    three.call("start", URL)
    three.decide(body=["Fine."])
    three.call("finish", three.run)
    assert f"— two AI reviewers {kin}" in three.posted["body"]


def test_when_the_reserve_is_empty_the_one_that_was_spared_answers_after_all(three):
    """Codex reads only first reviews, so Sonnet takes its second round, and the Claude account runs out between the two."""
    three.found([finding("A-1")])
    three.write("answers/codex-round2.json", {"verdicts": [verdict("A-1", "CONFIRM", "blocking")], "withdrawn": [], "notes": ""})
    limit(three, "sonnet")
    out = three.call("start", URL)
    assert "### A-1 · blocking, confirmed" in out and "WITHOUT" not in out
    assert "sonnet, because codex runs only round1 and round3: out of quota" in (three.run / "round2/attempt-1/codex.status").read_text()


def test_without_a_reserve_the_other_one_finishes_alone(three):
    three.settings('order = ["opus", "codex"]')
    three.found([finding("A-1")])
    out = three.call("start", URL, CODEX_EMPTY="1")
    assert "going on without codex: its account ran out of quota, and nobody else on the list could take over" in out
    assert "### A-1 · blocking, not cross-checked" in out
    three.decide(**{"A-1": blocking()})
    three.call("finish", three.run)
    assert "WITHOUT codex: its account ran out of quota" in three.ledger and "— one AI reviewer, and every finding" in three.posted["body"]


def test_a_clean_review_that_one_finished_alone_does_not_call_itself_dual(three):
    three.settings('order = ["opus", "codex"]')
    three.call("start", URL, CODEX_EMPTY="1")
    three.decide(body=["Read app.txt."])
    three.call("finish", three.run)
    assert three.posted["body"].startswith("LGTM. The review found no issues.")


def test_an_empty_claude_account_leaves_the_review_to_codex(three):
    """The limit holds for every Claude model, so the reserve cannot help either."""
    limit(three, "opus")
    limit(three, "sonnet")
    out = three.call("start", URL)
    assert "going on without opus" in out and "round1 codex: ok" in out and "No reviewer found anything" in out


def test_when_both_are_empty_nothing_is_dropped(three):
    three.settings('order = ["opus", "sonnet"]')
    limit(three, "opus")
    limit(three, "sonnet")
    assert "A reviewer has no result" in three.call("start", URL, rc=1)
    assert not (three.run / "dropped.json").exists()


def test_one_that_runs_out_in_the_argument_leaves_what_it_said(world):
    world.found([finding("A-1")], [finding("B-1", line=2)])
    world.argue(2, "opus", verdict("B-1", "CONFIRM", "blocking"))
    world.call("start", URL)
    world.pairs()
    limit(world, "sonnet")
    out = world.call("next", world.run)
    assert "going on without sonnet" in out and "### B-1 · blocking, confirmed" in out and "### A-1 · blocking, not cross-checked" in out


# ── one reviewer from the start ──
@pytest.fixture
def alone(world):
    world.settings('order = ["opus"]')
    world.answer("round1", ["opus"], summary="s", findings=[finding("A-1"), finding("A-2", "non-blocking", line=2)])
    return world


def test_a_lone_reviewer_is_asked_once_and_the_judge_settles_the_rest(alone):
    out = alone.call("start", URL)
    assert "ONE REVIEWER: opus (opus/medium), because nobody else on the list can take part" in out
    assert "### A-1 · blocking, not cross-checked" in out and "You may write: blocking, unresolved" in out
    assert not (alone.run / "round2").exists() and not (alone.run / "pairs.json").exists()


def test_the_review_says_that_one_reviewer_read_the_pr(alone):
    alone.call("start", URL)
    alone.decide(**{"A-1": blocking(), "A-2": {"as": "nit", "why": "taste"}})
    alone.call("finish", alone.run)
    assert alone.ledger.startswith("ONE REVIEWER: opus")
    assert "— one AI reviewer, and every finding was checked against the code." in alone.posted["body"]


def test_a_clean_review_by_one_does_not_call_itself_dual(alone):
    alone.answer("round1", ["opus"], summary="s", findings=[])
    alone.call("start", URL)
    alone.decide(body=["Read app.txt."])
    alone.call("finish", alone.run)
    assert alone.posted["body"].startswith("LGTM. The review found no issues.")


# ── who can work here ──
def test_check_asks_everyone_in_the_order_of_the_list(three):
    lines = three.call("check", CODEX_USED="95", AGY_BIN="/nowhere/agy").splitlines()
    assert lines[1:3] == ["1. opus (opus/medium) · ready: it can only read (an allow-list)",
                          "2. codex (gpt-6.2-sol/medium) · NO ROOM: the Codex limit has no room: 5 hours 95% used; "
                          "only PRs from 300 changed lines; only the first review of a PR, whose later rounds go to the reserve"]
    assert lines[3].startswith("3. sonnet (sonnet/high) · ready") and lines[4].startswith("not on the list: agy (gemini-4-neon-medium) · CANNOT WORK")


def test_check_says_which_entry_a_review_would_skip_as_the_same_model(three):
    three.settings('order = ["opus", "again"]\n[reviewer.again]\ntool = "claude"\nmodel = "claude-opus-5-6"')
    assert three.call("check").splitlines()[2].endswith("; the same model as opus, and one model twice agrees with itself")


# ── a run from before the list ──
def before_the_list(world, peer):
    """Makes the run one of the version before: claude and its peer are in config.env, and there is no reviewers.json."""
    run = world.run
    (run / "reviewers.json").unlink()
    with (run / "config.env").open("a") as config:
        config.write(f"CLAUDE_MODEL=opus\nCLAUDE_EFFORT=medium\nPEER={peer}\nPEER_MODEL={peer}\nPEER_EFFORT=high\n")
    for was, now in ("opus", "claude"), ("sonnet", peer):
        for path in list(run.glob(f"*/{was}.*")):
            path.rename(path.with_name(path.name.replace(was, now, 1)))
    return run


def test_a_run_of_the_version_before_goes_on(world):
    world.found([finding("CC-1")], [finding("SN-1", line=2)])
    world.call("start", URL)
    run = before_the_list(world, "sonnet")
    world.pairs()
    world.argue(2, "opus", verdict("SN-1", "CONFIRM", "blocking"))
    world.argue(2, "sonnet", verdict("CC-1", "CONFIRM", "blocking"))
    out = world.call("next", run)
    assert "### CC-1 · blocking, confirmed" in out and "### SN-1 · blocking, confirmed" in out and "Your step: decide" in out


def test_an_old_run_in_which_sonnet_stood_in_is_finished(world):
    world.found([finding("CC-1", "non-blocking")])
    world.call("start", URL)
    run = before_the_list(world, "codex")
    (run / "round1/codex.status").write_text("ok — peer: sonnet/high (fallback: codex out of credits)\n")
    world.call("next", run)
    world.decide(**{"CC-1": blocking("non-blocking")})
    world.call("finish", run)
    assert "— two AI reviewers of one model family" in world.posted["body"]


def test_an_old_run_keeps_the_choice_to_go_on_without_the_peer(world):
    world.found([finding("CC-1", "non-blocking")])
    world.call("start", URL)
    run = before_the_list(world, "codex")
    (run / "single-reviewer").touch()
    (run / "round1/codex.status").write_text("failed (exit 1): codex is not logged in\n")
    out = world.call("next", run)
    assert "WITHOUT codex: the user chose so" in out and "### CC-1 · non-blocking, not cross-checked" in out
