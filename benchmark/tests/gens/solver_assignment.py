"""Independent solver for the `assignment` family, written from specs/families/assignment.md only."""

from __future__ import annotations

from itertools import permutations


def _holds(con: dict, pos: dict, slot_of: dict, rating_at: list, need: dict) -> bool:
    kind = con["kind"]
    if kind == "in":
        return slot_of[con["item"]] in con["slots"]
    if kind == "not_in":
        return slot_of[con["item"]] not in con["slots"]
    if kind == "fits":
        return rating_at[pos[con["item"]]] >= need[con["item"]]
    if kind == "adjacent":
        return abs(pos[con["a"]] - pos[con["b"]]) == 1
    if kind == "not_adjacent":
        return abs(pos[con["a"]] - pos[con["b"]]) != 1
    if kind == "before":
        return pos[con["a"]] < pos[con["b"]]
    raise ValueError(f"unknown constraint kind {kind!r}")


def solve(world: dict) -> dict:
    items = [item["id"] for item in world["items"]]
    need = {item["id"]: item["need"] for item in world["items"]}
    slot_ids = [slot["id"] for slot in world["slots"]]
    rating_at = [slot["rating"] for slot in world["slots"]]
    constraints = world["constraints"]

    solutions = []
    for perm in permutations(range(len(slot_ids))):
        pos = dict(zip(items, perm, strict=True))
        slot_of = {item: slot_ids[p] for item, p in pos.items()}
        if all(_holds(c, pos, slot_of, rating_at, need) for c in constraints):
            solutions.append(slot_of)
    if len(solutions) != 1:
        raise ValueError(f"{len(solutions)} assignments satisfy every constraint; expected exactly 1")
    return {item.lower(): slot for item, slot in solutions[0].items()}
