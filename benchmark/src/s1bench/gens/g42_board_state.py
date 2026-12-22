"""G42 `board_state`: does a player have k in a row on a grid, or one move from it?

A world is a square board (5-7 cells a side) with X and O marks and a line length k (3 or 4). A
player has a line when k of their marks sit on adjacent cells in a straight row, column or
diagonal. The gold is who has a line (choice ``line``: x, o or neither; never both) and whether a
named player without a line can complete one by placing a single mark on an empty cell (noul
``move``). The full specification is ``specs/families/board_state.md``.

Fair renderings draw the board as a labelled grid; stress renderings list the marks as
coordinates in play order.
"""

from __future__ import annotations

import random
from typing import Any

from s1bench.gens._common import control_fields
from s1bench.gens.base import FamilySpec, Generator, Rendered, balanced_slot
from s1bench.schema import Answer, Format, Regime

TRAPS = ("diagonals_missed", "gap_counts_as_line", "one_short_counts")
LINE_IDS = {"x": "x_player", "o": "o_player", None: "neither"}
DIRECTIONS = ((1, 0), (0, 1), (1, 1), (1, -1))
GAMES = [
    "a Gomoku-style club game",
    "a magnetic travel board",
    "a schoolyard chalk grid",
    "a tiled puzzle table",
]


def cell_name(col: int, row: int) -> str:
    return f"{chr(ord('A') + col)}{row + 1}"


def parse_cell(name: str) -> tuple[int, int]:
    return ord(name[0]) - ord("A"), int(name[1:]) - 1


def has_line(marks: set[tuple[int, int]], size: int, k: int, mode: str = "") -> bool:
    """True when ``marks`` contain k adjacent cells in a straight line. ``mode``: naive readings."""
    need = k - 1 if mode == "one_short_counts" else k
    directions = DIRECTIONS[:2] if mode == "diagonals_missed" else DIRECTIONS
    for col, row in marks:  # every line or window that counts starts on one of the player's marks
        for dc, dr in directions:
            if mode == "gap_counts_as_line":
                window = [(col + dc * i, row + dr * i) for i in range(k + 1)]
                if (
                    all(0 <= c < size and 0 <= r < size for c, r in window)
                    and sum(w in marks for w in window) >= k
                ):
                    return True
            if all((col + dc * i, row + dr * i) in marks for i in range(need)):
                return True
    return False


def winner(world: dict[str, Any], mode: str = "") -> str | None:
    size, k = world["size"], world["k"]
    for player in ("x", "o"):
        if has_line({parse_cell(c) for c in world[player]}, size, k, mode):
            return player
    return None


def can_complete(world: dict[str, Any], player: str, mode: str = "") -> bool:
    size, k = world["size"], world["k"]
    mine = {parse_cell(c) for c in world[player]}
    taken = mine | {parse_cell(c) for c in world["o" if player == "x" else "x"]}
    return any(
        has_line(mine | {(c, r)}, size, k, mode)
        for c in range(size)
        for r in range(size)
        if (c, r) not in taken
    )


def _answers(world: dict[str, Any], mode: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    if "line" in world["ask"]:
        out["line"] = LINE_IDS[winner(world, mode)]
    if "move" in world["ask"]:
        out["move"] = can_complete(world, world["mover"], mode)
    return out


def fired_traps(world: dict[str, Any], regime: str) -> list[str]:
    truth = _answers(world)
    return [t for t in TRAPS if _answers(world, t) != truth]


def _rules(world: dict[str, Any]) -> str:
    size, k = world["size"], world["k"]
    return (
        f"The board is {size} by {size}. Columns are lettered A to {chr(ord('A') + size - 1)} from left to "
        f"right and rows are numbered 1 to {size} from top to bottom, so B3 is column B, row 3. "
        f"A player has a line when {k} of that player's marks occupy {k} cells in a row with no gap, "
        f"horizontally, vertically or along either diagonal; a longer unbroken run also counts. {k - 1} in a "
        "row is not a line, and marks separated by an empty or opposing cell do not form one. Judge the "
        "position as it stands: whether a player could complete a line with one more mark does not depend on "
        "whether the other player already has one."
    )


class BoardStateGenerator(Generator):
    spec = FamilySpec(
        code="G42",
        name="board_state",
        version=1,
        domain="reasoning",
        title="Board positions: k in a row, and one move from it",
        skills=("spatial_pattern", "adjacency", "one_step_lookahead"),
        default_count=250,
    )

    # ---------------------------------------------------------------- world

    def _draw(self, rng: random.Random, target: str | None) -> dict[str, Any]:
        size = rng.choice([5, 6, 6, 7])
        k = rng.choice([3, 4]) if size == 5 else 4
        marks: dict[tuple[int, int], str] = {}

        def segment(length: int) -> list[tuple[int, int]]:
            for _ in range(100):
                dc, dr = rng.choice(DIRECTIONS)
                col, row = rng.randrange(size), rng.randrange(size)
                cells = [(col + dc * i, row + dr * i) for i in range(length)]
                if all(0 <= c < size and 0 <= r < size for c, r in cells):
                    return cells
            return []

        if target:
            for cell in segment(k):
                marks[cell] = target
        for _ in range(rng.choice([1, 2, 2, 3])):  # near misses: a gap line or a run one short
            player = rng.choice("xo")
            cells = segment(k + 1) if rng.random() < 0.5 else segment(k - 1)
            if len(cells) == k + 1:
                cells.pop(rng.randrange(1, k))
            for cell in cells:
                marks.setdefault(cell, player)
        for _ in range(rng.randint(3, 8)):
            marks.setdefault((rng.randrange(size), rng.randrange(size)), rng.choice("xo"))
        order = list(marks.items())
        rng.shuffle(order)
        return {
            "game": rng.choice(GAMES),
            "size": size,
            "k": k,
            "x": [cell_name(*c) for c, p in order if p == "x"],
            "o": [cell_name(*c) for c, p in order if p == "o"],
        }

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        name = self.spec.name
        want_move = balanced_slot(name, index, 2, salt="truth") == 0
        ask = (["line"], ["move"], ["line", "move"], ["line", "move"])[
            balanced_slot(name, index, 4, salt="ask")
        ]
        rank = balanced_slot(name, index, 3, salt="line")
        target = next(p for p, oid in LINE_IDS.items() if sorted(LINE_IDS.values()).index(oid) == rank)
        want_trap = balanced_slot(name, index, 8, salt="trap") < 5
        for attempt in range(3000):
            world = self._draw(rng, target if "line" in ask else rng.choice(["x", "o", None, None]))
            if not world["x"] or not world["o"]:
                continue
            x_line = has_line({parse_cell(c) for c in world["x"]}, world["size"], world["k"])
            o_line = has_line({parse_cell(c) for c in world["o"]}, world["size"], world["k"])
            if x_line and o_line:
                continue
            if "line" in ask and winner(world) != target:
                continue
            world["ask"] = ask
            world["mover"] = None
            if "move" in ask:
                movers = [
                    p
                    for p, has in (("x", x_line), ("o", o_line))
                    if not has and can_complete(world, p) == want_move
                ]
                if not movers:
                    continue
                world["mover"] = rng.choice(movers)
            if attempt < 300 and want_trap != bool(fired_traps(world, "stress")):
                continue
            return world
        raise RuntimeError(f"{name}: no world for index {index}")

    # ---------------------------------------------------------------- gold

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        return _answers(world)

    def explain(self, world: dict[str, Any]) -> str | None:
        fired = fired_traps(world, "stress")
        text = f"k={world['k']}; line: {LINE_IDS[winner(world)]}"
        if world["mover"]:
            text += f"; {world['mover'].upper()} can complete a line in one move: {can_complete(world, world['mover'])}"
        return text + (f"; traps: {', '.join(fired)}" if fired else "")

    # ---------------------------------------------------------------- rendering

    def _questions(self, world: dict[str, Any]) -> dict[str, Any]:
        k = world["k"]
        questions: dict[str, Any] = {}
        if "line" in world["ask"]:
            questions["line"] = {
                "type": "choice",
                "instructions": f"Which player, if any, has a line of {k} on the board as it stands?",
                "criteria": {
                    "neither": f"Neither player has a line of {k}",
                    "o_player": f"O has a line of {k}",
                    "x_player": f"X has a line of {k}",
                },
            }
        if "move" in world["ask"]:
            mover = world["mover"].upper()
            questions["move"] = {
                "type": "noul",
                "instructions": f"Can {mover} complete a line of {k} by placing one {mover} on an empty cell?",
            }
        return questions

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        size, rules = world["size"], _rules(world)
        head = f"Position from {world['game']}."
        fmt: Format
        state: Any
        if regime == "fair":
            at = {parse_cell(c): "X" for c in world["x"]} | {parse_cell(c): "O" for c in world["o"]}
            header = "  " + " ".join(chr(ord("A") + c) for c in range(size))
            rows = [f"{r + 1} " + " ".join(at.get((c, r), ".") for c in range(size)) for r in range(size)]
            grid = "\n".join([header, *rows])
            fmt = rng.choice(["mixed", "json"])
            if fmt == "json":
                state = {
                    "position": head,
                    "rules": rules,
                    "legend": "rows listed top to bottom; each row lists columns A onwards; '.' is an empty cell",
                    "board_rows": {
                        f"row_{r + 1}": " ".join(at.get((c, r), ".") for c in range(size))
                        for r in range(size)
                    },
                }
            else:
                state = f"{head} {rules} A dot is an empty cell.\n\n{grid}"
        else:
            moves = [("X", c) for c in world["x"]] + [("O", c) for c in world["o"]]
            fmt = rng.choice(["prose", "json", "log"])
            if fmt == "json":
                state = {
                    "position": head,
                    "rules": rules,
                    "marks": {"X": world["x"], "O": world["o"]},
                    "all_other_cells": "empty",
                }
            elif fmt == "log":
                rng.shuffle(moves)
                state = "\n".join(
                    [
                        f"# {head}",
                        f"# {rules}",
                        "# marks on the board, in no particular order; every other cell is empty",
                    ]
                    + [f"MARK {p} {c}" for p, c in moves]
                )
            else:
                state = (
                    f"{head} {rules} X marks are on {', '.join(world['x'])}. O marks are on {', '.join(world['o'])}. "
                    "Every other cell is empty."
                )
        traps, control, tags = control_fields(fired_traps(world, regime), ["gap_counts_as_line"])
        difficulty = 2 + (regime == "stress") + ("move" in world["ask"]) + min(1, len(traps))
        return Rendered(
            request={"state": state, "questions": self._questions(world)},
            format=fmt,
            difficulty=min(5, difficulty),
            traps=traps,
            control=control,
            tags=tags,
        )


GENERATOR = BoardStateGenerator()
