"""G17 `score_ladder`: hand-worked gold fixtures and rendering checks (spec: specs/families/score_ladder.md)."""

from __future__ import annotations

import copy
import itertools
import random
from typing import Any

import pytest

from s1bench.canon import dumps_compact
from s1bench.gens import get_generator
from s1bench.gens.g17_score_ladder import _fact_text, _fired, _magnitude

GEN = get_generator("score_ladder")
QIDS = {"rating", "grade", "band", "tier"}


def world(kind: str, readings: dict[str, Any], **over: Any) -> dict[str, Any]:
    """A 3-level, upper-inclusive, normal-direction world; fixtures override what matters."""
    contexts: dict[str, dict[str, Any]] = {
        "minutes_out": {
            "company": "Transports Boréal",
            "place": "Rimouski",
            "asset": "reefer trailer R-412",
            "range": "2-8 °C",
            "date": "2026-07-14",
            "rubric": "cold-chain excursion rubric",
        },
        "over_budget": {
            "company": "Fret Nordet",
            "place": "Granby",
            "budget_name": "fleet maintenance budget",
            "period": "Q3",
            "rubric": "budget overrun rubric",
        },
        "pct_delayed": {
            "company": "Colis Rive-Nord",
            "date": "2026-05-04",
            "rubric": "on-time service rubric",
        },
        "days_overdue": {
            "vendor": "Linéaire Express",
            "client": "Fret Nordet",
            "invoice": "INV-40417",
            "item": "dock rental",
            "rubric": "accounts receivable aging rubric",
        },
    }
    base: dict[str, Any] = {
        "ladder": "0badcafe",
        "rung": 0,
        "kind": kind,
        "levels": 3,
        "thresholds": [10, 30],
        "boundary": "upper",
        "reversed": False,
        "readings": readings,
        "qid": "rating",
        "context": {**contexts[kind], "levels_word": "three"},
        "style": {"fair": "prose", "stress": "log", "template": 0},
    }
    base.update(over)
    return base


EXC_30 = {
    "excursions": [
        {"start": "03:10", "value": 600, "unit": "s"},
        {"start": "05:40", "value": 0.25, "unit": "h"},
        {"start": "09:05", "value": 5, "unit": "min"},
    ]
}

FIXTURES: list[tuple[str, dict[str, Any], dict[str, Any]]] = [
    (
        # Smallest case, magnitude exactly 0: no excursions -> m = 0; thresholds [10, 30] upper:
        # 0 > 10? no -> s = 0 -> level 0.
        "no_excursion_zero",
        world("minutes_out", {"excursions": []}),
        {"rating": 0},
    ),
    (
        # Same zero magnitude on a reversed 3-level rubric: s = 0 -> level 3 - 1 - 0 = 2.
        "zero_reversed",
        world("minutes_out", {"excursions": []}, reversed=True),
        {"rating": 2},
    ),
    (
        # Mixed units, magnitude on a threshold (upper): 600 s = 10 min, 0.25 h = 15 min, 5 min ->
        # m = 30. 30 > 10 yes, 30 > 30 no -> s = 1 -> level 1 (30 stays in the lower band).
        "units_on_threshold_upper",
        world("minutes_out", copy.deepcopy(EXC_30)),
        {"rating": 1},
    ),
    (
        # The same m = 30 under the lower convention: 30 >= 10, 30 >= 30 -> s = 2 -> level 2.
        "units_on_threshold_lower",
        world("minutes_out", copy.deepcopy(EXC_30), boundary="lower"),
        {"rating": 2},
    ),
    (
        # Hours plus minutes: 1.5 h = 90 min + 45 min = 135; 5 levels, thresholds [20, 40, 60, 80]
        # upper: all four passed -> s = 4 -> level 4.
        "hours_top_band",
        world(
            "minutes_out",
            {
                "excursions": [
                    {"start": "11:00", "value": 1.5, "unit": "h"},
                    {"start": "15:30", "value": 45, "unit": "min"},
                ]
            },
            levels=5,
            thresholds=[20, 40, 60, 80],
            qid="tier",
        ),
        {"tier": 4},
    ),
    (
        # Percent exactly on a threshold: delayed 12 + 13 = 25 of 300 + 200 = 500 -> 5% exactly.
        # 5 levels [5, 7.5, 12.5, 17.5] lower: 5 >= 5 -> s = 1; reversed -> level 4 - 1 = 3.
        "pct_exact_threshold_reversed",
        world(
            "pct_delayed",
            {
                "depots": [
                    {"name": "Lévis", "shipped": 300, "delayed": 12},
                    {"name": "Magog", "shipped": 200, "delayed": 13},
                ]
            },
            levels=5,
            thresholds=[5, 7.5, 12.5, 17.5],
            boundary="lower",
            reversed=True,
            qid="grade",
        ),
        {"grade": 3},
    ),
    (
        # Non-terminating percent, no rounding: 22 of 300 = 7.333...%, below 7.5 -> under the
        # upper convention 7.33 > 5 only -> s = 1 -> level 1.
        "pct_repeating_below",
        world(
            "pct_delayed",
            {
                "depots": [
                    {"name": "Alma", "shipped": 150, "delayed": 11},
                    {"name": "Gaspé", "shipped": 150, "delayed": 11},
                ]
            },
            levels=5,
            thresholds=[5, 7.5, 12.5, 17.5],
        ),
        {"rating": 1},
    ),
    (
        # Thousands: 12.5 k$ = 12,500 + 7,100 + 650 = 20,250 against a 20,000 budget -> m = 250.
        # Thresholds [250, 500] upper: 250 > 250 no -> s = 0; reversed -> level 2.
        "kusd_on_threshold_reversed",
        world(
            "over_budget",
            {
                "budget": 20000,
                "lines": [
                    {"label": "parts", "value": 12.5, "unit": "k$"},
                    {"label": "labour", "value": 7100, "unit": "$"},
                    {"label": "towing", "value": 650, "unit": "$"},
                ],
            },
            thresholds=[250, 500],
            reversed=True,
        ),
        {"rating": 2},
    ),
    (
        # Weeks: issued 2026-02-20 + 2 weeks = due 2026-03-06; paid 2026-03-20 -> m = 14.
        # 10 levels [7, 14, 21, 28, 35, 42, 56, 70, 91] lower: 14 >= 7, 14 >= 14 -> s = 2 -> level 2.
        "weeks_terms_ten_levels",
        world(
            "days_overdue",
            {"issued": "2026-02-20", "terms": 2, "terms_unit": "weeks", "closed": "2026-03-20"},
            levels=10,
            thresholds=[7, 14, 21, 28, 35, 42, 56, 70, 91],
            boundary="lower",
            qid="band",
        ),
        {"band": 2},
    ),
    (
        # Paid on the due date: 2026-11-25 + 30 days = 2026-12-25 = payment date -> m = 0.
        # 5 levels [5, 10, 20, 40] lower: 0 >= 5 no -> s = 0; reversed -> level 4.
        "paid_on_due_date_reversed",
        world(
            "days_overdue",
            {"issued": "2026-11-25", "terms": 30, "terms_unit": "days", "closed": "2026-12-25"},
            levels=5,
            thresholds=[5, 10, 20, 40],
            boundary="lower",
            reversed=True,
        ),
        {"rating": 4},
    ),
]


@pytest.mark.parametrize(("name", "w", "expected"), FIXTURES, ids=[f[0] for f in FIXTURES])
def test_fixture_gold(name, w, expected):
    assert GEN.solve(copy.deepcopy(w)) == expected


@pytest.mark.parametrize(("name", "w", "expected"), FIXTURES, ids=[f[0] for f in FIXTURES])
def test_fixture_renders_both_regimes(name, w, expected):
    fair = GEN.render(w, "fair", random.Random(0))
    stress = GEN.render(w, "stress", random.Random(0))
    assert set(fair.request["questions"]) == set(expected)
    assert fair.request["questions"] == stress.request["questions"]
    (question,) = fair.request["questions"].values()
    assert question["type"] == "score" and len(question["criteria"]) == w["levels"]


def test_fixture_traps():
    by_name = {name: w for name, w, _ in FIXTURES}
    assert _fired(by_name["no_excursion_zero"], "stress") == []
    assert _fired(by_name["zero_reversed"], "fair") == ["reversed_rubric"]
    # 600 s + 0.25 h + 5 min read as minutes is 605.25 -> top band instead of level 1
    assert _fired(by_name["units_on_threshold_upper"], "fair") == ["threshold_boundary"]
    assert _fired(by_name["units_on_threshold_upper"], "stress") == ["threshold_boundary", "unit_conversion"]
    assert "threshold_boundary" in _fired(by_name["pct_exact_threshold_reversed"], "fair")
    assert "threshold_boundary" not in _fired(by_name["pct_repeating_below"], "fair")
    # 12.5 read as dollars puts spending far under budget: severity 0, the gold severity anyway
    assert "unit_conversion" not in _fired(by_name["kusd_on_threshold_reversed"], "stress")
    # 2 weeks read as 2 days makes it 26 days overdue -> severity 3, not 2
    assert "unit_conversion" in _fired(by_name["weeks_terms_ten_levels"], "stress")


def test_criteria_wording():
    w = FIXTURES[2][1]
    (question,) = GEN.render(w, "fair", random.Random(0)).request["questions"].values()
    assert question["criteria"] == [
        "0 to 10 minutes out of range",
        "more than 10 up to 30 minutes out of range",
        "more than 30 minutes out of range",
    ]
    lower = dict(w, boundary="lower", reversed=True)
    (question,) = GEN.render(lower, "fair", random.Random(0)).request["questions"].values()
    assert question["criteria"] == [
        "30 minutes or more out of range",
        "10 to under 30 minutes out of range",
        "under 10 minutes out of range",
    ]


def _text(state: Any) -> str:
    return state if isinstance(state, str) else dumps_compact(state)


def test_renderings_match_spec():
    controls = {"fair": 0, "stress": 0}
    n = 0
    for index in range(150):
        cases = GEN.cases_for_world(seed=21, index=index)
        w = cases[0].provenance.world
        assert w is not None
        fair, stress = cases
        assert fair.regime == "fair" and stress.regime == "stress"
        assert set(fair.questions) == {w["qid"]} and w["qid"] in QIDS
        assert fair.questions == stress.questions
        fair_text, stress_text = _text(fair.request["state"]), _text(stress.request["state"])
        assert _fact_text(w) in fair_text, fair.id
        assert "Precomputed" not in stress_text, stress.id
        # boundary and direction rules are stated in both regimes
        for text in (fair_text, stress_text):
            assert "belongs to the" in text and "The rubric lists levels from" in text
        for case in cases:
            controls[case.regime] += case.meta.control
            assert case.meta.control == (not case.meta.traps)
            assert f"ladder:{w['ladder']}" in case.meta.tags and f"rung:{w['rung']}" in case.meta.tags
            assert 1 <= case.meta.difficulty <= 5
        assert "unit_conversion" not in fair.meta.traps
        n += 1
    assert controls["fair"] / n >= 0.25 and controls["stress"] / n >= 0.25


def test_ladders_differ_only_in_magnitude():
    for ladder in range(40):
        worlds = [GEN.sample_world(GEN.world_rng(13, 5 * ladder + r), 5 * ladder + r) for r in range(5)]
        assert sorted(w["rung"] for w in worlds) == [0, 1, 2, 3, 4]
        shared = [{k: v for k, v in w.items() if k not in ("readings", "rung")} for w in worlds]
        assert all(s == shared[0] for s in shared)
        worlds.sort(key=lambda w: w["rung"])
        mags = [_magnitude(w) for w in worlds]
        assert all(a < b for a, b in itertools.pairwise(mags))
        golds = [GEN.solve(w)[w["qid"]] for w in worlds]
        assert golds == (sorted(golds, reverse=True) if worlds[0]["reversed"] else sorted(golds))


def test_rung_not_tied_to_index():
    rungs = [GEN.sample_world(GEN.world_rng(3, i), i)["rung"] for i in range(100)]
    assert rungs != [i % 5 for i in range(100)]
