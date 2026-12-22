"""G36 `vote_tally`: hand-worked gold fixtures and rendering checks (spec: specs/families/vote_tally.md)."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from s1bench.gens import get_generator
from s1bench.gens.g36_vote_tally import fired_traps, irv_rounds
from tests.gens._fresh_checks import generated_pairs_are_consistent, render_both

GEN = get_generator("vote_tally")
HALF_STRICT = {"num": 1, "den": 2, "strict": True}


def motion(
    members: int, yes: int, no: int, abstain: int, quorum: dict[str, Any], threshold: dict[str, Any]
) -> dict[str, Any]:
    return {
        "kind": "motion",
        "body": "Rimouski parent council",
        "motion": "amend bylaw 7",
        "members": members,
        "present": yes + no + abstain,
        "yes": yes,
        "no": no,
        "abstain": abstain,
        "quorum": quorum,
        "threshold": threshold,
        "ask": ["quorum", "passes"],
    }


def irv(ballots: list[tuple[int, list[str]]], ask: list[str]) -> dict[str, Any]:
    return {
        "kind": "irv",
        "body": "Alma food bank board",
        "office": "chair",
        "candidates": ["arsenault", "bouchard", "cote"],
        "ballots": [{"count": n, "ranking": r} for n, r in ballots],
        "ask": ask,
    }


FIXTURES: list[tuple[str, dict[str, Any], dict[str, Any]]] = [
    (
        # 15 members, 8 present: 8 > 7.5 -> quorum. Votes cast 4 + 2 = 6; 4 > 3 -> passes.
        "majority_of_votes_cast",
        motion(15, 4, 2, 2, HALF_STRICT, {"base": "cast", **HALF_STRICT}),
        {"quorum": True, "passes": True},
    ),
    (
        # Same meeting, majority of the members present: 4 > 4 is false -> fails.
        "majority_of_members_present",
        motion(15, 4, 2, 2, HALF_STRICT, {"base": "present", **HALF_STRICT}),
        {"quorum": True, "passes": False},
    ),
    (
        # 16 members, 8 present: "more than half" needs more than 8 -> no quorum, so nothing passes.
        "exactly_half_is_not_more_than_half",
        motion(16, 8, 0, 0, HALF_STRICT, {"base": "cast", **HALF_STRICT}),
        {"quorum": False, "passes": False},
    ),
    (
        # At least two thirds of the 9 votes cast: 6 >= 6 -> passes (12 members, 9 present, quorum 9 > 6).
        "at_least_two_thirds_met_exactly",
        motion(12, 6, 3, 0, HALF_STRICT, {"base": "cast", "num": 2, "den": 3, "strict": False}),
        {"quorum": True, "passes": True},
    ),
    (
        # Round 1: Arsenault 8, Bouchard 7, Côté 5 of 20; nobody above 10. Côté is eliminated and the 5
        # ballots go to Bouchard: 12 of 20 -> Bouchard wins although Arsenault led round 1.
        "runoff_overturns_first_round_leader",
        irv(
            [(8, ["arsenault", "bouchard"]), (7, ["bouchard", "cote"]), (5, ["cote", "bouchard"])],
            ["winner", "lead"],
        ),
        {"winner": "bouchard", "lead": False},
    ),
    (
        # Round 1: 9, 6, 5 of 20. Côté out; those 5 ballots rank nobody else and stop counting. Round 2:
        # Arsenault 9 of 15 counting ballots, more than half -> Arsenault.
        "exhausted_ballots_shrink_the_majority",
        irv([(9, ["arsenault"]), (6, ["bouchard", "arsenault"]), (5, ["cote"])], ["winner", "lead"]),
        {"winner": "arsenault", "lead": True},
    ),
]


@pytest.mark.parametrize(("name", "w", "expected"), FIXTURES, ids=[f[0] for f in FIXTURES])
def test_fixture_gold(name, w, expected):
    assert GEN.solve(copy.deepcopy(w)) == expected
    render_both(GEN, w, expected)


def test_rounds_and_traps():
    by_name = {name: w for name, w, _ in FIXTURES}
    assert irv_rounds(by_name["runoff_overturns_first_round_leader"]) == [
        {"arsenault": 8, "bouchard": 7, "cote": 5},
        {"arsenault": 8, "bouchard": 12},
    ]
    assert irv_rounds(by_name["exhausted_ballots_shrink_the_majority"])[-1] == {"arsenault": 9, "bouchard": 6}
    assert fired_traps(by_name["runoff_overturns_first_round_leader"], "fair") == ["first_round_leader"]
    # counting the 2 abstentions as votes cast: 4 > 4 fails
    assert "abstentions_counted_as_cast" in fired_traps(by_name["majority_of_votes_cast"], "stress")
    assert "exactly_the_fraction_is_enough" in fired_traps(
        by_name["exactly_half_is_not_more_than_half"], "fair"
    )


def test_generated_pairs():
    generated_pairs_are_consistent(GEN)
