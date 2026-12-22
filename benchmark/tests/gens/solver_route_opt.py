"""Independent solver for the `route_opt` family, written from specs/families/route_opt.md only."""

from __future__ import annotations


def _simulate(world: dict, order: list[int]) -> tuple[bool, int, int]:
    """Return (feasible, back, total) for visiting `order` from and back to the depot."""
    stops = world["stops"]
    n = len(stops)
    travel = world["travel"]
    t = world["depart"]
    prev = 0
    feasible = True
    for x in order:
        node = world["add_on"] if x == n + 1 else stops[x - 1]
        arrive = t + travel[prev][x]
        if arrive > node["close"]:
            feasible = False
        start = max(arrive, node["open"])
        t = start + node["service"]
        prev = x
    back = t + travel[prev][0]
    return feasible, back, back - world["depart"]


def _best(world: dict) -> str:
    candidates = []
    for plan in world["plans"]:
        feasible, _, total = _simulate(world, plan["order"])
        if feasible:
            candidates.append((total, plan["id"]))
    return min(candidates)[1] if candidates else "none"


def _back(world: dict, plan_id: str) -> bool:
    plan = next(p for p in world["plans"] if p["id"] == plan_id)
    _, back, _ = _simulate(world, plan["order"])
    return back <= world["shift_end"]


def _slot(world: dict) -> str:
    add_on = world["add_on"]
    route = add_on["route"]
    extra = len(world["stops"]) + 1
    candidates = []
    for slot in add_on["slots"]:
        pos = slot["pos"]
        feasible, _, total = _simulate(world, [*route[:pos], extra, *route[pos:]])
        if feasible:
            candidates.append((total, pos, slot["id"]))
    return min(candidates)[2] if candidates else "none"


def solve(world: dict) -> dict:
    out: dict = {}
    for q in world["questions"]:
        kind = q["kind"]
        if kind == "best":
            out[q["qid"]] = _best(world)
        elif kind == "back":
            out[q["qid"]] = _back(world, q["plan"])
        else:
            out[q["qid"]] = _slot(world)
    return out
