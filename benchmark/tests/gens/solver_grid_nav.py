"""Independent solver for the `grid_nav` family, written from specs/families/grid_nav.md only."""

from __future__ import annotations

# (column delta, row delta); column A is westernmost, row 1 southernmost.
_STEP = {"north": (0, 1), "east": (1, 0), "south": (0, -1), "west": (-1, 0)}
_LEFT = {"north": "west", "west": "south", "south": "east", "east": "north"}
_RIGHT = {v: k for k, v in _LEFT.items()}


def _parse(cell: str) -> tuple[int, int]:
    return ord(cell[0]) - ord("A"), int(cell[1:])


def _name(pos: tuple[int, int]) -> str:
    return f"{chr(ord('A') + pos[0])}{pos[1]}"


def solve(world: dict) -> dict:
    cols, rows = world["cols"], world["rows"]
    blocked = {_parse(c) for c in world["blocked"]}
    pos = _parse(world["start"])
    heading = world["facing"]
    seen = {pos}
    for cmd in world["commands"]:
        op = cmd["op"]
        if op == "L":
            heading = _LEFT[heading]
        elif op == "R":
            heading = _RIGHT[heading]
        elif op == "F":
            dc, dr = _STEP[heading]
            for _ in range(cmd["n"]):
                nxt = (pos[0] + dc, pos[1] + dr)
                inside = 0 <= nxt[0] < cols and 1 <= nxt[1] <= rows
                if not inside or nxt in blocked:
                    break
                pos = nxt
                seen.add(pos)
        else:
            raise ValueError(f"unknown op {op!r}")
    out: dict = {}
    for qid in world["ask"]:
        if qid == "cell":
            final = _name(pos)
            matches = [oid for oid, cell in world["cell_options"].items() if cell == final]
            assert len(matches) == 1, f"expected exactly one option for cell {final}, got {matches}"
            out["cell"] = matches[0]
        elif qid == "facing":
            out["facing"] = heading
        elif qid == "visit":
            out["visit"] = _parse(world["probe"]) in seen
        else:
            raise ValueError(f"unknown question {qid!r}")
    return out
