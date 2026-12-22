"""G13 `quantifiers`: hand-worked gold fixtures and rendering checks (spec: specs/families/quantifiers.md)."""

from __future__ import annotations

import random
from functools import cache
from typing import Any

import pytest

from s1bench.gens import get_generator
from s1bench.gens.g13_quantifiers import _fired
from s1bench.tokens import render

GEN = get_generator("quantifiers")


def world(
    values: list[float], cmp: str, threshold: float, quant: str, k: int | None, **over: Any
) -> dict[str, Any]:
    """A cold-room world; fixtures set the values, the comparison and the quantifier."""
    base: dict[str, Any] = {
        "theme": "cold_room",
        "site": "Entrepôt Fleuve-Est",
        "items": [{"name": f"CR-{i + 1:02d}", "value": v} for i, v in enumerate(values)],
        "decimals": 1 if any(isinstance(v, float) for v in values) else 0,
        "threshold": threshold,
        "cmp": cmp,
        "quant": quant,
        "k": k,
        "ask_count": False,
        "count_options": None,
        "q_style": 0,
        "rule_style": 0,
    }
    base.update(over)
    return base


FIXTURES: list[tuple[str, dict[str, Any], dict[str, Any]]] = [
    (
        # > 40: 41, 45, 50 qualify; 40 is exactly at the threshold and does not (strict); 39 no.
        # c = 3, at least 3 -> true.
        "at_least_k_with_value_at_threshold",
        world([41, 40, 39, 45, 50], "gt", 40, "at_least", 3),
        {"rule": True},
    ),
    (
        # Same readings, c = 3; "more than 3" needs 4 -> false (count exactly at k).
        "more_than_k_count_equals_k",
        world([41, 40, 39, 45, 50], "gt", 40, "more_than", 3),
        {"rule": False},
    ),
    (
        # >= 40: both 40s qualify (non-strict), 39 and 38 do not -> c = 2; exactly 2 -> true.
        # Count options A:1 B:2 C:3 D:4 -> B.
        "exactly_k_with_two_values_at_threshold",
        world(
            [40, 40, 39, 38],
            "ge",
            40,
            "exactly",
            2,
            ask_count=True,
            count_options={"A": 1, "B": 2, "C": 3, "D": 4},
        ),
        {"rule": True, "count": "B"},
    ),
    (
        # Smallest world (n = 4): < 95: 95 is not below 95, 96/100/97 are above -> c = 0;
        # "none" -> true. Count options P:0 .. S:3 -> P (gold sorts first here).
        "none_smallest_world_zero_count",
        world(
            [95, 96, 100, 97],
            "lt",
            95,
            "none",
            None,
            ask_count=True,
            count_options={"Q": 1, "P": 0, "S": 3, "R": 2},
        ),
        {"rule": True, "count": "P"},
    ),
    (
        # <= 95: 95 (equal, non-strict), 94, 90, 80 all qualify -> c = 4 = n; "not all" -> false.
        "not_all_when_every_item_qualifies",
        world([95, 94, 90, 80], "le", 95, "not_all", None),
        {"rule": False},
    ),
    (
        # >= -15.0: -15.0 (equal) yes, -14.9 yes, -3.2 yes, -15.1 no -> c = 3 < 4; "all" -> false.
        "all_with_one_decimal_values",
        world([-15.0, -14.9, -3.2, -15.1], "ge", -15.0, "all", None),
        {"rule": False},
    ),
    (
        # > 10.5: 10.5 no (equal), 10.6 yes, 9.0 no, 11.0 yes -> c = 2; fewer than 2 -> false.
        "fewer_than_k_count_equals_k",
        world([10.5, 10.6, 9.0, 11.0], "gt", 10.5, "fewer_than", 2),
        {"rule": False},
    ),
    (
        # Same readings, c = 2; at most 2 -> true (tie with k counts).
        "at_most_k_count_equals_k",
        world([10.5, 10.6, 9.0, 11.0], "gt", 10.5, "at_most", 2),
        {"rule": True},
    ),
    (
        # > 7: every value is exactly 7 -> c = 0; "any" -> false. Count options V..Y = 0..3 -> V.
        "any_when_all_values_sit_at_threshold",
        world(
            [7, 7, 7, 7],
            "gt",
            7,
            "any",
            None,
            ask_count=True,
            count_options={"W": 1, "X": 2, "V": 0, "Y": 3},
        ),
        {"rule": False, "count": "V"},
    ),
]


@pytest.mark.parametrize(("name", "w", "expected"), FIXTURES, ids=[f[0] for f in FIXTURES])
def test_fixture_gold(name, w, expected):
    assert GEN.solve(w) == expected


def test_trap_detection_on_fixtures():
    # more_than 3 with c == 3: an "at least" reader says true -> fires (and in stress, flipping
    # > to >= makes c = 4, which is also more than 3 -> value_equals_threshold fires too).
    w = world([41, 40, 39, 45, 50], "gt", 40, "more_than", 3)
    assert _fired(w, "fair") == ["more_than_vs_at_least"]
    assert _fired(w, "stress") == ["more_than_vs_at_least", "value_equals_threshold"]
    # not_all with c == n: a "none" reader also says false -> no quantifier trap; flipping <= to <
    # drops 95 -> c = 3 < 4 -> rule becomes true -> value_equals_threshold in stress only.
    w = world([95, 94, 90, 80], "le", 95, "not_all", None)
    assert _fired(w, "fair") == []
    assert _fired(w, "stress") == ["value_equals_threshold"]
    # exactly 2 with c = 4: an "at least 2" reader says true -> fires.
    w = world([50, 51, 52, 53], "gt", 40, "exactly", 2)
    assert _fired(w, "fair") == ["exactly_k_off_by_one"]
    # none with 0 < c < n: a "not all" reader says true -> fires.
    w = world([90, 96, 100, 97], "lt", 95, "none", None)
    assert _fired(w, "stress") == ["none_vs_not_all"]


# ---- rendering ----------------------------------------------------------------------------


@cache
def _pairs(n: int = 60) -> list[tuple[dict[str, Any], Any, Any]]:
    out = []
    for index in range(n):
        w = GEN.sample_world(GEN.world_rng(21, index), index)
        fair, stress = GEN.cases_for_world(21, index)
        out.append((w, fair, stress))
    return out


@pytest.mark.parametrize("index", range(60))
def test_fair_has_per_item_comparisons_and_stress_does_not(index):
    w, fair, stress = _pairs()[index]
    fair_text, stress_text = render(fair.request["state"]), render(stress.request["state"])
    unit = {
        "cold_room": " °C",
        "turbidity": " NTU",
        "late_stops": " min",
        "tires": " psi",
        "latency": " ms",
        "scanners": "%",
        "vibration": " mm/s",
        "noise": " dBA",
    }[w["theme"]]
    t = f"{w['threshold']:.{w['decimals']}f}{unit}"
    for item in w["items"]:
        assert item["name"] in fair_text
        assert item["name"] in stress_text or item["name"].replace(" ", "_") in stress_text  # log names
        if item["value"] == w["threshold"]:
            assert f"equal to {t}:" in fair_text
        else:
            v = f"{item['value']:.{w['decimals']}f}{unit}"
            assert f"{v} " in fair_text and f"{t} is " in fair_text
    assert " is true:" not in stress_text and " is false:" not in stress_text
    assert "equal to " not in stress_text and "meets_condition" not in stress_text
    # the boundary convention is stated in both regimes
    for text in (fair_text, stress_text):
        assert f"exactly {t}" in text
    # the qualifying count is never given in fair
    assert "qualify" not in fair_text


def test_question_ids_and_options_match_across_regimes():
    for w, fair, stress in _pairs():
        assert fair.questions == stress.questions
        assert set(fair.questions) == ({"rule", "count"} if w["ask_count"] else {"rule"})
        assert fair.questions["rule"]["type"] == "noul"
        if w["ask_count"]:
            assert sorted(fair.questions["count"]["criteria"]) == sorted(w["count_options"])
        assert fair.meta.control == (not fair.meta.traps)
        assert stress.meta.control == (not stress.meta.traps)
        assert "value_equals_threshold" not in fair.meta.traps


def test_count_gold_does_not_always_sort_first():
    ranks = set()
    for _, fair, _ in _pairs():
        if "count" in fair.questions:
            order = sorted(fair.questions["count"]["criteria"])
            ranks.add(order.index(fair.gold["count"].answer))
    assert len(ranks) >= 3


def test_world_invariants():
    for index in range(200):
        w = GEN.sample_world(GEN.world_rng(5, index), index)
        n = len(w["items"])
        assert 4 <= n <= 15
        assert len({item["name"] for item in w["items"]}) == n
        if w["k"] is not None:
            assert 1 <= w["k"] <= n - 1
        if w["ask_count"]:
            counts = sorted(w["count_options"].values())
            assert counts == list(range(counts[0], counts[0] + len(counts))) and counts[-1] <= n


def test_render_is_deterministic_per_regime():
    w = GEN.sample_world(GEN.world_rng(4, 2), 2)
    a = GEN.render(w, "stress", random.Random("x"))
    b = GEN.render(w, "stress", random.Random("x"))
    assert a.request == b.request
