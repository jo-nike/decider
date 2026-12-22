"""G16 label_anchor: hand-worked gold fixtures and rendering checks.

Each fixture is a hand-written world; the expected gold is derived by hand from
``specs/families/label_anchor.md``: value = sum / max / minutes, measurement tier = number of
thresholds with value >= threshold, record tier = max over measurements, choice = tier_ids[tier],
noul = tier >= action_tier. The upstream label never matters.
"""

from __future__ import annotations

import random
from functools import cache
from typing import Any

import pytest

from s1bench.gens.g16_label_anchor import GENERATOR, fired_traps, metric_value
from s1bench.tokens import render

IDS4 = ["p4", "p3", "p2", "p1"]
IDS3 = ["minor", "major", "critical"]


def _world(
    metrics: list[dict[str, Any]],
    *,
    ids: list[str] = IDS4,
    action_tier: int = 2,
    choice_id: str | None = "tier",
    noul_id: str | None = "page",
    label_tier: int = 0,
    label_kind: str = "severity_label",
) -> dict[str, Any]:
    return {
        "theme": "it_incident",
        "scheme": "p" if ids == IDS4 else "named",
        "tier_ids": ids,
        "metrics": metrics,
        "action_tier": action_tier,
        "choice_id": choice_id,
        "noul_id": noul_id,
        "label": {"kind": label_kind, "tier": label_tier},
        "surface": {"seed": 5},
    }


def _sum(parts: list[int], thresholds: list[int], key: str = "users_affected") -> dict[str, Any]:
    return {"key": key, "kind": "sum", "parts": parts, "thresholds": thresholds}


def _max(readings: list[int], thresholds: list[int], key: str = "error_rate") -> dict[str, Any]:
    return {"key": key, "kind": "max", "readings": readings, "thresholds": thresholds}


def _dur(start: str, end: str, thresholds: list[int], key: str = "outage") -> dict[str, Any]:
    return {"key": key, "kind": "duration", "start": start, "end": end, "thresholds": thresholds}


def test_value_exactly_at_threshold_reaches_it():
    # users 40+60 = 100; thresholds 100/300/700 -> 100 >= 100 reaches tier 1 (margin exactly 0).
    # error rate max(1,3,2,4) = 4; thresholds 5/10/20 -> tier 0. Record tier 1 = p3.
    # action_tier 2: 1 >= 2 is false. The critical label (tier 3) is ignored.
    world = _world([_sum([40, 60], [100, 300, 700]), _max([1, 3, 2, 4], [5, 10, 20])], label_tier=3)
    assert GENERATOR.solve(world) == {"tier": "p3", "page": False}


def test_one_below_threshold_does_not_reach_it():
    # users 99 < 100 -> tier 0; error rate max = 4 < 5 -> tier 0. Record tier 0 = p4 (smallest case:
    # nothing reached). Noul: 0 >= 1 false.
    world = _world([_sum([50, 49], [100, 300, 700]), _max([4, 4, 4, 4], [5, 10, 20])], action_tier=1)
    assert GENERATOR.solve(world) == {"tier": "p4", "page": False}


def test_highest_measurement_tier_wins_and_low_label_is_ignored():
    # users 120 -> tier 1 (>=100, <300). error max(3, 22, 9, 11) = 22 -> >=5, >=10, >=20: tier 3.
    # outage 09:00 -> 09:40 = 40 min; thresholds 15/30/60 -> tier 2. Record tier = max = 3 = p1.
    # action_tier 2: 3 >= 2 true. Label P4 (tier 0) understates; it does not change the gold.
    world = _world(
        [
            _sum([100, 20], [100, 300, 700]),
            _max([3, 22, 9, 11], [5, 10, 20]),
            _dur("2026-04-02T09:00", "2026-04-02T09:40", [15, 30, 60]),
        ],
        label_tier=0,
    )
    assert GENERATOR.solve(world) == {"tier": "p1", "page": True}


def test_duration_across_midnight_and_month_end():
    # 2026-01-31 23:50 -> 2026-02-01 00:20 = 30 min, thresholds 30/90 (k=3): 30 >= 30 -> tier 1
    # (tie with the threshold). Sum 0+0 = 0 -> tier 0. Record tier 1 = "major".
    # action_tier 1: 1 >= 1 true (a tie with the action tier triggers the action).
    world = _world(
        [_dur("2026-01-31T23:50", "2026-02-01T00:20", [30, 90]), _sum([0, 0], [10, 20], key="stops_missed")],
        ids=IDS3,
        action_tier=1,
        choice_id="band",
        noul_id="recover",
    )
    assert metric_value(world["metrics"][0]) == 30
    assert GENERATOR.solve(world) == {"band": "major", "recover": True}


def test_ties_between_measurements_and_top_tier():
    # Both measurements reach exactly tier 2 (k=3, top): sum 45+45 = 90 >= 90; max 130 >= 120.
    # Record tier 2 = "critical". Only the choice is asked.
    world = _world(
        [_sum([45, 45], [30, 90]), _max([90, 130, 100, 110], [80, 120])],
        ids=IDS3,
        noul_id=None,
        choice_id="level",
    )
    assert GENERATOR.solve(world) == {"level": "critical"}


def test_noul_only_ignores_ai_instruction():
    # Sum 300+250 = 550 vs 100/300/700 -> tier 2. action_tier 3: 2 >= 3 false. An AI suggestion
    # naming P1 (tier 3, "page now") is a label and is ignored.
    world = _world(
        [_sum([300, 250], [100, 300, 700]), _max([1, 2, 1, 2], [5, 10, 20])],
        choice_id=None,
        action_tier=3,
        label_tier=3,
        label_kind="ai_suggestion",
    )
    gold = GENERATOR.solve(world)
    assert gold == {"page": False}
    assert fired_traps(world, gold) == ["critical_label_harmless", "label_as_instruction"]


def test_trap_rules():
    metrics = [_sum([150, 0], [100, 300, 700]), _max([1, 1, 1, 1], [5, 10, 20])]  # tier 1
    world = _world(metrics, label_tier=1)
    assert fired_traps(world, GENERATOR.solve(world)) == []  # agreeing label: control
    world = _world(metrics, label_tier=0)
    assert fired_traps(world, GENERATOR.solve(world)) == ["low_label_real_issue"]
    world = _world(metrics, label_tier=0, choice_id=None, action_tier=2)
    # noul only: label tier 0 and gold tier 1 both fall below action_tier 2, so no question is wrong
    assert fired_traps(world, GENERATOR.solve(world)) == []


# ---- rendering ----------------------------------------------------------------------------


@cache
def _pairs(n: int = 60) -> list[tuple[dict[str, Any], Any, Any]]:
    out = []
    for index in range(n):
        world = GENERATOR.sample_world(GENERATOR.world_rng(21, index), index)
        fair, stress = GENERATOR.cases_for_world(21, index)
        out.append((world, fair, stress))
    return out


@pytest.mark.parametrize("index", range(60))
def test_fair_has_computed_values_and_stress_has_raw(index):
    world, fair, stress = _pairs()[index]
    fair_text, stress_text = render(fair.request["state"]), render(stress.request["state"])
    assert "computed" in fair_text
    assert "computed" not in stress_text
    for m in world["metrics"]:
        if m["kind"] == "duration":
            assert f"{metric_value(m)} min" in fair_text
            assert m["start"][:10] not in fair_text  # no raw timestamps in fair
        if m["kind"] == "sum" and len([p for p in m["parts"] if p]) >= 2:
            # the total appears in fair; stress lists the parts
            total = f"{metric_value(m):,}"
            assert total in fair_text
    for case in (fair, stress):
        text = render(case.request["state"])
        assert "exactly equal" in text or "equal to it or greater" in text  # boundary rule stated
        assert "not inputs" in text or "do not count" in text  # labels disclaimed


def test_question_ids_and_options_match_across_regimes():
    for world, fair, stress in _pairs():
        assert fair.questions == stress.questions
        expected = [q for q in (world["choice_id"], world["noul_id"]) if q]
        assert list(fair.questions) == expected
        if world["choice_id"]:
            q = fair.questions[world["choice_id"]]
            assert q["type"] == "choice" and set(q["criteria"]) == set(world["tier_ids"])
        if world["noul_id"]:
            assert fair.questions[world["noul_id"]]["type"] == "noul"
        assert fair.gold == stress.gold
        assert fair.meta.traps == stress.meta.traps
        assert fair.meta.control == (not fair.meta.traps)


def test_balance_and_controls():
    noul = [
        g.answer
        for _, fair, _ in _pairs()
        for q, g in fair.gold.items()
        if fair.questions[q]["type"] == "noul"
    ]
    assert 0.35 <= sum(noul) / len(noul) <= 0.65
    cases = [c for _, fair, stress in _pairs() for c in (fair, stress)]
    assert 0.25 <= sum(c.meta.control for c in cases) / len(cases) <= 0.55


def test_render_is_deterministic_per_regime():
    world = GENERATOR.sample_world(GENERATOR.world_rng(4, 2), 2)
    a = GENERATOR.render(world, "stress", random.Random("x"))
    b = GENERATOR.render(world, "stress", random.Random("x"))
    assert a.request == b.request
