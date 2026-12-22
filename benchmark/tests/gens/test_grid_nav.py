"""G34 `grid_nav`: hand-worked gold fixtures and rendering checks (spec: specs/families/grid_nav.md)."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from s1bench.gens import get_generator
from s1bench.gens.g34_grid_nav import fired_traps, run
from tests.gens._fresh_checks import generated_pairs_are_consistent, render_both

GEN = get_generator("grid_nav")


def world(
    start: str,
    facing: str,
    blocked: list[str],
    program: str,
    ask: list[str],
    probe: str | None = None,
    options: dict[str, str] | None = None,
) -> dict[str, Any]:
    commands = [{"op": "F", "n": int(c[1:])} if c[0] == "F" else {"op": c} for c in program.split()]
    return {
        "robot": "cart R-12",
        "site": "the test yard",
        "cols": 5,
        "rows": 5,
        "start": start,
        "facing": facing,
        "blocked": blocked,
        "commands": commands,
        "ask": ask,
        "probe": probe,
        "cell_options": options,
    }


FIXTURES: list[tuple[str, dict[str, Any], dict[str, Any]]] = [
    (
        # B2 facing north, B4 blocked. F3: B3, then B4 is blocked -> stops at B3. R -> east. F2: C3, D3.
        # L -> north. F1: D4. Ends in D4 facing north; it passed through C3.
        "blocked_cell_stops_the_move",
        world(
            "B2",
            "north",
            ["B4"],
            "F3 R F2 L F1",
            ["cell", "visit"],
            "C3",
            {"A": "D4", "B": "D5", "C": "B3", "D": "E4"},
        ),
        {"cell": "A", "visit": True},
    ),
    (
        # Same run: the robot never enters the blocked cell B4; final heading north.
        "blocked_cell_is_never_visited",
        world("B2", "north", ["B4"], "F3 R F2 L F1", ["facing", "visit"], "B4"),
        {"facing": "north", "visit": False},
    ),
    (
        # A1 facing west: F2 would leave the grid -> stays. L from west -> south. F1 would leave -> stays.
        "grid_edge_stops_the_move",
        world(
            "A1",
            "west",
            [],
            "F2 L F1",
            ["cell", "facing"],
            None,
            {"A": "A2", "B": "B1", "C": "A1", "D": "C1"},
        ),
        {"cell": "C", "facing": "south"},
    ),
    (
        # Four right turns come back to the start heading; R from north is east, then south, west, north.
        "turns_cycle",
        world(
            "C3",
            "north",
            [],
            "R R R F1 R",
            ["cell", "facing"],
            None,
            {"A": "B3", "B": "C3", "C": "D3", "D": "C4"},
        ),
        {"cell": "A", "facing": "north"},
    ),
]


@pytest.mark.parametrize(("name", "w", "expected"), FIXTURES, ids=[f[0] for f in FIXTURES])
def test_fixture_gold(name, w, expected):
    assert GEN.solve(copy.deepcopy(w)) == expected
    render_both(GEN, w, expected)


def test_path_and_traps():
    w = FIXTURES[0][1]
    assert run(w) == (["B2", "B3", "C3", "D3", "D4"], "north")
    # ignoring the obstacle: B5, then east to D5, then north is off the grid -> D5 (option B)
    assert run(w, "obstacles_ignored")[0][-1] == "D5"
    # all-or-nothing: F3 cannot complete, so the robot stays in B2 for that command
    assert run(w, "all_or_nothing_move")[0][:2] == ["B2", "C2"]
    assert fired_traps(w, "fair") == ["obstacles_ignored", "all_or_nothing_move"]
    assert "turns_mirrored" in fired_traps(w, "stress")


def test_generated_pairs():
    generated_pairs_are_consistent(GEN)
