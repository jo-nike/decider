"""Independent solver for the `board_state` family, written from specs/families/board_state.md only."""

from __future__ import annotations

_DIRECTIONS = ((1, 0), (0, 1), (1, 1), (1, -1))


def _cell(name: str) -> tuple[int, int]:
    """`"C4"` -> (column, row), both 0-based; column A is leftmost, row 1 is the top row."""
    return ord(name[0]) - ord("A"), int(name[1:]) - 1


def _has_line(marks: set[tuple[int, int]], k: int) -> bool:
    return any(
        all((c + dc * step, r + dr * step) in marks for step in range(k))
        for c, r in marks
        for dc, dr in _DIRECTIONS
    )


def solve(world: dict) -> dict:
    size, k = world["size"], world["k"]
    marks = {"x": {_cell(c) for c in world["x"]}, "o": {_cell(c) for c in world["o"]}}
    out: dict = {}
    for qid in world["ask"]:
        if qid == "line":
            x_line, o_line = _has_line(marks["x"], k), _has_line(marks["o"], k)
            assert not (x_line and o_line), "both players have a line"
            out["line"] = "x_player" if x_line else "o_player" if o_line else "neither"
        elif qid == "move":
            own = marks[world["mover"]]
            taken = marks["x"] | marks["o"]
            out["move"] = any(
                _has_line(own | {(c, r)}, k) for c in range(size) for r in range(size) if (c, r) not in taken
            )
        else:
            raise ValueError(f"unknown question {qid!r}")
    return out
