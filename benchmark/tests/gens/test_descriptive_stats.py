"""G47 `descriptive_stats`: hand-worked gold fixtures and rendering checks (spec: specs/families/descriptive_stats.md)."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from s1bench.gens import get_generator
from s1bench.gens.g47_descriptive_stats import fired_traps
from tests.gens._fresh_checks import generated_pairs_are_consistent, render_both

GEN = get_generator("descriptive_stats")


def world(
    values: list[int],
    ask: list[str],
    check: dict[str, Any] | None = None,
    options: dict[str, str] | None = None,
) -> dict[str, Any]:
    return {
        "site": "Matane",
        "topic": "delivery times",
        "unit": "min",
        "values": values,
        "ask": ask,
        "check": check,
        "median_options": options,
    }


FIXTURES: list[tuple[str, dict[str, Any], dict[str, Any]]] = [
    (
        # Sorted 3, 3, 5, 7, 9: median 5 (the middle of the list as recorded is 9). Mean 27 / 5 = 5.4 > 5.
        "odd_count",
        world(
            [7, 3, 9, 3, 5],
            ["median", "check"],
            {"kind": "mean_gt_median"},
            {"A": "9", "B": "5", "C": "5.4", "D": "3"},
        ),
        {"median": "B", "check": True},
    ),
    (
        # Sorted 2, 4, 8, 10: median (4 + 8) / 2 = 6; mean 24 / 4 = 6, which is not greater.
        "even_count_mean_equals_median",
        world(
            [4, 10, 2, 8],
            ["median", "check"],
            {"kind": "mean_gt_median"},
            {"A": "4", "B": "8", "C": "6", "D": "7"},
        ),
        {"median": "C", "check": False},
    ),
    # Sorted 1, 2, 3, 4: median 2.5.
    ("half_median", world([4, 1, 3, 2], ["median"], None, {"A": "2", "B": "3", "C": "2.5"}), {"median": "C"}),
    (
        "median_at_least_is_inclusive",
        world([4, 10, 2, 8], ["check"], {"kind": "median_at_least", "value": 6}),
        {"check": True},
    ),
    (
        "median_below_the_value",
        world([4, 10, 2, 8], ["check"], {"kind": "median_at_least", "value": 7}),
        {"check": False},
    ),
    # Median 3: 6 is exactly twice the median, not more.
    (
        "exactly_the_multiple_is_not_more",
        world([1, 6, 3, 2, 4], ["check"], {"kind": "exceeds_multiple", "factor": 2}),
        {"check": False},
    ),
    (
        "above_the_multiple",
        world([1, 7, 3, 2, 4], ["check"], {"kind": "exceeds_multiple", "factor": 2}),
        {"check": True},
    ),
]


@pytest.mark.parametrize(("name", "w", "expected"), FIXTURES, ids=[f[0] for f in FIXTURES])
def test_fixture_gold(name, w, expected):
    assert GEN.solve(copy.deepcopy(w)) == expected
    render_both(GEN, w, expected)


def test_fixture_traps():
    by_name = {name: w for name, w, _ in FIXTURES}
    assert "middle_of_unsorted" in fired_traps(by_name["odd_count"], "stress")
    assert "middle_of_unsorted" not in fired_traps(by_name["odd_count"], "fair")
    assert "even_count_lower_middle" in fired_traps(by_name["even_count_mean_equals_median"], "fair")


def test_generated_options_hold_the_median_once():
    for index in range(120):
        w = GEN.sample_world(GEN.world_rng(37, index), index)
        if w["median_options"]:
            values = list(w["median_options"].values())
            assert len(set(values)) == len(values)


def test_generated_pairs():
    generated_pairs_are_consistent(GEN)
