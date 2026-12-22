"""G42 `board_state`: hand-worked gold fixtures and rendering checks (spec: specs/families/board_state.md)."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from s1bench.gens import get_generator
from s1bench.gens.g42_board_state import fired_traps
from tests.gens._fresh_checks import generated_pairs_are_consistent, render_both

GEN = get_generator("board_state")


def world(
    size: int, k: int, x: list[str], o: list[str], ask: list[str], mover: str | None = None
) -> dict[str, Any]:
    return {
        "game": "a schoolyard chalk grid",
        "size": size,
        "k": k,
        "x": x,
        "o": o,
        "ask": ask,
        "mover": mover,
    }


FIXTURES: list[tuple[str, dict[str, Any], dict[str, Any]]] = [
    # A1, B2, C3 run down a diagonal: X has a line of 3.
    ("diagonal_line", world(5, 3, ["A1", "B2", "C3"], ["A5", "B5"], ["line"]), {"line": "x_player"}),
    # C1, B2, A3 run along the other diagonal.
    ("anti_diagonal_line", world(5, 3, ["E5", "D5"], ["C1", "B2", "A3"], ["line"]), {"line": "o_player"}),
    # C1, C2, C3 share column C.
    ("column_line", world(5, 3, ["C1", "C2", "C3", "E5"], ["A1"], ["line"]), {"line": "x_player"}),
    (
        # A1, B1, D1: three X marks in row 1 with a gap at C1 -> no line; placing X on C1 completes
        # A1-B1-C1. O has a single mark and cannot make three with one move.
        "gap_is_not_a_line_but_one_move_completes_it",
        world(5, 3, ["A1", "B1", "D1"], ["E5"], ["line", "move"], "x"),
        {"line": "neither", "move": True},
    ),
    ("single_mark_cannot_complete", world(5, 3, ["A1", "B1", "D1"], ["E5"], ["move"], "o"), {"move": False}),
    # k = 4: three in a row is not a line; the fourth cell D1 is free.
    (
        "one_short_of_four",
        world(6, 4, ["A1", "B1", "C1"], ["F6", "E6"], ["line", "move"], "x"),
        {"line": "neither", "move": True},
    ),
    # Both ends of the X run are taken by O or the edge: no single move completes four.
    (
        "blocked_run_cannot_be_completed",
        world(6, 4, ["A1", "B1", "C1"], ["D1", "F6"], ["move"], "x"),
        {"move": False},
    ),
]


@pytest.mark.parametrize(("name", "w", "expected"), FIXTURES, ids=[f[0] for f in FIXTURES])
def test_fixture_gold(name, w, expected):
    assert GEN.solve(copy.deepcopy(w)) == expected
    render_both(GEN, w, expected)


def test_fixture_traps():
    by_name = {name: w for name, w, _ in FIXTURES}
    assert fired_traps(by_name["diagonal_line"], "fair") == ["diagonals_missed"]
    assert "gap_counts_as_line" in fired_traps(
        by_name["gap_is_not_a_line_but_one_move_completes_it"], "stress"
    )
    assert "one_short_counts" in fired_traps(by_name["one_short_of_four"], "fair")


def test_generated_boards_never_give_both_players_a_line():
    from s1bench.gens.g42_board_state import has_line, parse_cell

    for index in range(150):
        w = GEN.sample_world(GEN.world_rng(19, index), index)
        lines = [has_line({parse_cell(c) for c in w[p]}, w["size"], w["k"]) for p in ("x", "o")]
        assert not all(lines)
        assert not set(w["x"]) & set(w["o"])
        if w["mover"]:
            assert not lines["xo".index(w["mover"])]


def test_generated_pairs():
    generated_pairs_are_consistent(GEN)
