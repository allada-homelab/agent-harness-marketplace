"""What a user can change in settings.json, and what a user without the file and without Codex gets."""

import json

import pytest
from test_dual_review_command import URL, blocking, finding, saved, verdict, world  # noqa: F401


def write(world, text):
    folder = world.root / "home/.claude/dual-review"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "settings.json").write_text(text if isinstance(text, str) else json.dumps(text))


def review(world):
    """One blocker of Claude's that the peer confirmed, up to the draft."""
    world.found([finding("CC-1")])
    world.argue(2, "peer", verdict("CC-1", "CONFIRM", "blocking"))
    out = world.call("start", URL)
    world.decide(**{"CC-1": blocking()})
    return out + world.call("finish", world.run)


def test_the_file_sets_the_models_the_texts_and_the_folders(world):
    # The reviewer stub tells the two sides apart by the word "sonnet".
    write(world, {"peer": "sonnet", "claude_model": "big-1", "claude_effort": "low", "sonnet_model": "sonnet-1", "sonnet_effort": "max",
                  "label": "[Robot]", "closing": "I read it again myself.", "worktrees": "~/checkouts"})
    for name in ("DUAL_REVIEW_PEER", "DUAL_REVIEW_WORKTREES"):
        del world.env[name]
    out = review(world)
    config = (world.run / "config.env").read_text()
    assert "CLAUDE_MODEL=big-1\nCLAUDE_EFFORT=low\nPEER=sonnet\nPEER_MODEL=sonnet-1\nPEER_EFFORT=max\n" in config
    assert f"WORKTREE={world.env['HOME']}/checkouts/shop/pr-7-{world.run.name[-15:]}-review\n" in config
    assert "first reviewer: big-1/low" in out and "second reviewer: sonnet-1/max" in out
    assert world.posted["comments"][0]["body"] == "[Robot] **[Blocking · correctness]** This breaks."
    assert world.posted["body"].endswith("checked against the code.\n> I read it again myself.")


def test_the_environment_wins_over_the_file_and_a_flag_over_both(world):
    write(world, {"peer": "agy", "claude_model": "big-1", "runs": "~/elsewhere"})  # there is no agy here
    world.found()
    world.call("start", URL, "--claude-model", "big-2")
    assert "CLAUDE_MODEL=big-2\nCLAUDE_EFFORT=medium\nPEER=sonnet\n" in (world.run / "config.env").read_text()


def test_an_empty_label_leaves_no_gap(world):
    write(world, {"label": ""})
    review(world)
    assert world.posted["comments"][0]["body"].startswith("**[Blocking")


@pytest.mark.parametrize("text, complaint", [('{"label": ', "is not JSON"), ('{"lable": "x"}', "The names are: peer, claude_model"),
                                             ('{"label": null}', "one JSON object of texts"), ('{"runs": ""}', "Only peer, label, closing may be empty"), ('["label"]', "one JSON object of texts")])
def test_a_file_that_would_be_misread_is_refused(world, text, complaint):
    write(world, text)
    assert complaint in world.call("start", URL, rc=1)
    assert not list((world.root / "runs").iterdir())


def test_every_command_finds_the_runs_where_the_file_says(world):
    review(world)
    write(world, {"runs": world.env.pop("DUAL_REVIEW_RUNS")})
    assert URL in world.call("runs") and world.drafts["7"]["url"] in world.call("drafts")


def test_settings_prints_what_is_in_force(world):
    out = world.call("settings")
    assert "settings.json (there is none)" in out and '"claude_model": "opus"' in out
    write(world, {"claude_model": "big-1"})
    out = world.call("settings")
    assert "there is none" not in out and '"claude_model": "big-1"' in out and '"peer": "sonnet"' in out


def test_without_codex_two_claude_models_review_and_both_reports_say_what_that_is_worth(world):
    del world.env["DUAL_REVIEW_PEER"]
    world.env["CODEX_BIN"] = str(world.root / "bin/codex")
    (world.root / "bin/codex").write_text("#!/bin/sh\nexit 1\n")  # it is not signed in
    (world.root / "bin/codex").chmod(0o755)
    out = review(world)
    assert "first reviewer: opus/medium" in out and "second reviewer: sonnet/high — Codex cannot run here: codex (" in out
    assert "is not logged in. Run: " in out and "--peer sonnet" not in out
    assert "weaker evidence than two model families" in world.ledger.splitlines()[0]
    assert "— two Claude models, which is weaker evidence than two model families; what should be fixed" in world.posted["body"]


@pytest.mark.parametrize("model, peer", [("sonnet", "sonnet"), ("claude-sonnet-9", "sonnet"), ("claude-sonnet-9", "agy")])
def test_one_model_does_not_review_twice(world, model, peer):
    write(world, {"claude_model": model})
    world.env.update(DUAL_REVIEW_PEER=peer, AGY_BIN="/bin/echo")
    assert f"the two Claude reviewers are the same model ({model}, sonnet)" in world.call("start", URL, rc=1)
    assert not list((world.root / "runs").iterdir())
