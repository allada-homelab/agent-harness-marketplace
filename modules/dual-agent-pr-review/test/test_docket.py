"""docket.py decides who argues what and what the judge may make of a finding. A rule lost here either
brings back rounds nobody needs, or quietly lowers a blocker: every real blocker the workflow lost, it lost that way."""

import json
import sys
from pathlib import Path

import pytest

sys.dont_write_bytecode = True  # another test reads every file of the skill as text
SKILL = Path(__file__).resolve().parents[1] / "skills" / "dual-agent-pr-review"
sys.path.insert(0, str(SKILL / "scripts"))
import docket

MINOR, BLOCKER = "non-blocking", "blocking"


def finding(i, severity=BLOCKER, action=None):
    return {"id": i, "severity": severity, "action": action or ("fix-before-merge" if severity == BLOCKER else "fix-later")}


def verdict(i, word, severity, evidence="CONFIRMED (app.py:3): x"):
    return {"finding_id": i, "verdict": word, "severity": severity, "reasoning": "r", "evidence": evidence}


class Review:
    def __init__(self, claude=(), peer=(), same=(), carried=(), alone=False):
        self.sides = ["claude", "codex"]
        self.rows = docket.make_rows({"claude": list(claude), "codex": list(peer)}, list(same), list(carried), alone)

    def asked(self, number):
        """{side: [ids it is asked about]}, without the sides that are asked nothing."""
        dockets = docket.docket(self.rows, number, self.sides)
        return {side: [f["id"] for _, f in asked] for side, asked in dockets.items() if asked}

    def hear(self, number, side, *verdicts, withdrawn=(), stand_in=False):
        docket.hear(self.rows, number, side, {"verdicts": verdicts, "withdrawn": list(withdrawn)}, stand_in)
        return self

    @property
    def ending(self):
        return docket.ending(self.rows[0])

    @property
    def allowed(self):
        return docket.allowed(self.rows[0])


def test_a_minor_finding_is_not_argued():
    review = Review(claude=[finding("CC-1", MINOR)])
    assert review.asked(2) == {}
    assert review.ending == ("not cross-checked", MINOR)


@pytest.mark.parametrize("raised", [finding("CC-1"), finding("CC-1", MINOR, "fix-before-merge")])
def test_what_someone_would_fix_before_the_merge_goes_to_the_side_that_missed_it(raised):
    assert Review(claude=[raised]).asked(2) == {"codex": ["CC-1"]}
    assert Review(peer=[{**raised, "id": "CX-1"}]).asked(2) == {"claude": ["CX-1"]}


def test_a_pair_rated_alike_is_settled():
    review = Review([finding("CC-1")], [finding("CX-1")], same=[["CC-1", "CX-1"]])
    assert review.asked(2) == {}
    assert review.ending == ("both", BLOCKER)


def test_a_split_pair_goes_to_the_lower_rating_first_and_then_to_the_higher():
    review = Review([finding("CC-1", MINOR)], [finding("CX-1")], same=[["CC-1", "CX-1"]])
    assert review.asked(2) == {"claude": ["CX-1"]}
    review.hear(2, "claude", verdict("CX-1", "REVISE", MINOR))
    assert review.asked(3) == {"codex": ["CX-1"]}
    review.hear(3, "codex", verdict("CX-1", "CONFIRM", BLOCKER))
    assert review.ending == ("disputed", BLOCKER)


def test_a_split_pair_ends_when_the_lower_rating_gives_in():
    review = Review([finding("CC-1", MINOR)], [finding("CX-1")], same=[["CC-1", "CX-1"]])
    review.hear(2, "claude", verdict("CX-1", "CONFIRM", BLOCKER))
    assert review.asked(3) == {}
    assert review.ending == ("both", BLOCKER)


def test_a_group_may_hold_two_findings_of_one_side():
    review = Review([finding("CC-1", MINOR), finding("CC-2")], [finding("CX-1", MINOR)], same=[["CC-1", "CC-2", "CX-1"]])
    assert review.asked(2) == {"codex": ["CC-2"]}


def test_a_carried_over_blocker_goes_to_both():
    review = Review(carried=[{"id": "OLD-1"}])
    assert review.asked(2) == {"claude": ["OLD-1"], "codex": ["OLD-1"]}
    assert review.ending == ("unanswered", BLOCKER)
    review.hear(2, "claude", verdict("OLD-1", "REJECT", "none"))
    review.hear(2, "codex", verdict("OLD-1", "CONFIRM", BLOCKER))
    assert review.asked(3) == {"codex": ["OLD-1"]}
    review.hear(3, "codex", verdict("OLD-1", "REJECT", "none"))
    assert review.ending == ("rejected", "none")


@pytest.mark.parametrize("answer", [verdict("CC-1", "REJECT", "none"), verdict("CC-1", "REVISE", MINOR)])
def test_a_blocker_the_other_side_does_not_hold_goes_back_to_its_owner(answer):
    review = Review(claude=[finding("CC-1")]).hear(2, "codex", answer)
    assert review.asked(3) == {"claude": ["CC-1"]}
    assert review.ending == ("disputed", BLOCKER)


def test_the_owner_may_give_a_blocker_up():
    review = Review(claude=[finding("CC-1")]).hear(2, "codex", verdict("CC-1", "REJECT", "none"))
    review.hear(3, "claude", withdrawn=["CC-1"])
    assert review.ending == ("withdrawn", "none")


def test_a_stand_in_cannot_give_up_a_minor_finding_of_codex_either():
    review = Review(claude=[finding("CC-1")], peer=[finding("CX-1", MINOR)], same=[["CC-1", "CX-1"]])
    review.hear(2, "codex", verdict("CC-1", "REJECT", "none"), stand_in=True).hear(3, "claude", withdrawn=["CC-1"])
    assert review.ending == ("rejected by the other side", MINOR)


def test_withdrawing_a_duplicate_does_not_give_the_blocker_up():
    review = Review(claude=[finding("CC-1", MINOR), finding("CC-2")], same=[["CC-1", "CC-2"]]).hear(2, "codex", verdict("CC-2", "REVISE", MINOR))
    review.hear(3, "claude", verdict("CC-2", "CONFIRM", BLOCKER), withdrawn=["CC-1"])
    assert review.ending == ("disputed", BLOCKER)
    review.hear(3, "claude", withdrawn=["CC-1"])
    assert review.ending == ("disputed", BLOCKER)


def test_a_confirmed_blocker_is_not_argued_again():
    review = Review(claude=[finding("CC-1")]).hear(2, "codex", verdict("CC-1", "CONFIRM", BLOCKER))
    assert review.asked(3) == {}
    assert review.ending == ("confirmed", BLOCKER)


def test_a_minor_finding_goes_back_only_when_the_other_side_calls_it_blocking():
    minor = finding("CC-1", MINOR, "fix-before-merge")
    assert Review(claude=[minor]).hear(2, "codex", verdict("CC-1", "REVISE", BLOCKER)).asked(3) == {"claude": ["CC-1"]}
    rejected = Review(claude=[minor]).hear(2, "codex", verdict("CC-1", "REJECT", "none"))
    assert rejected.asked(3) == {}
    assert rejected.ending == ("rejected by the other side", MINOR)
    assert {"non-blocking", "rejected"} <= set(rejected.allowed)


def test_a_verdict_that_cites_no_code_does_not_count():
    review = Review(claude=[finding("CC-1")]).hear(2, "codex", verdict("CC-1", "REJECT", "none", evidence="I looked at it"))
    assert review.ending == ("unanswered", BLOCKER)


def test_a_stand_in_cannot_give_up_what_codex_raised():
    review = Review(peer=[finding("CX-1")]).hear(2, "claude", verdict("CX-1", "CONFIRM", BLOCKER))
    review.hear(2, "codex", withdrawn=["CX-1"], stand_in=True)
    assert review.asked(3) == {"codex": ["CX-1"]}
    assert review.ending == ("disputed", BLOCKER)
    review.hear(3, "codex", verdict("CX-1", "REJECT", "none"), stand_in=True)
    assert review.ending == ("disputed", BLOCKER), "Codex itself never answered"


def test_codex_itself_can():
    review = Review(peer=[finding("CX-1")]).hear(2, "claude", verdict("CX-1", "REJECT", "none"))
    review.hear(3, "codex", verdict("CX-1", "REJECT", "none"))
    assert review.ending == ("withdrawn", "none")


@pytest.mark.parametrize("review", [
    Review([finding("CC-1")], [finding("CX-1")], same=[["CC-1", "CX-1"]]),
    Review([finding("CC-1")]).hear(2, "codex", verdict("CC-1", "CONFIRM", BLOCKER)),
    Review([finding("CC-1")]).hear(2, "codex", verdict("CC-1", "REJECT", "none")),
    Review([finding("CC-1")]),
])
def test_the_judge_cannot_lower_a_blocker(review):
    assert not {"non-blocking", "nit", "not-worth-raising", "rejected"} & set(review.allowed)
    assert "unresolved" in review.allowed


def test_only_a_blocker_the_two_settled_is_the_judges_to_post_or_drop():
    settled = Review([finding("CC-1")]).hear(2, "codex", verdict("CC-1", "CONFIRM", BLOCKER))
    open_one = Review([finding("CC-1")]).hear(2, "codex", verdict("CC-1", "REJECT", "none"))
    assert {"blocking", "dropped-by-judge"} <= set(settled.allowed)
    assert not {"blocking", "dropped-by-judge"} & set(open_one.allowed)


def test_a_judge_who_finds_a_minor_finding_blocking_overrules_one_reviewer_but_not_two():
    assert "blocking" in Review([finding("CC-1", MINOR)]).allowed
    both = Review([finding("CC-1", MINOR)], [finding("CX-1", MINOR)], same=[["CC-1", "CX-1"]])
    assert "blocking" not in both.allowed and "unresolved" in both.allowed


def test_nobody_argues_with_a_lone_reviewer_so_the_judges_own_read_settles_its_blocker():
    review = Review([finding("A-1")], alone=True)
    assert review.ending == ("not cross-checked", BLOCKER)
    assert {"blocking", "unresolved", "dropped-by-judge"} <= set(review.allowed)


@pytest.mark.parametrize("answer, ending", [
    (verdict("OLD-1", "CONFIRM", BLOCKER), ("confirmed", BLOCKER)),
    (verdict("OLD-1", "REJECT", "none"), ("rejected", "none")),
])
def test_a_lone_reviewer_settles_a_carried_over_blocker(answer, ending):
    assert Review(carried=[{"id": "OLD-1"}], alone=True).hear(2, "claude", answer).ending == ending


def test_a_verdict_can_only_confirm_reject_or_revise():
    schema = json.loads((SKILL / "schemas" / "verdicts.json").read_text())
    verdict_word = schema["properties"]["verdicts"]["items"]["properties"]["verdict"]
    assert verdict_word["enum"] == ["CONFIRM", "REJECT", "REVISE"]
