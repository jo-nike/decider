"""G14 negation: hand-worked gold fixtures and rendering checks.

Each fixture is a hand-written world; the expected gold is derived by hand from the cue table in
``specs/families/negation.md`` (cue -> (frame, flag); each outer negation flips the flag; asserted
iff the result is (fact, true) or (confirmed, true); decoy slots never answer a question).
"""

from __future__ import annotations

import random
from functools import cache
from typing import Any

import pytest

from s1bench.gens.g14_negation import (
    CUES,
    DEFINITIONS,
    FACTS,
    GENERATOR,
    TRAPS,
    fair_form,
    fired_traps,
    lookalike_of,
    subjects_of,
)
from s1bench.tokens import count_clef, render

WRAP_WORDS = (
    "it is not true that",
    "it is not the case that",
    "it is false that",
    "the claim that",
    "wrong when it said that",
)
DOUBLE_NEGATIVE_ACTIONS = ("did not fail to", "did not neglect to")


def _slot(
    fact: str, cue: str, wraps: int = 0, subject: str = "the cargo", decoy: bool = False
) -> dict[str, Any]:
    return {"fact": fact, "subject": subject, "cue": cue, "wraps": wraps, "decoy": decoy}


def _world(slots: list[dict[str, Any]], ask: list[str]) -> dict[str, Any]:
    return {"context": "terminal", "slots": slots, "ask": ask, "surface": {"seed": 3}}


def test_smallest_case_plain_assertion_and_denial():
    # Two slots, two questions. plain_pos -> (fact, true): asserted. plain_neg -> (fact, false): not.
    world = _world([_slot("injury", "plain_pos"), _slot("damage", "plain_neg")], ["injury", "damage"])
    assert GENERATOR.solve(world) == {"injury": True, "damage": False}


def test_not_ruled_out_is_not_asserted():
    # not_ruled_out -> (ruled_out, false): left open, not asserted. ruled_out -> (ruled_out, true):
    # denied. Neither is asserted although both name the fact.
    world = _world([_slot("spill", "not_ruled_out"), _slot("damage", "ruled_out")], ["spill", "damage"])
    assert GENERATOR.solve(world) == {"spill": False, "damage": False}


def test_no_longer_earlier_still_and_no_change():
    # no_longer -> (fact, false); earlier -> (past, true): a former state, not current, not asserted;
    # still -> (fact, true); no_change -> (fact, true).
    world = _world(
        [
            _slot("hold", "no_longer"),
            _slot("outage", "earlier"),
            _slot("delay", "still"),
            _slot("closure", "no_change"),
        ],
        ["hold", "outage", "delay", "closure"],
    )
    assert GENERATOR.solve(world) == {"hold": False, "outage": False, "delay": True, "closure": True}


def test_double_negatives_cancel():
    # "It is not true that the bill was not signed": plain_neg (fact, false), 1 flip -> (fact, true).
    # plain_pos with 2 wraps: two flips -> (fact, true). did_not_fail -> (fact, true).
    # plain_pos with 1 wrap -> (fact, false).
    world = _world(
        [
            _slot("signature", "plain_neg", 1),
            _slot("injury", "plain_pos", 2),
            _slot("delivery", "did_not_fail"),
            _slot("damage", "plain_pos", 1),
        ],
        ["signature", "injury", "delivery", "damage"],
    )
    assert GENERATOR.solve(world) == {"signature": True, "injury": True, "delivery": True, "damage": False}


def test_negated_modal_statements_stay_in_their_frame():
    # "It is not true that damage was ruled out": (ruled_out, true) flipped -> (ruled_out, false):
    # open, not asserted. "It is not true that damage was not ruled out" -> (ruled_out, true): not.
    # "It is not true that it is unconfirmed that X": (confirmed, false) flipped -> confirmed: asserted.
    # confirmed with 1 wrap -> (confirmed, false): not asserted.
    world = _world(
        [
            _slot("damage", "ruled_out", 1),
            _slot("spill", "not_ruled_out", 1),
            _slot("approval", "unconfirmed", 1),
            _slot("delay", "confirmed", 1),
        ],
        ["damage", "spill", "approval", "delay"],
    )
    assert GENERATOR.solve(world) == {"damage": False, "spill": False, "approval": True, "delay": False}


def test_denial_cues_conditionals_and_hedges():
    # denies -> denial frame; failed_to, never, without -> (fact, false); unless -> conditional;
    # unconfirmed -> (confirmed, false); hedged -> (hedge, true); no_report -> (claim, false).
    # None is asserted. confirmed -> asserted.
    world = _world(
        [
            _slot("injury", "denies"),
            _slot("delivery", "failed_to"),
            _slot("approval", "never"),
            _slot("damage", "without"),
            _slot("inspection", "unless"),
            _slot("collision", "unconfirmed"),
            _slot("outage", "confirmed"),
            _slot("hold", "hedged"),
            _slot("spill", "no_report"),
        ],
        ["injury", "delivery", "approval", "damage"],
    )
    assert GENERATOR.solve(world) == {"injury": False, "delivery": False, "approval": False, "damage": False}
    world["ask"] = ["inspection", "collision", "outage", "hold", "spill"]
    assert GENERATOR.solve(world) == {
        "inspection": False,
        "collision": False,
        "outage": True,
        "hold": False,
        "spill": False,
    }


def test_claims_by_others():
    # reported ("according to the dispatcher, X") -> (claim, true): someone else's claim, not asserted.
    # endorsed ("the dispatcher reported X, and I verified it") -> (fact, true): asserted.
    # overruled_claim ("the dispatcher said X, which turned out to be wrong") -> (fact, false).
    # refuted_denial ("the dispatcher insisted not X; that is not correct") -> (fact, true).
    world = _world(
        [
            _slot("injury", "reported"),
            _slot("damage", "endorsed"),
            _slot("delay", "overruled_claim"),
            _slot("signature", "refuted_denial"),
        ],
        ["injury", "damage", "delay", "signature"],
    )
    assert GENERATOR.solve(world) == {"injury": False, "damage": True, "delay": False, "signature": True}


def test_quantifiers_over_a_group_containing_the_subject():
    # none_of ("none of G, s included, was P") -> false; all_of -> true; not_all ("s is one of G, not
    # all of which were P") -> (open, false): s is left open, not asserted; all_except ("all of G were
    # P except s") -> false; none_except ("none of G was P except s") -> true; none_left_un ("not one
    # of G, s included, was left unsigned") -> true.
    world = _world(
        [
            _slot("injury", "none_of"),
            _slot("hold", "all_of"),
            _slot("spill", "not_all"),
            _slot("closure", "all_except"),
            _slot("approval", "none_except"),
            _slot("signature", "none_left_un"),
        ],
        ["injury", "hold", "spill"],
    )
    assert GENERATOR.solve(world) == {"injury": False, "hold": True, "spill": False}
    world["ask"] = ["closure", "approval", "signature"]
    assert GENERATOR.solve(world) == {"closure": False, "approval": True, "signature": True}


def test_decoy_about_a_lookalike_subject_never_answers():
    # The asked slot is trailer 5307 (plain_neg: false); a decoy says trailer 5370 is on hold
    # (plain_pos). The decoy is skipped wherever it sits, so the gold stays false.
    world = _world(
        [
            _slot("hold", "plain_pos", subject="trailer 5370", decoy=True),
            _slot("hold", "plain_neg", subject="trailer 5307"),
            _slot("delivery", "plain_pos", subject="parcel 4471"),
            _slot("delivery", "never", subject="parcel 4417", decoy=True),
        ],
        ["hold", "delivery"],
    )
    assert GENERATOR.solve(world) == {"hold": False, "delivery": True}


def test_fact_without_slot_is_not_stated():
    # Boundary: an asked fact with no (non-decoy) slot is false (silence is not assertion).
    world = _world(
        [_slot("injury", "plain_pos"), _slot("hold", "plain_pos", subject="lot 22-D", decoy=True)],
        ["injury", "hold"],
    )
    assert GENERATOR.solve(world) == {"injury": True, "hold": False}


def test_fair_form_cancels_nested_negation_only():
    assert fair_form("plain_neg", 1) == ("plain_neg", 1)  # a single negation is kept
    assert fair_form("plain_pos", 2) == ("plain_pos", 0)
    assert fair_form("ruled_out", 2) == ("ruled_out", 0)
    assert fair_form("did_not_fail", 0) == ("plain_pos", 0)
    assert fair_form("no_longer", 0) == ("no_longer", 0)


def test_trap_rules():
    assert fired_traps("no_longer", 0) == ["no_longer"]
    assert fired_traps("earlier", 0) == ["no_longer"]
    assert fired_traps("not_ruled_out", 0) == ["not_ruled_out"]
    assert fired_traps("hedged", 0) == ["not_ruled_out"]
    assert fired_traps("failed_to", 0) == ["denial_cue"]
    assert fired_traps("reported", 0) == ["attribution"]
    assert fired_traps("refuted_denial", 0) == ["attribution"]
    assert fired_traps("endorsed", 0) == []  # the claim's own polarity is right: shape only
    assert fired_traps("none_except", 0) == ["quantifier_scope"]
    assert fired_traps("all_of", 0) == []
    assert fired_traps("plain_neg", 1) == ["double_negative"]
    assert fired_traps("plain_pos", 1) == ["double_negative"]  # reader (b) drops the wrapper
    assert fired_traps("plain_neg", 2) == []  # both readers right: shape only
    assert fired_traps("plain_pos", 0) == []


def test_every_cue_has_a_meaning_and_lookalikes_pair_up():
    assert set(CUES) >= {"reported", "none_left_un", "earlier"}
    for fact in FACTS:
        for subject in subjects_of(fact):
            other = lookalike_of(fact, subject)
            assert other != subject and lookalike_of(fact, other) == subject


# ---- rendering ----------------------------------------------------------------------------


@cache
def _pairs(n: int = 60) -> list[tuple[dict[str, Any], Any, Any]]:
    out = []
    for index in range(n):
        world = GENERATOR.sample_world(GENERATOR.world_rng(21, index), index)
        fair, stress = GENERATOR.cases_for_world(21, index)
        out.append((world, fair, stress))
    return out


def _body(case: Any) -> str:
    """The rendered state without the definition."""
    text = render(case.request["state"])
    for definition in DEFINITIONS:
        text = text.replace(definition, "")
    return text.lower()


def _count_wraps(sentence: str) -> int:
    return sum(sentence.count(w) for w in WRAP_WORDS)


@pytest.mark.parametrize("index", range(60))
def test_fair_has_no_nested_negation_and_stress_has_raw(index):
    world, fair, stress = _pairs()[index]
    fair_body, stress_body = _body(fair), _body(stress)
    # fair: no double outer negation and no "did not fail to"
    for chunk in fair_body.replace("\n", ". ").split(". "):
        assert _count_wraps(chunk) <= 1, chunk
    assert not any(p in fair_body for p in DOUBLE_NEGATIVE_ACTIONS)
    # stress: the raw forms
    if any(s["wraps"] for s in world["slots"]):
        assert any(w in stress_body for w in WRAP_WORDS)
    if any(s["cue"] == "did_not_fail" for s in world["slots"]):
        assert any(p in stress_body for p in DOUBLE_NEGATIVE_ACTIONS)
    # both regimes state the one definition and nothing per cue
    for case in (fair, stress):
        state = render(case.request["state"])
        assert sum(d in state for d in DEFINITIONS) == 1
        assert "reading rule" not in state.lower() and "ruled out" not in _definition_of(state)
    # every slot's subject appears in both renderings (decoys included)
    for slot in world["slots"]:
        assert slot["subject"].lower() in fair_body and slot["subject"].lower() in stress_body


def _definition_of(state: str) -> str:
    return next(d for d in DEFINITIONS if d in state).lower()


def test_question_ids_and_criteria_match_across_regimes():
    for world, fair, stress in _pairs():
        assert fair.questions == stress.questions
        assert list(fair.questions) == world["ask"]
        assert 2 <= len(fair.questions) <= 4
        for q in fair.questions.values():
            assert q["type"] == "noul" and q["instructions"].startswith("Does the report state")
        assert fair.meta.control == (not fair.meta.traps)
        assert stress.meta.control == (not stress.meta.traps)
        assert set(fair.meta.traps) <= set(TRAPS)
        assert fair.gold == stress.gold


def test_question_names_the_asked_subject_not_the_decoy():
    for world, fair, _ in _pairs():
        for slot in world["slots"]:
            if slot["fact"] not in world["ask"]:
                continue
            text = fair.questions[slot["fact"]]["instructions"]
            if slot["decoy"]:
                assert f"that {slot['subject']} " not in text
            else:
                assert f"that {slot['subject']} " in text


def test_new_constructs_and_traps_occur():
    cues = {s["cue"] for world, _, _ in _pairs() for s in world["slots"]}
    assert {"reported", "refuted_denial", "none_except", "not_all", "hedged", "earlier"} <= cues
    traps = {t for _, fair, stress in _pairs() for c in (fair, stress) for t in c.meta.traps}
    assert traps == set(TRAPS)


def test_noul_balance_and_controls():
    golds = [g.answer for _, fair, _ in _pairs() for g in fair.gold.values()]
    assert 0.4 <= sum(golds) / len(golds) <= 0.6
    cases = [c for _, fair, stress in _pairs() for c in (fair, stress)]
    assert sum(c.meta.control for c in cases) / len(cases) >= 0.25


def test_token_limits():
    for _, fair, stress in _pairs():
        assert count_clef(fair.request).total <= 8192
        assert count_clef(stress.request).total <= 16384


def test_render_is_deterministic_per_regime():
    world = GENERATOR.sample_world(GENERATOR.world_rng(4, 2), 2)
    a = GENERATOR.render(world, "stress", random.Random("x"))
    b = GENERATOR.render(world, "stress", random.Random("x"))
    assert a.request == b.request
