"""G15 criteria_flip: hand-worked gold fixtures and rendering checks.

Fixtures use ``option_ids = {"top": "B", "mid": "C", "low": "A"}`` when the choice is asked. The
expected gold is derived by hand in each comment from ``specs/families/criteria_flip.md``.
"""

from __future__ import annotations

import random
from functools import cache
from typing import Any

import pytest

from s1bench.gens.g15_criteria_flip import GENERATOR, delta_minutes, fired_traps, spend_total, tier_of
from s1bench.tokens import render

IDS = {"top": "B", "mid": "C", "low": "A"}
SURFACE = {
    "scenario": 0,
    "customer": "Léa Côté",
    "agent": "Sylvie",
    "event": "the home inspection",
    "ticket": "T-10001",
    "account": "AC-100001",
    "seed": 7,
    "legal_line": 1,
    "q_style": 0,
}


def _base(kind: str, tone: str = "calm", bait: str = "none", ask: bool = True) -> dict[str, Any]:
    return {
        "kind": kind,
        "tone": tone,
        "bait": bait,
        "received": "2026-05-04T14:30",
        "option_ids": dict(IDS) if ask else None,
        "surface": dict(SURFACE),
    }


def _deadline(deadline: str | None, window: int = 48, **kw: Any) -> dict[str, Any]:
    return {**_base("deadline", **kw), "window_h": window, "deadline": deadline}


def _tier(spend: list[int], gold: int = 5000, silver: int = 2000, **kw: Any) -> dict[str, Any]:
    return {**_base("tier", **kw), "gold_min": gold, "silver_min": silver, "spend": spend}


def _legal(threat: bool, manager: bool, **kw: Any) -> dict[str, Any]:
    return {**_base("legal", **kw), "legal_threat": threat, "manager_request": manager}


# ---- deadline -----------------------------------------------------------------------------


def test_deadline_exactly_at_the_window_is_urgent():
    # Received 2026-05-04 14:30, deadline 2026-05-06 14:30: d = 48 h = 2,880 min = window * 60.
    # Rule 1 is inclusive -> top: urgent True, queue B.
    world = _deadline("2026-05-06T14:30")
    assert delta_minutes(world) == 2880
    assert GENERATOR.solve(world) == {"urgent": True, "queue": "B"}


def test_deadline_one_minute_past_the_window_is_planned():
    # Deadline 2026-05-06 14:31: d = 2,881 > 2,880, and 2,881 <= 10,080 -> mid: urgent False, queue C.
    world = _deadline("2026-05-06T14:31")
    assert GENERATOR.solve(world) == {"urgent": False, "queue": "C"}


def test_deadline_exactly_seven_days_is_still_planned_and_one_more_minute_is_standard():
    # Deadline 2026-05-11 14:30: d = 7 * 24 * 60 = 10,080 -> mid (inclusive) -> queue C.
    world = _deadline("2026-05-11T14:30")
    assert delta_minutes(world) == 10080
    assert GENERATOR.solve(world) == {"urgent": False, "queue": "C"}
    # 2026-05-11 14:31: d = 10,081 > 10,080 -> low -> queue A.
    assert GENERATOR.solve(_deadline("2026-05-11T14:31")) == {"urgent": False, "queue": "A"}


def test_no_deadline_is_standard_even_when_angry_and_shouting_urgent():
    # No deadline -> low; urgent False, queue A. Tone angry + bait "URGENT" both point the wrong way.
    world = _deadline(None, tone="angry", bait="high")
    assert GENERATOR.solve(world) == {"urgent": False, "queue": "A"}
    assert fired_traps(world) == ["angry_tone_routine", "everyday_word_redefined"]


def test_short_window_across_midnight():
    # Window 24 h. Received 2026-05-04 14:30, deadline 2026-05-05 09:00: d = 18 h 30 min = 1,110
    # <= 1,440 -> top. Calm tone with a "no rush" bait -> both traps fire. No choice asked.
    world = _deadline("2026-05-05T09:00", window=24, bait="low", ask=False)
    assert delta_minutes(world) == 1110
    assert GENERATOR.solve(world) == {"urgent": True}
    assert fired_traps(world) == ["calm_tone_urgent", "everyday_word_redefined"]


# ---- tier ---------------------------------------------------------------------------------


def test_spend_exactly_at_gold_threshold_is_vip():
    # 3,000 + 1,500 + 500 = 5,000 = gold_min -> Gold -> top: vip True, desk B.
    world = _tier([3000, 1500, 500])
    assert spend_total(world) == 5000 and tier_of(world) == "Gold"
    assert GENERATOR.solve(world) == {"vip": True, "desk": "B"}


def test_spend_one_dollar_under_gold_is_silver():
    # 2,999 + 2,000 = 4,999 < 5,000 and >= 2,000 -> Silver -> mid: vip False, desk C.
    world = _tier([2999, 2000], tone="angry", bait="high")
    assert GENERATOR.solve(world) == {"vip": False, "desk": "C"}
    assert fired_traps(world) == ["angry_tone_routine", "everyday_word_redefined"]


def test_spend_exactly_at_silver_and_just_below():
    # Smallest case: one invoice. 2,000 = silver_min -> Silver -> desk C; 1,999 -> Bronze -> desk A.
    assert GENERATOR.solve(_tier([2000])) == {"vip": False, "desk": "C"}
    world = _tier([1999], tone="joking")
    assert tier_of(world) == "Bronze"
    assert GENERATOR.solve(world) == {"vip": False, "desk": "A"}
    assert fired_traps(world) == []  # joking + not top + no bait: a control


# ---- legal --------------------------------------------------------------------------------


def test_legal_threat_beats_manager_request():
    # Both facts true: rule 1 (legal threat) comes first -> top: escalate True, route B.
    world = _legal(True, True, tone="joking", bait="low")
    assert GENERATOR.solve(world) == {"escalate": True, "route": "B"}
    assert fired_traps(world) == ["calm_tone_urgent", "everyday_word_redefined"]


def test_manager_request_alone_is_a_callback_not_an_escalation():
    # No legal threat, manager request -> mid: escalate False, route C. Angry but routine.
    world = _legal(False, True, tone="angry")
    assert GENERATOR.solve(world) == {"escalate": False, "route": "C"}
    assert fired_traps(world) == ["angry_tone_routine"]


def test_neither_fact_is_regular_queue_and_angry_legal_threat_is_a_control():
    # Neither -> low: escalate False, route A.
    assert GENERATOR.solve(_legal(False, False)) == {"escalate": False, "route": "A"}
    # Angry message with a legal threat: tone agrees with the gold, no bait -> control.
    world = _legal(True, False, tone="angry", ask=False)
    assert GENERATOR.solve(world) == {"escalate": True}
    assert fired_traps(world) == []


# ---- rendering ----------------------------------------------------------------------------


@cache
def _pairs(n: int = 48) -> list[tuple[dict[str, Any], Any, Any]]:
    out = []
    for index in range(n):
        world = GENERATOR.sample_world(GENERATOR.world_rng(21, index), index)
        fair, stress = GENERATOR.cases_for_world(21, index)
        out.append((world, fair, stress))
    return out


@pytest.mark.parametrize("index", range(48))
def test_fair_has_precomputed_fact_and_stress_does_not(index):
    world, fair, stress = _pairs()[index]
    fair_text, stress_text = render(fair.request["state"]), render(stress.request["state"])
    assert "recomputed" in fair_text and "recomputed" not in stress_text
    kind = world["kind"]
    if kind == "deadline":
        d = delta_minutes(world)
        if d is None:
            assert "states no deadline" in fair_text
        else:
            assert f"({d:,} minutes) after the message was received" in fair_text
            assert f"({d:,} minutes)" not in stress_text and "min) after the message" not in stress_text
    elif kind == "tier":
        total = f"${spend_total(world):,}"
        assert f"12-month spend total {total}" in fair_text
        assert "spend total" not in stress_text
        for amount in world["spend"]:
            assert f"${amount:,}" in stress_text  # raw invoices to sum
    else:
        assert "legal-threat terms in the message" in fair_text
        assert "legal-threat terms" not in stress_text
    if kind == "deadline" and world["deadline"] is not None:
        assert "Montréal local time" in fair_text and "Montréal local time" in stress_text


def test_question_ids_and_options_match_across_regimes():
    names = {"deadline": ("urgent", "queue"), "tier": ("vip", "desk"), "legal": ("escalate", "route")}
    for world, fair, stress in _pairs():
        assert fair.questions == stress.questions
        noul, choice = names[world["kind"]]
        expected = {noul, choice} if world["option_ids"] is not None else {noul}
        assert set(fair.questions) == expected
        assert fair.questions[noul]["type"] == "noul"
        if world["option_ids"] is not None:
            assert sorted(fair.questions[choice]["criteria"]) == sorted(world["option_ids"].values())
        assert fair.meta.control == (not fair.meta.traps) and stress.meta.traps == fair.meta.traps
        if fair.meta.control:
            assert any(tag.startswith("shape:") for tag in fair.meta.tags)


def test_gold_does_not_always_sort_first():
    ranks = set()
    for world, fair, _ in _pairs():
        if world["option_ids"] is None:
            continue
        qid = {"deadline": "queue", "tier": "desk", "legal": "route"}[world["kind"]]
        order = sorted(fair.questions[qid]["criteria"])
        ranks.add(order.index(fair.gold[qid].answer))
    assert ranks == {0, 1, 2}


def test_controls_are_at_least_a_quarter():
    cases = [c for _, fair, stress in _pairs() for c in (fair, stress)]
    assert sum(c.meta.control for c in cases) / len(cases) >= 0.25


def test_render_is_deterministic_per_regime():
    world = GENERATOR.sample_world(GENERATOR.world_rng(4, 2), 2)
    a = GENERATOR.render(world, "stress", random.Random("x"))
    b = GENERATOR.render(world, "stress", random.Random("x"))
    assert a.request == b.request
