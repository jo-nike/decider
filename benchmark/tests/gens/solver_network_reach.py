"""Independent solver for the `network_reach` family, written from specs/families/network_reach.md only."""

from __future__ import annotations

import heapq


def _departure(lane: dict, closures: list[tuple[int, int]], t: int) -> int | None:
    def closed(d: int) -> bool:
        return any(start <= d < end for start, end in closures)

    if lane["departures"] is None:
        d = t
        while True:
            hit = next((end for start, end in closures if start <= d < end), None)
            if hit is None:
                return d
            d = hit
    for d in lane["departures"]:
        if d >= t and not closed(d):
            return d
    return None


def _earliest(world: dict, source: int, t0: int, avoid: int | None = None) -> dict[int, int]:
    closures: dict[str, list[tuple[int, int]]] = {}
    for c in world["closures"]:
        closures.setdefault(c["lane"], []).append((c["start"], c["end"]))
    out: dict[int, list[dict]] = {}
    for lane in world["lanes"]:
        out.setdefault(lane["from"], []).append(lane)

    best = {source: t0}
    done: set[int] = set()
    heap = [(t0, source)]
    while heap:
        t, u = heapq.heappop(heap)
        if u in done:
            continue
        done.add(u)
        for lane in out.get(u, []):
            v = lane["to"]
            if v == avoid or v in done:
                continue
            d = _departure(lane, closures.get(lane["id"], []), t)
            if d is None:
                continue
            a = d + lane["transit"]
            if a < best.get(v, a + 1):
                best[v] = a
                heapq.heappush(heap, (a, v))
    return best


def _pick(world: dict, arrivals: dict[int, int | None]) -> str:
    defined = [(a, world["nodes"][n]["code"]) for n, a in arrivals.items() if a is not None]
    if not defined:
        return "none"
    return min(defined)[1]


def solve(world: dict) -> dict:
    target = world["target"]
    answers: dict = {}
    for q in world["questions"]:
        kind = q["kind"]
        if kind == "reach":
            ea = _earliest(world, world["origin"], world["ready"]).get(target)
            answers[q["qid"]] = ea is not None and ea <= world["deadline"]
        elif kind == "via":
            arrivals: dict[int, int | None] = {}
            first = _earliest(world, world["origin"], world["ready"], avoid=target)
            for h in world["via_hubs"]:
                t_h = first.get(h)
                arrivals[h] = None if t_h is None else _earliest(world, h, t_h).get(target)
            answers[q["qid"]] = _pick(world, arrivals)
        elif kind == "hub":
            arrivals = {
                o["node"]: _earliest(world, o["node"], o["ready"]).get(target) for o in world["origins"]
            }
            answers[q["qid"]] = _pick(world, arrivals)
    return answers
