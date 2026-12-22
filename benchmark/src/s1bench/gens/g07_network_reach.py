"""G07 network_reach: reachability in a lane graph with closures and fixed departures.

A world is one regional freight network: 5-12 nodes (hubs and stations), directed lanes with
transit minutes and, on some lanes, fixed departure times, closures that block departures on a
lane for a time window, a load ready at an origin hub, a target station and a deadline.
Questions (1-3 per world):

- ``reach`` (noul): can the load reach the target by the deadline
- ``via`` (choice): routing through which listed hub gives the earliest arrival, or ``none``
- ``hub`` (choice): which listed origin hub gets its own load to the target earliest, or ``none``

Every answer is an earliest-arrival computation (time-dependent Dijkstra, exact because waiting
is always allowed). The gold rules are specified in ``specs/families/network_reach.md``.
"""

from __future__ import annotations

import heapq
import json
import math
import random
from typing import Any

from s1bench.gens.base import FamilySpec, Generator, Rendered, balanced_slot
from s1bench.schema import Answer, Format, Regime

MAX_TRIES = 300
NONE_ID = "none"
NEAR_TIE_MAX = 3
DAY_END = 1440

TRAPS = ("shortest_path_closed", "closure_ends_in_time", "departure_wait", "near_tie")

HUB_TOWNS = (
    "Rimouski",
    "Lévis",
    "Drummondville",
    "Trois-Rivières",
    "Sherbrooke",
    "Saint-Hyacinthe",
    "Joliette",
    "Saguenay",
    "Victoriaville",
    "Rivière-du-Loup",
    "Granby",
    "Shawinigan",
    "Mirabel",
    "Laval",
    "Thetford Mines",
    "Montmagny",
    "Matane",
    "Alma",
    "Baie-Comeau",
    "Saint-Georges",
)
HUB_WORDS = ("hub", "cross-dock", "terminal", "platform")
STATION_HEADS = (
    "Lac",
    "Pointe",
    "Cap",
    "Rivière",
    "Anse",
    "Mont",
    "Sainte-Aurélie",
    "Saint-Odilon",
    "Notre-Dame",
    "Saint-Elzéar",
    "Val",
    "Grand-Étang",
)
STATION_TAILS = (
    "des-Aulnes",
    "du-Moulin",
    "aux-Hérons",
    "de-la-Baie",
    "des-Cèdres",
    "du-Portage",
    "aux-Outardes",
    "des-Bouleaux",
    "de-la-Savane",
    "du-Rocher",
    "aux-Pins",
    "des-Sources",
)
NETWORKS = (
    "Réseau Fleuve-Est",
    "Corridor Laurentides",
    "Messagerie Haute-Côte",
    "Fret Bois-Francs",
    "Réseau Appalaches-Nord",
    "Transports Val-Boréal",
    "Logistique Anse-Claire",
    "Réseau Mauricie-Sud",
)
CARRIERS = ("Boréal", "Cap-Rouge", "Fleuve-Bleu", "Val-Morin", "Pointe-Grise", "Mont-Orignal", "Haute-Côte")
REASONS = (
    "roadwork",
    "bridge inspection",
    "flooding",
    "oversize convoy",
    "rail crossing repair",
    "snow clearing",
    "ferry maintenance",
    "police operation",
)

REACH_TEMPLATES = (
    "Can the load ready at {a} reach {b} by the deadline?",
    "Will the shipment waiting at {a} get to {b} no later than the deadline?",
    "Is it possible to get the {a} load to {b} by the delivery deadline?",
)
VIA_TEMPLATES = (
    "Via which listed hub, reached before {b}, does the {a} load get to {b} earliest? Answer none if none can.",
    "The {a} load must visit one listed hub before {b}. Which hub gives the earliest arrival? Choose none if none "
    "can.",
    "Which listed hub, reached without passing {b}, gets the {a} load to {b} earliest? Answer none if none works.",
)
HUB_TEMPLATES = (
    "Which listed origin gets its waiting load to {b} earliest? Answer none if no origin can reach it.",
    "Counting each origin's ready time, from which listed origin does a load arrive at {b} earliest? Choose none if none can.",
    "Which origin's load would arrive at {b} first, given each ready time? Answer none if no listed origin reaches {b}.",
)
VIA_NONE_TEXT = (
    "No listed hub can get the load to {b}",
    "No listed hub can be reached without passing through {b} first, or none leads on to {b}",
)
HUB_NONE_TEXT = ("No listed origin can reach {b}", "None of these origins connects to {b}")

RULES = (
    "Rules: a load may wait at any hub or station for as long as needed, and transfers take no time. A lane with "
    "listed departure times leaves only at those times; any other lane leaves as soon as the load is ready. A "
    "closure blocks departures on its lane from its start minute up to, but not including, its end minute: a "
    "departure exactly at the end minute is allowed, and a load already travelling the lane is not affected. "
    "Transit minutes run from departure to arrival. Arriving exactly at the deadline counts as on time. A route "
    "may pass through any hub or station.",
    "How the network runs: loads can sit at any node and transfer instantly. Scheduled lanes depart only at their "
    "listed times; unscheduled lanes depart whenever the load is ready. During a closure no departure may leave on "
    "that lane (closed from the start time until the end time, the end minute itself open again); trucks already "
    "on the lane carry on. Arrival = departure + transit. Reaching the destination at the deadline minute is on "
    "time. Routes can go through any node.",
    "Operating conventions: waiting anywhere is allowed and a transfer takes 0 min. Lanes with a timetable leave "
    "only at timetable times; lanes without one leave immediately. A closed lane accepts no departures from the "
    "closure's start minute until its end minute (the end minute is already open); a closure never stops a load "
    "that has already departed. Arrival is departure plus transit. An arrival at the deadline minute meets it. "
    "Any hub or station may be passed through.",
)


def hhmm(t: int) -> str:
    if t >= DAY_END:
        return f"{hhmm(t - DAY_END)} (next day)"
    return f"{t // 60:02d}:{t % 60:02d}"


def hhmm12(t: int) -> str:
    if t >= DAY_END:
        return f"{hhmm12(t - DAY_END)} (next day)"
    h, m = divmod(t, 60)
    suffix = "a.m." if h < 12 else "p.m."
    return f"{(h - 1) % 12 + 1}:{m:02d} {suffix}"


# --------------------------------------------------------------------------------------------
# Gold logic
# --------------------------------------------------------------------------------------------


def _closures_by_lane(world: dict[str, Any]) -> dict[str, list[tuple[int, int]]]:
    out: dict[str, list[tuple[int, int]]] = {}
    for c in world["closures"]:
        out.setdefault(c["lane"], []).append((c["start"], c["end"]))
    return out


def depart_time(lane: dict[str, Any], windows: list[tuple[int, int]], ready: int) -> int | None:
    """Earliest departure on ``lane`` for a load ready at its tail at ``ready``, or None."""
    if lane["departures"] is None:
        d = ready
        moved = True
        while moved:
            moved = False
            for s, e in windows:
                if s <= d < e:
                    d = e
                    moved = True
        return d
    for d in sorted(lane["departures"]):
        if d >= ready and not any(s <= d < e for s, e in windows):
            return d
    return None


def earliest(
    world: dict[str, Any], source: int, start: int, avoid: int | None = None
) -> tuple[dict[int, int], dict[int, str]]:
    """Time-dependent Dijkstra: earliest arrival per reachable node, and the lane used to get there.
    Routes never enter ``avoid`` (used to keep the first leg of a ``via`` route off the target)."""
    closures = _closures_by_lane(world)
    out_lanes: dict[int, list[dict[str, Any]]] = {}
    for lane in world["lanes"]:
        out_lanes.setdefault(lane["from"], []).append(lane)
    best: dict[int, int] = {source: start}
    pred: dict[int, str] = {}
    heap = [(start, source)]
    done: set[int] = set()
    while heap:
        t, u = heapq.heappop(heap)
        if u in done:
            continue
        done.add(u)
        for lane in out_lanes.get(u, []):
            d = depart_time(lane, closures.get(lane["id"], []), t)
            if d is None:
                continue
            arrive = d + lane["transit"]
            v = lane["to"]
            if v == avoid:
                continue
            if v not in best or arrive < best[v]:
                best[v] = arrive
                pred[v] = lane["id"]
                heapq.heappush(heap, (arrive, v))
    return best, pred


def arrival(world: dict[str, Any], source: int, start: int, target: int) -> int | None:
    return earliest(world, source, start)[0].get(target)


def via_arrival(world: dict[str, Any], hub: int) -> int | None:
    at_hub = earliest(world, world["origin"], world["ready"], avoid=world["target"])[0].get(hub)
    if at_hub is None:
        return None
    return arrival(world, hub, at_hub, world["target"])


def _argmin(items: list[tuple[str, int | None]]) -> str:
    finite = sorted((t, code) for code, t in items if t is not None)
    return finite[0][1] if finite else NONE_ID


def option_arrivals(world: dict[str, Any], kind: str) -> list[tuple[str, int | None]]:
    nodes = world["nodes"]
    if kind == "via":
        return [(nodes[h]["code"], via_arrival(world, h)) for h in world["via_hubs"]]
    return [
        (nodes[o["node"]]["code"], arrival(world, o["node"], o["ready"], world["target"]))
        for o in world["origins"]
    ]


def solve_world(world: dict[str, Any]) -> dict[str, Answer]:
    gold: dict[str, Answer] = {}
    for q in world["questions"]:
        if q["kind"] == "reach":
            t = arrival(world, world["origin"], world["ready"], world["target"])
            gold[q["qid"]] = t is not None and t <= world["deadline"]
        elif q["kind"] in ("via", "hub"):
            gold[q["qid"]] = _argmin(option_arrivals(world, q["kind"]))
        else:
            raise ValueError(f"unknown question kind {q['kind']!r}")
    return gold


# --------------------------------------------------------------------------------------------
# Naive variants (trap analysis)
# --------------------------------------------------------------------------------------------


def _no_closures(world: dict[str, Any]) -> dict[str, Any]:
    return {**world, "closures": []}


def _closed_lanes_dead(world: dict[str, Any]) -> dict[str, Any]:
    closed = {c["lane"] for c in world["closures"]}
    return {**world, "lanes": [lane for lane in world["lanes"] if lane["id"] not in closed], "closures": []}


def _no_departures(world: dict[str, Any]) -> dict[str, Any]:
    return {**world, "lanes": [{**lane, "departures": None} for lane in world["lanes"]]}


NAIVE = {
    "shortest_path_closed": _no_closures,
    "closure_ends_in_time": _closed_lanes_dead,
    "departure_wait": _no_departures,
}


def _question_values(world: dict[str, Any], kind: str) -> Any:
    """The numbers a question's answer is derived from (for shape detection)."""
    if kind == "reach":
        return arrival(world, world["origin"], world["ready"], world["target"])
    return option_arrivals(world, kind)


def analyse(world: dict[str, Any]) -> dict[str, Any]:
    gold = solve_world(world)
    traps: set[str] = set()
    shapes: set[str] = set()
    per_q: dict[str, Any] = {}
    for q in world["questions"]:
        kind = q["kind"]
        info: dict[str, Any] = {"gold": gold[q["qid"]], "traps": set()}
        values = _question_values(world, kind)
        info["values"] = values
        for trap, naive in NAIVE.items():
            nw = naive(world)
            if solve_world(nw)[q["qid"]] != gold[q["qid"]]:
                info["traps"].add(trap)
            elif _question_values(nw, kind) != values:
                shapes.add(trap)
        if kind == "reach":
            t = values
            if t is not None:
                info["margin"] = world["deadline"] - t
                if abs(info["margin"]) <= NEAR_TIE_MAX:
                    info["traps"].add("near_tie")
                elif abs(info["margin"]) <= 15:
                    shapes.add("near_tie")
        else:
            finite = sorted(t for _, t in values if t is not None)
            if len(finite) >= 2:
                info["gap"] = finite[1] - finite[0]
                if info["gap"] <= NEAR_TIE_MAX:
                    info["traps"].add("near_tie")
                elif info["gap"] <= 15:
                    shapes.add("near_tie")
        per_q[kind] = info
        traps |= info["traps"]
    return {"gold": gold, "traps": traps, "shapes": shapes - traps, "q": per_q}


# --------------------------------------------------------------------------------------------
# Route tracing (fair facts)
# --------------------------------------------------------------------------------------------


def lane_by_id(world: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {lane["id"]: lane for lane in world["lanes"]}


def trace(world: dict[str, Any], lanes: list[str], start: int) -> dict[str, Any]:
    """Follow a fixed lane sequence from ``start``, taking the earliest allowed departure each time."""
    by_id = lane_by_id(world)
    closures = _closures_by_lane(world)
    t = start
    legs: list[dict[str, Any]] = []
    transit = 0
    for lid in lanes:
        lane = by_id[lid]
        windows = closures.get(lid, [])
        plain = depart_time(lane, [], t)
        d = depart_time(lane, windows, t)
        leg: dict[str, Any] = {"lane": lid, "ready": t, "plain": plain, "depart": d, "windows": windows}
        legs.append(leg)
        transit += lane["transit"]
        if d is None:
            return {"legs": legs, "arrive": None, "transit": transit, "blocked": lid}
        t = d + lane["transit"]
        leg["arrive"] = t
    return {"legs": legs, "arrive": t, "transit": transit, "blocked": None}


def best_path(
    world: dict[str, Any], source: int, start: int, target: int, avoid: int | None = None
) -> list[str] | None:
    best, pred = earliest(world, source, start, avoid)
    if target not in best:
        return None
    by_id = lane_by_id(world)
    path: list[str] = []
    node = target
    while node != source:
        lid = pred[node]
        path.append(lid)
        node = by_id[lid]["from"]
    return path[::-1]


def simple_paths(world: dict[str, Any], source: int, target: int, limit: int = 3000) -> list[list[str]]:
    out_lanes: dict[int, list[dict[str, Any]]] = {}
    for lane in world["lanes"]:
        out_lanes.setdefault(lane["from"], []).append(lane)
    found: list[list[str]] = []

    def dfs(node: int, seen: set[int], path: list[str]) -> None:
        if len(found) >= limit:
            return
        if node == target:
            found.append(list(path))
            return
        for lane in out_lanes.get(node, []):
            if lane["to"] in seen:
                continue
            seen.add(lane["to"])
            path.append(lane["id"])
            dfs(lane["to"], seen, path)
            path.pop()
            seen.discard(lane["to"])

    dfs(source, {source}, [])
    return found


def via_path(world: dict[str, Any], hub: int) -> list[str] | None:
    first = best_path(world, world["origin"], world["ready"], hub, avoid=world["target"])
    if first is None:
        return None
    at_hub = earliest(world, world["origin"], world["ready"], avoid=world["target"])[0][hub]
    second = best_path(world, hub, at_hub, world["target"])
    if second is None:
        return None
    return first + second


def reach_candidates(world: dict[str, Any]) -> list[dict[str, Any]]:
    """Up to 5 traced simple paths for the fair ``reach`` facts: the fastest few plus the path with
    the least driving time (the bait when it is closed or slowed)."""
    paths = simple_paths(world, world["origin"], world["target"])
    traced = [(p, trace(world, p, world["ready"])) for p in paths]
    reaching = sorted(
        (x for x in traced if x[1]["arrive"] is not None),
        key=lambda x: (x[1]["arrive"], x[1]["transit"], x[0]),
    )
    chosen = reaching[:4]
    if traced:
        shortest = min(traced, key=lambda x: (x[1]["transit"], x[0]))
        if all(shortest[0] != c[0] for c in chosen):
            chosen.append(shortest)
    return [{"lanes": p, "trace": tr} for p, tr in chosen]


# --------------------------------------------------------------------------------------------
# Generator
# --------------------------------------------------------------------------------------------

COMBOS: tuple[tuple[str, ...], ...] = (
    ("reach",),
    ("via",),
    ("hub",),
    ("reach", "via"),
    ("reach", "hub"),
    ("via", "hub"),
    ("reach", "via", "hub"),
)
SCENARIOS = (
    "control",
    "control",
    "control",
    "shortest_path_closed",
    "closure_ends_in_time",
    "departure_wait",
    "near_tie",
    "free",
)


def _r5(t: float, up: bool) -> int:
    return int(math.ceil(t / 5) * 5) if up else int(math.floor(t / 5) * 5)


def _station_name(rng: random.Random, used: set[str]) -> str:
    while True:
        name = f"{rng.choice(STATION_HEADS)}-{rng.choice(STATION_TAILS)}"
        if name not in used:
            used.add(name)
            return name


class NetworkReachGenerator(Generator):
    spec = FamilySpec(
        code="G07",
        name="network_reach",
        version=3,
        domain="transportation",
        title="Lane-graph reachability with closures and departure times",
        skills=("graph_reachability", "time_arithmetic"),
        default_count=180,
    )

    # ---- sampling -------------------------------------------------------------------------

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        name = self.spec.name
        targets = {
            "scenario": SCENARIOS[balanced_slot(name, index, len(SCENARIOS), salt="scenario")],
            "kinds": COMBOS[balanced_slot(name, index, len(COMBOS), salt="combo")],
            "reach": balanced_slot(name, index, 2, salt="reach") == 0,
            "via_none": balanced_slot(name, index, 10, salt="via_none") == 0,
            "hub_none": balanced_slot(name, index, 10, salt="hub_none") == 0,
        }
        fracs = {
            "via": (balanced_slot(name, index, 12, salt="via_rank") + rng.random()) / 12,
            "hub": (balanced_slot(name, index, 12, salt="hub_rank") + rng.random()) / 12,
        }
        world: dict[str, Any] | None = None
        fallback: dict[str, Any] | None = None
        for _ in range(MAX_TRIES):
            draft = self._draw(rng, targets)
            if draft is None:
                continue
            fallback = draft
            if self._fits(draft, targets["scenario"]):
                world = draft
                break
        if world is None:
            if fallback is None:  # pragma: no cover - a draw succeeds within a few tries
                raise RuntimeError(f"network_reach: could not draw world {index}")
            world = fallback
        return self._finalise(rng, world, fracs)

    def _fits(self, world: dict[str, Any], scenario: str) -> bool:
        traps = analyse(world)["traps"]
        if scenario == "control":
            return not traps
        if scenario == "free":
            return True
        return scenario in traps

    def _graph(self, rng: random.Random) -> dict[str, Any]:
        n = rng.randint(5, 12)
        n_hubs = min(n - 1, max(4, round(n * rng.uniform(0.45, 0.65))))
        towns = rng.sample(HUB_TOWNS, n_hubs)
        used: set[str] = set()
        nodes: list[dict[str, Any]] = []
        word = rng.choice(HUB_WORDS)
        for i in range(n):
            if i < n_hubs:
                nodes.append({"code": "", "name": f"{towns[i]} {word}", "kind": "hub"})
            else:
                nodes.append({"code": "", "name": f"Station {_station_name(rng, used)}", "kind": "station"})
        points = [(rng.uniform(0, 100), rng.uniform(0, 100)) for _ in range(n)]
        pairs: dict[tuple[int, int], int] = {}
        for u in range(n):
            near = sorted((math.dist(points[u], points[v]), v) for v in range(n) if v != u)
            for _, v in near[: rng.randint(2, 3)]:
                base = max(10, min(200, round(math.dist(points[u], points[v]) * 1.3 + rng.uniform(8, 25))))
                if nodes[u]["kind"] == "station" and rng.random() < 0.7:
                    pairs[(v, u)] = base
                    continue
                if rng.random() < 0.5:
                    pairs[(u, v)] = base
                    if rng.random() < 0.45:
                        pairs[(v, u)] = max(10, base + rng.randint(-8, 10))
                else:
                    pairs[(v, u)] = base
                    if rng.random() < 0.45:
                        pairs[(u, v)] = max(10, base + rng.randint(-8, 10))
        numbers = rng.sample(range(1, 90), len(pairs))
        prefix = rng.choice(("L", "L", "R", "V"))
        lanes: list[dict[str, Any]] = []
        p_dep = rng.uniform(0.25, 0.6)
        for (u, v), transit in sorted(pairs.items()):
            lane: dict[str, Any] = {
                "id": "",
                "from": u,
                "to": v,
                "transit": transit,
                "departures": None,
                "carrier": rng.choice(CARRIERS),
            }
            if rng.random() < p_dep:
                first = rng.randrange(300, 720, 5) + rng.choice((0, 0, 0, 2, 7))
                step = rng.choice((45, 60, 75, 90, 120, 150, 180, 240))
                lane["departures"] = list(range(first, 1380, step))[: rng.randint(3, 8)]
            lanes.append(lane)
        rng.shuffle(lanes)
        for lane, num in zip(lanes, numbers, strict=True):
            lane["id"] = f"{prefix}{num:02d}"
        lanes.sort(key=lambda lane: lane["id"])
        return {"nodes": nodes, "lanes": lanes}

    def _closures(self, rng: random.Random, world: dict[str, Any], scenario: str) -> list[dict[str, Any]]:
        """Closures, biased onto lanes the load would use (the least-driving and fastest routes)."""
        open_world = {**world, "closures": []}
        focus: list[tuple[str, int]] = []  # (lane, minute the load is ready at its tail)
        starts = [(world["origin"], world["ready"])] + [(o["node"], o["ready"]) for o in world["origins"]]
        for source, start in starts:
            paths = simple_paths(open_world, source, world["target"], limit=400)
            if not paths:
                continue
            cands = [min(paths, key=lambda p: sum(lane_by_id(open_world)[x]["transit"] for x in p))]
            fast = best_path(open_world, source, start, world["target"])
            if fast:
                cands.append(fast)
            for p in cands:
                tr = trace(open_world, p, start)
                for leg in tr["legs"]:
                    focus.append((leg["lane"], leg["ready"]))
        out: list[dict[str, Any]] = []
        count = rng.randint(1, 4)
        taken: set[str] = set()
        for _ in range(count):
            if focus and rng.random() < 0.8:
                lid, t = rng.choice(focus)
            else:
                lid, t = rng.choice(world["lanes"])["id"], rng.randrange(360, 1200)
            if lid in taken:
                continue
            mode = rng.choice(("cover", "cover", "ended", "later", "far"))
            if scenario == "closure_ends_in_time" and rng.random() < 0.5:
                mode = "ended"
            elif scenario == "control":
                mode = rng.choice(("later", "far", "far", "cover"))
            elif scenario == "shortest_path_closed" and rng.random() < 0.8:
                mode = "long"
            if mode == "cover":
                s = t - rng.randint(0, 45)
                e = t + rng.randint(10, 180)
            elif mode == "long":
                s = t - rng.randint(0, 30)
                e = t + rng.randint(45, 300)
            elif mode == "ended":
                e = t - rng.randint(0, 40)
                s = e - rng.randint(30, 200)
            elif mode == "later":
                s = t + rng.randint(5, 90)
                e = s + rng.randint(30, 150)
            else:
                s = rng.randrange(300, 1200)
                e = s + rng.randint(30, 240)
            if rng.random() < 0.7:
                s, e = _r5(s, up=False), _r5(e, up=True)
            s = max(0, s)
            if e <= s or e >= DAY_END:
                continue
            taken.add(lid)
            out.append({"lane": lid, "start": s, "end": e, "reason": rng.choice(REASONS)})
        return out

    def _deadline(
        self, rng: random.Random, world: dict[str, Any], truth: bool, scenario: str, ea: int | None
    ) -> int | None:
        """A deadline giving ``reach`` the gold ``truth``; inside a naive reader's wrong zone when the
        scenario asks for that trap, and outside every wrong zone for a control."""

        def naive(trap: str) -> int | None:
            nw = NAIVE[trap](world)
            return arrival(nw, world["origin"], world["ready"], world["target"])

        if ea is None:
            return None if truth else _r5(world["ready"] + rng.uniform(120, 480), up=True)
        gap = NEAR_TIE_MAX + 1
        if truth:
            lo, hi = ea, ea + 90  # gold true: deadline >= ea
            dead = naive("closure_ends_in_time")
            if scenario == "closure_ends_in_time" and (dead is None or dead > ea):
                hi = ea + 60 if dead is None else dead - 1
            elif scenario == "near_tie":
                hi = ea + NEAR_TIE_MAX
            elif scenario == "control" or rng.random() < 0.75:
                lo = max(ea, dead if dead is not None else ea) + gap
                hi = lo + 80
        else:
            lo, hi = ea - 90, ea - 1  # gold false: deadline < ea
            trap_floor = {t: naive(t) for t in ("shortest_path_closed", "departure_wait")}
            floor = trap_floor.get(scenario)
            if floor is not None and floor < ea:
                lo = floor
            elif scenario == "near_tie":
                lo = ea - NEAR_TIE_MAX
            elif scenario == "control" or rng.random() < 0.75:
                floors = [x for x in trap_floor.values() if x is not None]
                hi = min([ea, *floors]) - gap
                lo = hi - 80
        lo = max(lo, world["ready"] + 1)
        if lo > hi:
            return None
        deadline = rng.randint(lo, hi)
        if rng.random() < 0.6:
            rounded = _r5(deadline, up=truth)
            if lo <= rounded <= hi:
                deadline = rounded
        return deadline

    def _pick(
        self,
        rng: random.Random,
        world: dict[str, Any],
        kind: str,
        pool: list[int],
        scenario: str,
        want_none: bool,
    ) -> list[int] | None:
        """Choose 3-5 options for a choice question from ``pool`` (hub nodes for ``via``, indices into
        ``world["origins"]`` for ``hub``). The gold being ``none`` is fixed by ``want_none``; the rest of
        the selection steers toward the scenario: a gold that every naive reading also picks (control),
        or a bait option a given naive reading prefers (trap)."""
        variants = {"real": world} | {t: f(world) for t, f in NAIVE.items()}

        def arr(w: dict[str, Any], m: int) -> int | None:
            if kind == "via":
                return via_arrival(w, m)
            o = world["origins"][m]
            return arrival(w, o["node"], o["ready"], world["target"])

        table = {v: {m: arr(w, m) for m in pool} for v, w in variants.items()}
        real = table["real"]
        if len(pool) < 3:
            return None
        k = rng.randint(3, min(5, len(pool)))
        dead = [m for m in pool if real[m] is None]
        live = [m for m in pool if real[m] is not None]
        if want_none:
            if len(dead) < 3:
                return None
            return rng.sample(dead, min(k, len(dead)))
        if not live:
            return None

        def later(m: int, g: int, v: str) -> bool:
            a, b = table[v][m], table[v][g]
            return a is None or (b is not None and a > b)

        golds = live[:]
        rng.shuffle(golds)
        for g in golds:
            gt = real[g]
            assert gt is not None
            others = [
                m for m in pool if m != g and later(m, g, "real") and (real[m] is None or real[m] != gt)
            ]
            if scenario == "control":
                if any(table[v][g] is None for v in table):
                    continue
                safe = [
                    m
                    for m in others
                    if all(later(m, g, v) for v in table) and _gap(real[m], gt) > NEAR_TIE_MAX
                ]
                if len(safe) < 2:
                    continue
                return [g, *rng.sample(safe, min(k - 1, len(safe)))]
            bait: list[int] = []
            if scenario in NAIVE:
                bait = [m for m in others if not later(m, g, scenario)]
            elif scenario == "near_tie":
                bait = [m for m in others if _gap(real[m], gt) <= NEAR_TIE_MAX]
            if scenario in NAIVE or scenario == "near_tie":
                if not bait:
                    continue
                b = rng.choice(bait)
                rest = [m for m in others if m != b]
                if len(rest) < 1:
                    continue
                return [g, b, *rng.sample(rest, min(k - 2, len(rest)))]
            if len(others) < 2:
                continue
            return [g, *rng.sample(others, min(k - 1, len(others)))]
        if scenario != "control" and scenario != "free":  # another question may carry the trap
            return self._pick(rng, world, kind, pool, "free", want_none)
        return None

    def _draw(self, rng: random.Random, targets: dict[str, Any]) -> dict[str, Any] | None:
        kinds = list(targets["kinds"])
        rng.shuffle(kinds)
        scenario = targets["scenario"]
        g = self._graph(rng)
        nodes = g["nodes"]
        hubs = [i for i, x in enumerate(nodes) if x["kind"] == "hub"]
        stations = [i for i, x in enumerate(nodes) if x["kind"] == "station"]
        world: dict[str, Any] = {
            "network": rng.choice(NETWORKS),
            "nodes": nodes,
            "lanes": g["lanes"],
            "closures": [],
            "origin": rng.choice(hubs),
            "ready": rng.randrange(360, 721, 5) + rng.choice((0, 0, 0, 3, 8)),
            "target": rng.choice(stations),
            "deadline": 0,
            "via_hubs": [],
            "origins": [],
            "questions": [],
            "style": {},
        }
        if "hub" in kinds:
            world["origins"] = [
                {
                    "node": h,
                    "ready": max(
                        300, world["ready"] + rng.choice((-60, -45, -30, -15, 0, 0, 15, 30, 45, 60))
                    ),
                }
                for h in hubs
                if h != world["origin"]
            ]
        world["closures"] = self._closures(rng, world, scenario)
        world["questions"] = [{"qid": k, "kind": k} for k in kinds]

        ea = arrival(world, world["origin"], world["ready"], world["target"])
        if ea is None and ("via" in kinds or ("reach" in kinds and targets["reach"])):
            return None
        # reach: the deadline is set around the earliest arrival so the label is fixed by construction
        if "reach" in kinds:
            deadline = self._deadline(rng, world, targets["reach"], scenario, ea)
            if deadline is None:
                return None
        else:
            base = ea if ea is not None else world["ready"] + 240
            deadline = _r5(base + rng.uniform(-30, 90), up=True)
        if deadline >= DAY_END or deadline <= world["ready"]:
            return None
        world["deadline"] = deadline

        if "via" in kinds:
            via_pool = [h for h in hubs if h != world["origin"]]
            picked = self._pick(rng, world, "via", via_pool, scenario, targets["via_none"])
            if picked is None:
                return None
            rng.shuffle(picked)
            world["via_hubs"] = picked
        if "hub" in kinds:
            picked = self._pick(
                rng, world, "hub", list(range(len(world["origins"]))), scenario, targets["hub_none"]
            )
            if picked is None:
                return None
            rng.shuffle(picked)
            world["origins"] = [world["origins"][i] for i in picked]

        # no exact ties on a choice gold (the spec's tie-break is never needed); days end at midnight
        for kind in ("via", "hub"):
            if kind in kinds:
                finite = sorted(t for _, t in option_arrivals(world, kind) if t is not None)
                if len(finite) >= 2 and finite[0] == finite[1]:
                    return None
                if finite and finite[-1] >= DAY_END:
                    return None
        if ea is not None and ea >= DAY_END:
            return None
        if "reach" in kinds and any(
            c["trace"]["arrive"] is not None and c["trace"]["arrive"] >= DAY_END
            for c in reach_candidates(world)
        ):
            return None
        return world

    def _finalise(self, rng: random.Random, world: dict[str, Any], fracs: dict[str, float]) -> dict[str, Any]:
        """Give every node a 3-letter code so each choice gold lands at its target sorted rank."""
        a = analyse(world)
        nodes = world["nodes"]
        kinds = [q["kind"] for q in world["questions"]]
        groups: dict[str, list[int]] = {}
        if "via" in kinds:
            groups["via"] = world["via_hubs"]
        if "hub" in kinds:
            groups["hub"] = [o["node"] for o in world["origins"]]
        wanted: dict[str, int] = {}
        gold_node: dict[str, int | None] = {}
        for kind, members in groups.items():
            wanted[kind] = int(fracs[kind] * (len(members) + 1))
            gold = a["q"][kind]["gold"]
            arrivals = dict(zip(members, [t for _, t in option_arrivals(world, kind)], strict=True))
            if gold == NONE_ID:
                gold_node[kind] = None
            else:
                gold_node[kind] = min((t, m) for m, t in arrivals.items() if t is not None)[1]
        letters = "abcdefghijklmnopqrstuvwxyz"
        best_codes: list[str] = []
        best_miss = 10**9
        for _ in range(4000):
            codes: set[str] = set()
            while len(codes) < len(nodes):
                codes.add("".join(rng.choice(letters) for _ in range(3)))
            trial = sorted(codes)  # set order depends on PYTHONHASHSEED; sort before the seeded shuffle
            rng.shuffle(trial)
            miss = 0
            for kind, members in groups.items():
                ids = sorted([trial[m] for m in members] + [NONE_ID])
                g = gold_node[kind]
                rank = ids.index(NONE_ID if g is None else trial[g])
                miss += abs(rank - wanted[kind])
            if miss < best_miss:
                best_miss, best_codes = miss, trial
            if miss == 0:
                break
        for node, code in zip(nodes, best_codes, strict=True):
            node["code"] = code
        world["style"] = {
            "reach": rng.randrange(len(REACH_TEMPLATES)),
            "via": rng.randrange(len(VIA_TEMPLATES)),
            "hub": rng.randrange(len(HUB_TEMPLATES)),
            "none": rng.randrange(len(VIA_NONE_TEXT)),
        }
        return world

    # ---- gold -------------------------------------------------------------------------------

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        return solve_world(world)

    def explain(self, world: dict[str, Any]) -> str | None:
        a = analyse(world)
        nodes = world["nodes"]
        parts: list[str] = []
        for q in world["questions"]:
            info = a["q"][q["kind"]]
            if q["kind"] == "reach":
                t = info["values"]
                if t is None:
                    parts.append("reach: no open route reaches the target at all")
                else:
                    parts.append(
                        f"reach: earliest arrival {hhmm(t)} vs deadline {hhmm(world['deadline'])} "
                        f"(margin {info['margin']} min)"
                    )
            else:
                vals = info["values"]
                if info["gold"] == NONE_ID:
                    parts.append(
                        f"{q['kind']}: no listed option reaches {nodes[world['target']]['name']}, so none"
                    )
                else:
                    t = min(v for _, v in vals if v is not None)
                    gap = f", next {info['gap']} min later" if "gap" in info else ""
                    parts.append(f"{q['kind']}: {info['gold']} arrives earliest at {hhmm(t)}{gap}")
        traps = sorted(a["traps"])
        return "; ".join(parts) + (f"; traps: {', '.join(traps)}" if traps else "; control")

    # ---- rendering --------------------------------------------------------------------------

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        a = analyse(world)
        traps = [t for t in TRAPS if t in a["traps"]]
        if regime == "fair":
            state, fmt = self._fair_state(world, rng)
        else:
            state, fmt = self._stress_state(world, rng)
        difficulty = (1 if regime == "fair" else 2) + len(traps)
        if regime != "fair" and len(world["nodes"]) >= 9:
            difficulty += 1
        tags = [] if traps else [f"shape:{s}" for s in TRAPS if s in a["shapes"]]
        skills = [] if regime == "fair" else ["shortest_path"]
        return Rendered(
            request={"state": state, "questions": self._questions(world)},
            format=fmt,
            difficulty=max(1, min(5, difficulty)),
            traps=traps,
            skills=skills,
            control=not traps,
            tags=tags,
        )

    def _questions(self, world: dict[str, Any]) -> dict[str, Any]:
        nodes = world["nodes"]
        style = world["style"]
        a_name = nodes[world["origin"]]["name"]
        b_name = nodes[world["target"]]["name"]
        out: dict[str, Any] = {}
        for q in world["questions"]:
            kind = q["kind"]
            if kind == "reach":
                out[q["qid"]] = {
                    "type": "noul",
                    "instructions": REACH_TEMPLATES[style["reach"]].format(a=a_name, b=b_name),
                }
                continue
            members = world["via_hubs"] if kind == "via" else [o["node"] for o in world["origins"]]
            criteria = {nodes[m]["code"]: nodes[m]["name"] for m in members}
            none_text = (VIA_NONE_TEXT if kind == "via" else HUB_NONE_TEXT)[style["none"]]
            criteria[NONE_ID] = none_text.format(b=b_name)
            template = (VIA_TEMPLATES if kind == "via" else HUB_TEMPLATES)[style[kind]]
            out[q["qid"]] = {
                "type": "choice",
                "instructions": template.format(a=a_name, b=b_name),
                "criteria": dict(sorted(criteria.items(), key=lambda kv: _hash(kv[0] + world["network"]))),
            }
        return out

    def _label(self, world: dict[str, Any], node: int) -> str:
        n = world["nodes"][node]
        return f"{n['name']} [{n['code']}]"

    def _load_lines(self, world: dict[str, Any], clock: Any) -> list[str]:
        kinds = {q["kind"] for q in world["questions"]}
        lines = []
        if kinds & {"reach", "via"}:
            lines.append(
                f"Load: ready at {self._label(world, world['origin'])} at {clock(world['ready'])}, bound for "
                f"{self._label(world, world['target'])}."
            )
        if "reach" in kinds:
            lines.append(
                f"The delivery deadline of {clock(world['deadline'])} applies at {world['nodes'][world['target']]['name']}."
            )
        if "hub" in kinds:
            ready = "; ".join(
                f"{self._label(world, o['node'])} ready {clock(o['ready'])}" for o in world["origins"]
            )
            lines.append(
                f"Origins with a load for {self._label(world, world['target'])}: {ready} (each load leaves its own "
                "origin at its ready time)."
            )
        return lines

    # ---- fair -------------------------------------------------------------------------------

    def _route_text(self, world: dict[str, Any], start_node: int, lanes: list[str]) -> str:
        by_id = lane_by_id(world)
        parts = [world["nodes"][start_node]["name"]]
        for lid in lanes:
            parts.append(f"({lid})")
            parts.append(world["nodes"][by_id[lid]["to"]]["name"])
        return " → ".join(parts)

    def _notes(self, world: dict[str, Any], tr: dict[str, Any]) -> list[str]:
        notes: list[str] = []
        for leg in tr["legs"]:
            lid, ready, plain, d = leg["lane"], leg["ready"], leg["plain"], leg["depart"]
            if plain is not None and plain > ready:
                notes.append(f"{lid} next scheduled departure {hhmm(plain)} (waits {plain - ready} min)")
            if plain is None:
                notes.append(f"{lid} has no departure left after {hhmm(ready)}")
            for s, e in leg["windows"]:
                window = f"{lid} closed {hhmm(s)}-{hhmm(e)}"
                if plain is None:
                    continue
                if d is None:
                    notes.append(f"{window}: no departure outside the closures remains")
                elif s <= plain < e:
                    notes.append(f"{window}: load ready {hhmm(ready)}, first allowed departure {hhmm(d)}")
                elif e <= ready:
                    notes.append(f"{window}: reopened before the load is ready at {hhmm(ready)}")
                elif s > d:
                    notes.append(f"{window}: starts after the load leaves at {hhmm(d)}")
                else:
                    notes.append(f"{window}: over before the load leaves at {hhmm(d)}")
        return notes

    def _fact(
        self, world: dict[str, Any], start_node: int, lanes: list[str], tr: dict[str, Any], margin: bool
    ) -> dict[str, Any]:
        notes = self._notes(world, tr)
        fact: dict[str, Any] = {
            "route": self._route_text(world, start_node, lanes),
            "driving_min": tr["transit"],
            "checks": "; ".join(notes) if notes else "no waits, no closures in effect",
        }
        if tr["arrive"] is None:
            fact["arrives"] = f"cannot complete ({tr['blocked']} unusable)"
        else:
            fact["arrives"] = hhmm(tr["arrive"])
            if margin:
                m = world["deadline"] - tr["arrive"]
                fact["vs_deadline"] = (
                    "exactly at the deadline"
                    if m == 0
                    else f"{m} min before the deadline"
                    if m > 0
                    else f"{-m} min after the deadline"
                )
        return fact

    def _fair_blocks(
        self, world: dict[str, Any], rng: random.Random
    ) -> list[tuple[str, str, list[tuple[str, dict[str, Any]]]]]:
        """(kind, heading, [(label, fact)]) per asked question."""
        nodes = world["nodes"]
        b_name = nodes[world["target"]]["name"]
        blocks: list[tuple[str, str, list[tuple[str, dict[str, Any]]]]] = []
        for q in world["questions"]:
            kind = q["kind"]
            rows: list[tuple[str, dict[str, Any]]] = []
            if kind == "reach":
                cands = reach_candidates(world)
                rng.shuffle(cands)
                for i, c in enumerate(cands):
                    rows.append(
                        (f"R{i + 1}", self._fact(world, world["origin"], c["lanes"], c["trace"], True))
                    )
                heading = (
                    f"Routes from {nodes[world['origin']]['name']} to {b_name} found by the planner "
                    "(no unlisted route arrives earlier than the earliest listed one)"
                    if rows
                    else f"The planner found no route at all from {nodes[world['origin']]['name']} to {b_name}"
                )
            elif kind == "via":
                for h in world["via_hubs"]:
                    p = via_path(world, h)
                    label = f"through {nodes[h]['name']} [{nodes[h]['code']}]"
                    if p is None:
                        rows.append((label, {"arrives": f"no open route through this hub reaches {b_name}"}))
                    else:
                        rows.append(
                            (
                                label,
                                self._fact(world, world["origin"], p, trace(world, p, world["ready"]), False),
                            )
                        )
                heading = f"Fastest open route through each listed hub to {b_name}"
            else:
                for o in world["origins"]:
                    p = best_path(world, o["node"], o["ready"], world["target"])
                    label = f"from {nodes[o['node']]['name']} [{nodes[o['node']]['code']}], ready {hhmm(o['ready'])}"
                    if p is None:
                        rows.append((label, {"arrives": f"no open route reaches {b_name}"}))
                    else:
                        rows.append(
                            (label, self._fact(world, o["node"], p, trace(world, p, o["ready"]), False))
                        )
                heading = f"Fastest open route from each listed origin to {b_name}"
            blocks.append((kind, heading, rows))
        return blocks

    def _fair_state(self, world: dict[str, Any], rng: random.Random) -> tuple[Any, Format]:
        fmt: Format = rng.choice(("prose", "json", "table", "log"))
        rules = rng.choice(RULES)
        blocks = self._fair_blocks(world, rng)
        if fmt == "json":
            state: dict[str, Any] = {
                "network": world["network"],
                "rules": rules,
                "load": " ".join(self._load_lines(world, hhmm)),
            }
            for kind, heading, rows in blocks:
                state[f"{kind}_routes"] = {"about": heading, "routes": {label: fact for label, fact in rows}}
            return state, "json"
        header = rng.choice(
            (
                f"{world['network']}: route planner summary.",
                f"Planner output for {world['network']}.",
                f"{world['network']} dispatch desk, precomputed route checks.",
            )
        )
        lines = [header, rules, "", *self._load_lines(world, hhmm)]
        for _, heading, rows in blocks:
            lines += ["", f"{heading}:"]
            if fmt == "table":
                extra = any("vs_deadline" in f for _, f in rows)
                head = "| Option | Route | Driving (min) | Checks | Arrives |" + (
                    " Vs deadline |" if extra else ""
                )
                lines += [head, "|---" * (5 + extra) + "|"]
                for label, f in rows:
                    cells = [
                        label,
                        f.get("route", "-"),
                        str(f.get("driving_min", "-")),
                        f.get("checks", "-"),
                        f["arrives"],
                    ]
                    if extra:
                        cells.append(f.get("vs_deadline", "-"))
                    lines.append("| " + " | ".join(cells) + " |")
            elif fmt == "log":
                for label, f in rows:
                    bits = [f'option="{label}"']
                    if "route" in f:
                        bits += [
                            f'route="{f["route"]}"',
                            f"driving={f['driving_min']}min",
                            f'checks="{f["checks"]}"',
                        ]
                    bits.append(f'arrives="{f["arrives"]}"')
                    if "vs_deadline" in f:
                        bits.append(f'deadline="{f["vs_deadline"]}"')
                    lines.append("planner " + " ".join(bits))
            else:
                for label, f in rows:
                    if "route" not in f:
                        lines.append(f"- {label[0].upper()}{label[1:]}: {f['arrives']}.")
                        continue
                    text = (
                        f"- {label[0].upper()}{label[1:]}: {f['route']}. Driving {f['driving_min']} min; {f['checks']}. "
                        f"Arrives {f['arrives']}"
                    )
                    if "vs_deadline" in f:
                        text += f", {f['vs_deadline']}"
                    lines.append(text + ".")
        return "\n".join(lines), fmt

    # ---- stress -----------------------------------------------------------------------------

    def _stress_state(self, world: dict[str, Any], rng: random.Random) -> tuple[Any, Format]:
        fmt: Format = rng.choice(("prose", "json", "table", "log"))
        clock = hhmm12 if rng.random() < 0.3 else hhmm
        rules = rng.choice(RULES)
        nodes = world["nodes"]
        lanes = list(world["lanes"])
        rng.shuffle(lanes)
        closures = list(world["closures"])
        rng.shuffle(closures)

        def deps(lane: dict[str, Any]) -> str:
            if lane["departures"] is None:
                return "any time"
            return ", ".join(clock(d) for d in lane["departures"])

        if fmt == "json":
            state: dict[str, Any] = {
                "network": world["network"],
                "rules": rules,
                "nodes": {n["code"]: {"name": n["name"], "type": n["kind"]} for n in nodes},
                "lanes": [
                    {
                        "id": lane["id"],
                        "from": nodes[lane["from"]]["code"],
                        "to": nodes[lane["to"]]["code"],
                        "transit_min": lane["transit"],
                        "departures": deps(lane),
                        "carrier": lane["carrier"],
                    }
                    for lane in lanes
                ],
                "closures": [
                    {
                        "lane": c["lane"],
                        "closed_from": clock(c["start"]),
                        "reopens": clock(c["end"]),
                        "reason": c["reason"],
                    }
                    for c in closures
                ],
                "load": " ".join(self._load_lines(world, clock)),
            }
            return state, "json"
        header = rng.choice(
            (
                f"{world['network']} lane file.",
                f"Network extract, {world['network']}.",
                f"{world['network']}: lanes, timetables and closures for today.",
            )
        )
        lines = [header, rules, "", *self._load_lines(world, clock), ""]
        node_line = "Nodes: " + "; ".join(f"{n['name']} [{n['code']}] ({n['kind']})" for n in nodes) + "."
        lines.append(node_line)
        lines.append("")
        if fmt == "table":
            lines += [
                "| Lane | From | To | Transit (min) | Departures | Carrier |",
                "|---|---|---|---|---|---|",
            ]
            for lane in lanes:
                lines.append(
                    f"| {lane['id']} | {nodes[lane['from']]['code']} | {nodes[lane['to']]['code']} | "
                    f"{lane['transit']} | {deps(lane)} | {lane['carrier']} |"
                )
            lines += ["", "| Closed lane | From | Reopens | Reason |", "|---|---|---|---|"]
            for c in closures:
                lines.append(f"| {c['lane']} | {clock(c['start'])} | {clock(c['end'])} | {c['reason']} |")
        elif fmt == "log":
            for lane in lanes:
                lines.append(
                    f"LANE {lane['id']} {nodes[lane['from']]['code']}>{nodes[lane['to']]['code']} "
                    f"transit={lane['transit']} departs={json.dumps(deps(lane), ensure_ascii=False)} "
                    f"carrier={lane['carrier']}"
                )
            for c in closures:
                lines.append(
                    f"CLOSURE {c['lane']} from={clock(c['start'])} reopen={clock(c['end'])} "
                    f"reason={json.dumps(c['reason'])}"
                )
        else:
            for lane in lanes:
                when = (
                    "leaves whenever a load is ready"
                    if lane["departures"] is None
                    else f"departs at {deps(lane)}"
                )
                lines.append(
                    f"Lane {lane['id']} runs from {nodes[lane['from']]['name']} to {nodes[lane['to']]['name']} in "
                    f"{lane['transit']} min and {when} ({lane['carrier']})."
                )
            lines.append("")
            for c in closures:
                lines.append(
                    f"Lane {c['lane']} is closed from {clock(c['start'])} until {clock(c['end'])} ({c['reason']})."
                )
        return "\n".join(lines), fmt


def _gap(t: int | None, gold: int) -> float:
    """Minutes ``t`` is after the gold's arrival; infinite when ``t`` never arrives."""
    return math.inf if t is None else t - gold


def _hash(text: str) -> int:
    value = 2166136261
    for ch in text.encode():
        value = ((value ^ ch) * 16777619) & 0xFFFFFFFF
    return value


GENERATOR = NetworkReachGenerator()
