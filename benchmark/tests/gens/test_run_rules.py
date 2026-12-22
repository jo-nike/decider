"""G40 `run_rules`: hand-worked gold fixtures and rendering checks (spec: specs/families/run_rules.md)."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from s1bench.gens import get_generator
from s1bench.gens.g40_run_rules import fired_traps, first_fire, longest_above
from tests.gens._fresh_checks import generated_pairs_are_consistent, render_both

GEN = get_generator("run_rules")
READINGS = [5, 6, 7, 7, 8, 9, 4, 6, 6, 6, 7]


def world(
    rule: dict[str, Any],
    ask: list[str],
    options: dict[str, int | None] | None = None,
    readings: list[int] | None = None,
) -> dict[str, Any]:
    return {
        "site": "Alma",
        "metric": "fill weight",
        "unit": "g",
        "centre": 5,
        "limit": 7,
        "readings": list(readings or READINGS),
        "rule": rule,
        "ask": ask,
        "first_options": options,
    }


FIXTURES: list[tuple[str, dict[str, Any], dict[str, Any]]] = [
    (
        # Above 5: readings 2-6 (6, 7, 7, 8, 9); reading 1 equals the centre. Four in a row is completed
        # by reading 5.
        "above_centre_run_of_four",
        world({"kind": "above_centre_run", "k": 4}, ["alarm", "first"], {"A": 4, "B": 5, "C": 6, "D": None}),
        {"alarm": True, "first": "B"},
    ),
    (
        # 5, 6, 7 rise strictly: a rising run of 3 is completed by reading 3.
        "rising_run_of_three",
        world({"kind": "rising_run", "k": 3}, ["alarm", "first"], {"A": 3, "B": 4, "C": 6, "D": None}),
        {"alarm": True, "first": "A"},
    ),
    (
        # A rising run of 4 never happens: 5, 6, 7 is followed by another 7 (equal is not higher), and
        # 7, 8, 9 is only three readings.
        "rising_run_broken_by_an_equal_reading",
        world({"kind": "rising_run", "k": 4}, ["alarm", "first"], {"A": 4, "B": 6, "C": None, "D": 5}),
        {"alarm": False, "first": "C"},
    ),
    (
        # Above the limit 7: readings 5 and 6 only (the 7s are at the limit). Window 4-6 holds two of them.
        "two_of_three_above_limit",
        world({"kind": "m_of_w", "m": 2, "w": 3}, ["alarm", "first"], {"A": 5, "B": 6, "C": 4, "D": None}),
        {"alarm": True, "first": "B"},
    ),
    (
        # Longest run above the centre: readings 2-6, five readings -> level 2 (4 or 5).
        "longest_run_band",
        world({"kind": "m_of_w", "m": 3, "w": 4}, ["alarm", "streak"]),
        {"alarm": False, "streak": 2},
    ),
    (
        # Readings at the centre never count: longest run 1 -> level 0.
        "values_at_the_centre_do_not_count",
        world(
            {"kind": "above_centre_run", "k": 3},
            ["alarm", "streak"],
            readings=[5, 5, 6, 5, 5, 7, 5, 4, 5, 6, 5, 5],
        ),
        {"alarm": False, "streak": 0},
    ),
]


@pytest.mark.parametrize(("name", "w", "expected"), FIXTURES, ids=[f[0] for f in FIXTURES])
def test_fixture_gold(name, w, expected):
    assert GEN.solve(copy.deepcopy(w)) == expected
    render_both(GEN, w, expected)


def test_helpers_and_traps():
    by_name = {name: w for name, w, _ in FIXTURES}
    assert longest_above(by_name["longest_run_band"]) == 5
    assert first_fire(by_name["two_of_three_above_limit"]) == 6
    # counting equal as above: 7, 7, 8 are "above the limit" -> window 3-5 already holds two (fires at 4)
    assert "equal_counts" in fired_traps(by_name["two_of_three_above_limit"], "stress")
    assert "equal_counts" not in fired_traps(by_name["two_of_three_above_limit"], "fair")
    # reading "run of 3" as three increases needs 4 readings: 5, 6, 7, 7 fails, so it fires later or never
    assert "rising_needs_k_increases" in fired_traps(by_name["rising_run_of_three"], "fair")


def test_generated_pairs():
    generated_pairs_are_consistent(GEN)
