"""G30 `league_table`: hand-worked gold fixtures and rendering checks (spec: specs/families/league_table.md)."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from s1bench.gens import get_generator
from s1bench.gens.g30_league_table import fired_traps
from tests.gens._fresh_checks import generated_pairs_are_consistent, render_both

GEN = get_generator("league_table")
TEAMS = ["aigles", "bisons", "castors", "lynx"]


def world(
    win: int, results: list[tuple[str, int, int, str]], ask: list[str], pair: list[str] | None
) -> dict[str, Any]:
    return {
        "league": "Rimouski futsal league",
        "teams": list(TEAMS),
        "points": {"win": win, "draw": 1},
        "matches": [{"home": h, "away": a, "home_goals": hg, "away_goals": ag} for h, hg, ag, a in results],
        "ask": ask,
        "pair": pair,
        "style": 0,
    }


RESULTS = [
    ("aigles", 2, 0, "bisons"),
    ("castors", 1, 1, "lynx"),
    ("aigles", 0, 1, "castors"),
    ("bisons", 3, 3, "lynx"),
    ("castors", 0, 1, "bisons"),
]

FIXTURES: list[tuple[str, dict[str, Any], dict[str, Any]]] = [
    (
        # 3 points a win. Aigles: W, L -> 3 pts, 2-1 (GD +1). Bisons: L, D, W -> 4 pts, 4-5 (GD -1).
        # Castors: D, W, L -> 4 pts, 2-2 (GD 0). Lynx: D, D -> 2 pts, 4-4. Castors and Bisons are level on
        # 4 points; goal difference 0 beats -1, although Bisons scored more. Bisons are not above Castors.
        "goal_difference_before_goals_scored",
        world(3, RESULTS, ["top", "ahead"], ["bisons", "castors"]),
        {"top": "castors", "ahead": False},
    ),
    (
        # 2 points a win: Aigles 2 pts (GD +1), Bisons 3 (GD -1), Castors 3 (GD 0), Lynx 2 (GD 0).
        # Castors first. Aigles and Lynx are level on 2; GD +1 beats 0, so Aigles are above Lynx.
        "two_points_for_a_win",
        world(2, RESULTS, ["top", "ahead"], ["aigles", "lynx"]),
        {"top": "castors", "ahead": True},
    ),
    (
        # Two draws only: Aigles and Bisons have 1 pt, GD 0, 1 goal; Castors and Lynx 1 pt, GD 0, 0 goals.
        # Goals scored puts Aigles and Bisons ahead; alphabetical order puts Aigles first.
        "alphabetical_last_resort",
        world(
            3, [("bisons", 1, 1, "aigles"), ("lynx", 0, 0, "castors")], ["top", "ahead"], ["lynx", "castors"]
        ),
        {"top": "aigles", "ahead": False},
    ),
]


@pytest.mark.parametrize(("name", "w", "expected"), FIXTURES, ids=[f[0] for f in FIXTURES])
def test_fixture_gold(name, w, expected):
    assert GEN.solve(copy.deepcopy(w)) == expected
    render_both(GEN, w, expected)


def test_fixture_traps():
    by_name = {name: w for name, w, _ in FIXTURES}
    assert fired_traps(by_name["goal_difference_before_goals_scored"], "fair") == [
        "goals_scored_before_difference"
    ]
    # with 3 points assumed, Bisons and Castors are still 4-4 but Aigles (3) overtake Lynx either way: no flip
    assert "three_points_assumed" not in fired_traps(by_name["two_points_for_a_win"], "fair")


def test_generated_pairs():
    generated_pairs_are_consistent(GEN)
