"""G04 route_opt: small vehicle-routing problems with time windows, solved exactly.

A world is one delivery shift: a depot, 3-6 stops with delivery windows and service times, a
travel-time matrix in minutes, a departure time, a shift end, 3-5 candidate stop orders ("plans")
and, for some worlds, an add-on stop to insert into a fixed route. Questions:

- ``best`` (choice): the feasible plan with the shortest total time, or ``none``
- ``back`` (noul): does a named plan return to the depot by shift end
- ``slot`` (choice): the best insertion position for the add-on stop, or ``none``

The gold rules are specified in ``specs/families/route_opt.md``.
"""

from __future__ import annotations

import json
import math
import random
from itertools import permutations
from typing import Any

from s1bench.gens.base import FamilySpec, Generator, Rendered
from s1bench.schema import Answer, Format, Regime

MAX_TRIES = 400

CARRIERS = (
    "Transports Boréal",
    "Messagerie Fleuve-Bleu",
    "Livraisons Cap-Rouge",
    "Camionnage Haute-Côte",
    "Express Val-Morin",
    "Distribution Pointe-Grise",
    "Courrier Rivière-Noire",
    "Fret Bois-Francs",
    "Logistique Anse-Claire",
    "Cargo Mont-Orignal",
)
DEPOTS = (
    "Dépôt Rive-Nord",
    "Centre de tri Lachenaie",
    "Quai 4 Saint-Laurent",
    "Entrepôt des Érables",
    "Plateforme Carignan",
    "Dépôt Sainte-Rose",
    "Centre Beauport-Est",
    "Terminal Chaudière",
)
TOWNS = (
    "Laval",
    "Terrebonne",
    "Joliette",
    "Repentigny",
    "Boisbriand",
    "Mirabel",
    "Saint-Jérôme",
    "Blainville",
    "Mascouche",
    "Longueuil",
    "Brossard",
    "Chambly",
    "Saint-Hyacinthe",
    "Granby",
    "Sorel-Tracy",
    "Beloeil",
    "Varennes",
    "Lévis",
    "Beauport",
    "Charlesbourg",
    "Trois-Rivières",
    "Drummondville",
    "Victoriaville",
    "Sherbrooke",
    "Magog",
    "Shawinigan",
    "L'Assomption",
    "Vaudreuil",
    "Châteauguay",
    "Saint-Eustache",
    "Sainte-Julie",
    "Boucherville",
    "Rawdon",
    "Lavaltrie",
    "Berthierville",
    "Contrecoeur",
)
BUSINESSES = (
    "Fromagerie",
    "Quincaillerie",
    "Pharmacie",
    "Boulangerie",
    "Érablière",
    "Clinique vétérinaire",
    "Épicerie",
    "Atelier",
    "Fleuriste",
    "Librairie",
    "Brasserie",
    "Coopérative",
)
SURNAMES = (
    "Thibodeau",
    "Lachance",
    "Bérubé",
    "Desrosiers",
    "Fortier",
    "Gauvreau",
    "Lemieux",
    "Paquin",
    "Rioux",
    "Sirois",
    "Tremblay-Roy",
    "Vachon",
    "Ouellet",
    "Brisebois",
    "Cloutier",
    "Dufresne",
)
DRIVERS = ("Mireille", "Étienne", "Josée", "Karim", "Annie", "Rémi", "Sophie", "Luc", "Nadia", "Yannick")

# Option ids. "none" sits between the two halves of each pool in sorted order, so the gold's
# position in Clef's sorted option order can be set by choosing how many ids sort before "none".
NONE_ID = "none"
PLAN_BEFORE = ("alder", "aspen", "birch", "cedar", "cherry", "elm", "fir", "hazel", "juniper", "larch")
PLAN_AFTER = ("oak", "pine", "poplar", "rowan", "spruce", "sumac", "tamarack", "willow")
SLOT_BEFORE = ("anse", "baie", "cap", "coteau", "delta", "falaise", "gorge", "halte", "ilot", "jetee")
SLOT_AFTER = ("pointe", "quai", "rade", "rive", "sentier", "tertre", "val", "verger")

PLAN_WORDS = ("plan", "route", "run", "tour")

QIDS = {"best": "best", "back": "back", "slot": "slot"}

BEST_TEMPLATES = (
    "Which {w} meets every delivery window with the shortest total time? Choose none if no {w} meets them all.",
    "Pick the fastest {w}, departure to depot return, among those that hit every window; none if no {w} qualifies.",
    "Among {w}s arriving within every delivery window, which has the lowest total minutes? If no {w} does, answer none.",
)
BACK_TEMPLATES = (
    "Does {w} {pid} get back to the depot by the end of the shift?",
    "Is {w} {pid} back at the depot no later than shift end?",
    "Will the truck on {w} {pid} return to the depot at or before shift end?",
)
SLOT_TEMPLATES = (
    "Where should the {x} add-on go in the fixed route to keep every window and minimise total time? Choose none if no position works.",
    "Which insertion point for the {x} add-on meets all windows with the least total time? Answer none if no point keeps every window.",
    "Insert the {x} add-on into the fixed route: which position gives the shortest total time with every window met, or none?",
)
NONE_PLAN_TEXT = ("No {w} meets every window", "None of the {w}s qualifies", "Every {w} misses a window")
NONE_SLOT_TEXT = (
    "No position keeps every window",
    "None of the positions works",
    "Every position breaks a window",
)

RULES = (
    "Rules: the truck leaves the depot at the departure time. Arriving before a window opens means waiting "
    "until it opens; a stop is on time when the truck arrives at or before the window closes. Service takes the "
    "listed minutes. A late truck still delivers and carries on. Total time runs from departure until the truck "
    "is back at the depot, waits and service included. The shift end is not a delivery window.",
    "How we count: early trucks wait for the window to open; arriving at the closing minute or earlier counts as "
    "on time, later is a miss (the delivery still happens). Each stop takes its service minutes. A {w}'s total "
    "is departure to depot return including driving, waiting and service. Shift end only limits the return, not "
    "the windows.",
    "Dispatch conventions — wait at the door if you are early; on-time means arrival no later than the window's "
    "close; late arrivals are still unloaded before moving on; service minutes as listed; total minutes = depot "
    "departure to depot return, waiting included. Shift end is a separate limit on the return.",
)


def hhmm(t: int) -> str:
    return f"{t // 60:02d}:{t % 60:02d}"


def hhmm12(t: int) -> str:
    h, m = divmod(t, 60)
    suffix = "a.m." if h < 12 else "p.m."
    return f"{(h - 1) % 12 + 1}:{m:02d} {suffix}"


# --------------------------------------------------------------------------------------------
# Simulation (the gold logic)
# --------------------------------------------------------------------------------------------


def node_info(world: dict[str, Any], node: int) -> dict[str, Any]:
    """Node 1..N are ``stops``; node N+1 is the add-on stop."""
    stops = world["stops"]
    if 1 <= node <= len(stops):
        return stops[node - 1]
    if node == len(stops) + 1 and world.get("add_on"):
        return world["add_on"]
    raise ValueError(f"node {node} is not a stop")


def simulate(world: dict[str, Any], order: list[int]) -> dict[str, Any]:
    """Drive ``order`` from the depot and back; report arrivals, waits, misses and totals."""
    travel = world["travel"]
    t = world["depart"]
    prev = 0
    legs: list[dict[str, Any]] = []
    waited = 0
    for node in order:
        info = node_info(world, node)
        arrive = t + travel[prev][node]
        start = max(arrive, info["open"])
        wait = start - arrive
        waited += wait
        legs.append(
            {
                "node": node,
                "arrive": arrive,
                "wait": wait,
                "late": max(0, arrive - info["close"]),
                "on_time": arrive <= info["close"],
            }
        )
        t = start + info["service"]
        prev = node
    back = t + travel[prev][0]
    return {
        "legs": legs,
        "back": back,
        "total": back - world["depart"],
        "waited": waited,
        "feasible": all(leg["on_time"] for leg in legs),
    }


def slot_order(world: dict[str, Any], pos: int) -> list[int]:
    add_node = len(world["stops"]) + 1
    route = list(world["add_on"]["route"])
    return [*route[:pos], add_node, *route[pos:]]


def plan_by_id(world: dict[str, Any], plan_id: str) -> dict[str, Any]:
    for plan in world["plans"]:
        if plan["id"] == plan_id:
            return plan
    raise KeyError(plan_id)


def _best_plan(world: dict[str, Any]) -> str:
    feasible = []
    for plan in world["plans"]:
        sim = simulate(world, plan["order"])
        if sim["feasible"]:
            feasible.append((sim["total"], plan["id"]))
    if not feasible:
        return NONE_ID
    return min(feasible)[1]


def _best_slot(world: dict[str, Any]) -> str:
    add_on = world["add_on"]
    feasible = []
    for slot in add_on["slots"]:
        sim = simulate(world, slot_order(world, slot["pos"]))
        if sim["feasible"]:
            feasible.append((sim["total"], slot["pos"], slot["id"]))
    if not feasible:
        return NONE_ID
    return min(feasible)[2]


def solve_world(world: dict[str, Any]) -> dict[str, Answer]:
    gold: dict[str, Answer] = {}
    for q in world["questions"]:
        if q["kind"] == "best":
            gold[q["qid"]] = _best_plan(world)
        elif q["kind"] == "back":
            sim = simulate(world, plan_by_id(world, q["plan"])["order"])
            gold[q["qid"]] = sim["back"] <= world["shift_end"]
        elif q["kind"] == "slot":
            gold[q["qid"]] = _best_slot(world)
        else:
            raise ValueError(f"unknown question kind {q['kind']!r}")
    return gold


# --------------------------------------------------------------------------------------------
# Analysis (traps, margins) used for sampling targets, meta and explain
# --------------------------------------------------------------------------------------------

NEAR_TIE_MAX = 3
CLOSE_CALL_MAX = 10


def _ranked(items: list[tuple[str, dict[str, Any]]]) -> dict[str, Any]:
    """Common analysis of a set of labelled simulations (plans or slots)."""
    feasible = sorted((sim["total"], label) for label, sim in items if sim["feasible"])
    out: dict[str, Any] = {"feasible": feasible, "traps": set()}
    if not feasible:
        out["gold"] = None
        out["traps"].add("shortest_but_infeasible")
        return out
    gold_total, gold = feasible[0]
    out["gold"] = gold
    out["gap"] = feasible[1][0] - gold_total if len(feasible) > 1 else None
    out["tie"] = len(feasible) > 1 and feasible[1][0] == gold_total
    if any(not sim["feasible"] and sim["total"] < gold_total for _, sim in items):
        out["traps"].add("shortest_but_infeasible")
    if out["gap"] is not None and out["gap"] <= NEAR_TIE_MAX:
        out["traps"].add("near_tie")
    sims = dict(items)
    gold_busy = gold_total - sims[gold]["waited"]
    if any(
        sim["feasible"] and label != gold and sim["total"] - sim["waited"] < gold_busy for label, sim in items
    ):
        out["traps"].add("waiting_for_window_opening")
    return out


def analyse(world: dict[str, Any]) -> dict[str, Any]:
    plan_sims = [(p["id"], simulate(world, p["order"])) for p in world["plans"]]
    result: dict[str, Any] = {"plans": dict(plan_sims), "traps": set(), "q": {}}
    for q in world["questions"]:
        if q["kind"] == "best":
            info = _ranked(plan_sims)
        elif q["kind"] == "back":
            sim = dict(plan_sims)[q["plan"]]
            margin = world["shift_end"] - sim["back"]
            info = {"margin": margin, "traps": set(), "sim": sim}
            if abs(margin) <= CLOSE_CALL_MAX:
                info["traps"].add("shift_end_return")
            if sim["waited"] and (margin >= 0) != (margin + sim["waited"] >= 0):
                info["traps"].add("waiting_for_window_opening")
        else:
            slot_sims = [
                (s["id"], simulate(world, slot_order(world, s["pos"]))) for s in world["add_on"]["slots"]
            ]
            info = _ranked(slot_sims)
            info["sims"] = dict(slot_sims)
        result["q"][q["kind"]] = info
        result["traps"] |= info["traps"]
    return result


# --------------------------------------------------------------------------------------------
# Generator
# --------------------------------------------------------------------------------------------


def _round5(t: float, up: bool) -> int:
    return int(math.ceil(t / 5) * 5) if up else int(math.floor(t / 5) * 5)


def _spread(index: int, offset: float, k: int) -> int:
    """Target rank in 0..k-1 from a golden-ratio sequence: equidistributed over indices and not
    locked to ``index`` modulo small numbers (which the scenario cycle uses)."""
    return int(((index * 0.6180339887498949 + offset) % 1.0) * k)


def _sorted_ids(
    rng: random.Random, before: tuple[str, ...], after: tuple[str, ...], n: int, none_rank: int
) -> list[str]:
    """``n`` ids plus "none", sorted, with "none" at ``none_rank``."""
    ids = rng.sample(before, none_rank) + rng.sample(after, n - none_rank) + [NONE_ID]
    ids.sort()
    assert ids.index(NONE_ID) == none_rank
    return ids


def _assign_ids(
    rng: random.Random,
    labels: list[str],
    gold: str | None,
    rank: int | None,
    before: tuple[str, ...],
    after: tuple[str, ...],
) -> dict[str, str]:
    """Map provisional labels to final option ids so the gold lands at ``rank`` in sorted order.

    ``gold`` None means the gold is "none". ``rank`` None means no target (question not asked).
    """
    n = len(labels)
    k = n + 1
    if rank is None:
        none_rank = rng.randrange(k)
    elif gold is None:
        none_rank = rank
    else:
        none_rank = rng.choice([q for q in range(k) if q != rank])
    ids = _sorted_ids(rng, before, after, n, none_rank)
    free = [i for i in ids if i != NONE_ID]
    mapping: dict[str, str] = {}
    if gold is not None and rank is not None:
        mapping[gold] = ids[rank]
        free.remove(ids[rank])
    rng.shuffle(free)
    for label in labels:
        if label not in mapping:
            mapping[label] = free.pop()
    return mapping


class RouteOptGenerator(Generator):
    spec = FamilySpec(
        code="G04",
        name="route_opt",
        version=1,
        domain="transportation",
        title="Small VRP with time windows: best feasible plan, shift-end return, insertion point",
        skills=("route_feasibility", "time_arithmetic"),
        default_count=180,
    )

    # ---- sampling -------------------------------------------------------------------------

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        scenario = ("control", "shortest", "tie", "free")[index % 4]
        want_none = index % 8 == 5
        want_slot_none = index % 8 == 7
        back_true = (index // 4 + index // 8) % 2 == 0
        world: dict[str, Any] | None = None
        fallback: dict[str, Any] | None = None
        for _ in range(MAX_TRIES):
            draft = self._draw(rng, scenario, want_none, want_slot_none, back_true)
            if draft is None:
                continue
            fallback = draft
            if self._fits(draft, scenario, want_none, want_slot_none):
                world = draft
                break
        if world is None:
            if fallback is None:  # pragma: no cover - the draw succeeds within a few tries
                raise RuntimeError("route_opt: could not draw a valid world")
            world = fallback
        return self._finalise(rng, world, index)

    def _fits(self, world: dict[str, Any], scenario: str, want_none: bool, want_slot_none: bool) -> bool:
        a = analyse(world)
        kinds = {q["kind"] for q in world["questions"]}
        if "best" in kinds and (a["q"]["best"]["gold"] is None) != want_none:
            return False
        if "slot" in kinds and (a["q"]["slot"]["gold"] is None) != want_slot_none:
            return False
        if scenario == "control":
            return not a["traps"]
        if scenario == "shortest":
            return "shortest_but_infeasible" in a["traps"]
        if scenario == "tie":
            return "near_tie" in a["traps"]
        return True

    def _draw(
        self, rng: random.Random, scenario: str, want_none: bool, want_slot_none: bool, back_true: bool
    ) -> dict[str, Any] | None:
        n = rng.randint(3, 6)
        combos: list[tuple[str, ...]] = [
            ("best",),
            ("back",),
            ("slot",),
            ("best", "back"),
            ("best", "slot"),
            ("back", "slot"),
            ("best", "back", "slot"),
        ]
        if want_none:
            combos = [c for c in combos if "best" in c]
        elif want_slot_none:
            combos = [c for c in combos if "slot" in c]
        elif scenario in ("shortest", "tie"):
            combos = [c for c in combos if "best" in c or "slot" in c]
        kinds = list(rng.choice(combos))
        rng.shuffle(kinds)
        has_slot = "slot" in kinds

        towns = rng.sample(TOWNS, n + (1 if has_slot else 0))
        names = rng.sample(SURNAMES, len(towns))
        size = n + 1 + (1 if has_slot else 0)
        symmetric = rng.random() < 0.55
        points = [(rng.uniform(0, 60), rng.uniform(0, 60)) for _ in range(size)]
        travel = [[0] * size for _ in range(size)]
        for i in range(size):
            for j in range(i + 1, size):
                dist = math.dist(points[i], points[j])
                base = max(5, round(dist * 0.8 + rng.uniform(3, 9)))
                travel[i][j] = base
                travel[j][i] = base if symmetric else max(5, base + rng.randint(-5, 7))
        depart = rng.randrange(6 * 60, 13 * 60 + 1, 5) + (rng.choice((0, 0, 0, 2, 7, 12)))
        stops = []
        for i in range(n):
            stops.append(
                {
                    "town": towns[i],
                    "name": f"{rng.choice(BUSINESSES)} {names[i]}",
                    "open": 0,
                    "close": 0,
                    "service": rng.randint(5, 30),
                }
            )
        world: dict[str, Any] = {
            "carrier": rng.choice(CARRIERS),
            "depot": rng.choice(DEPOTS),
            "driver": rng.choice(DRIVERS),
            "depart": depart,
            "shift_end": 0,
            "stops": stops,
            "travel": travel,
            "symmetric": symmetric,
            "plans": [],
            "add_on": None,
            "questions": [],
            "style": {},
        }
        # Windows around a reference order's arrival times, so the reference is on time. With an
        # add-on, the reference is the fixed route with the add-on at a target position; the same
        # route without the add-on then arrives no later anywhere, so it is on time too.
        ref = rng.sample(range(1, n + 1), n)
        for stop in stops:
            stop["open"], stop["close"] = 0, 24 * 60
        if has_slot:
            route = ref if rng.random() < 0.7 else rng.sample(range(1, n + 1), n)
            world["add_on"] = {
                "town": towns[n],
                "name": f"{rng.choice(BUSINESSES)} {names[n]}",
                "open": 0,
                "close": 24 * 60,
                "service": rng.randint(5, 25),
                "route": route,
                "slots": [{"id": f"s{p}", "pos": p} for p in range(n + 1)],
            }
            window_order = slot_order(world, rng.randrange(n + 1))
        else:
            window_order = ref
        for leg in simulate(world, window_order)["legs"]:
            info = node_info(world, leg["node"])
            arrive = leg["arrive"]
            info["close"] = _round5(arrive + rng.uniform(0, 50), up=True)
            info["open"] = min(info["close"] - 15, _round5(arrive - rng.uniform(-20, 90), up=False))
        all_orders = list(permutations(range(1, n + 1)))
        m = rng.randint(3, min(5, len(all_orders)))
        if want_none:
            orders = [list(o) for o in rng.sample(all_orders, m)]
        else:
            others = [list(o) for o in all_orders if list(o) != ref]
            orders = [ref, *rng.sample(others, m - 1)]
            rng.shuffle(orders)
        world["plans"] = [{"id": f"p{i}", "order": o} for i, o in enumerate(orders)]

        returns = [simulate(world, p["order"])["back"] for p in world["plans"]]
        questions: list[dict[str, Any]] = []
        for kind in kinds:
            q: dict[str, Any] = {"qid": QIDS[kind], "kind": kind}
            if kind == "back":
                pick = rng.randrange(len(world["plans"]))
                q["plan"] = world["plans"][pick]["id"]
                back = returns[pick]
                lo = CLOSE_CALL_MAX + 1 if scenario == "control" else 0
                if back_true:
                    if rng.random() < 0.12 and scenario != "control":
                        shift_end = back  # exact boundary: back at the shift-end minute
                    else:
                        shift_end = _round5(back + rng.uniform(lo, 45), up=True)
                else:
                    if scenario == "control":  # a false answer that ignoring waits would not flip
                        lo = max(lo, simulate(world, world["plans"][pick]["order"])["waited"] + 1)
                    shift_end = _round5(back - rng.uniform(max(lo, 1), max(lo, 1) + 40), up=False)
                    if shift_end >= back:
                        shift_end -= 5
                world["shift_end"] = shift_end
            questions.append(q)
        if "back" not in kinds:
            world["shift_end"] = _round5(max(returns) + rng.uniform(-30, 90), up=True)
        world["questions"] = questions
        if not world["depart"] < world["shift_end"] < 24 * 60 or max(returns) >= 23 * 60 + 59:
            return None
        if has_slot:
            for s in world["add_on"]["slots"]:
                if simulate(world, slot_order(world, s["pos"]))["back"] >= 23 * 60 + 59:
                    return None

        a = analyse(world)
        # No exact ties for the decisive choice (the tie-break exists in the spec but is never needed).
        for kind in ("best", "slot"):
            if kind in a["q"] and a["q"][kind].get("tie"):
                return None
        return world

    def _finalise(self, rng: random.Random, world: dict[str, Any], index: int) -> dict[str, Any]:
        """Assign neutral option ids (gold rank balanced by ``index``) and rendering style."""
        a = analyse(world)
        kinds = [q["kind"] for q in world["questions"]]
        n_plans = len(world["plans"])
        best_rank = _spread(index, 0.0, n_plans + 1) if "best" in kinds else None
        best_gold = a["q"]["best"]["gold"] if "best" in kinds else None
        plan_map = _assign_ids(
            rng, [p["id"] for p in world["plans"]], best_gold, best_rank, PLAN_BEFORE, PLAN_AFTER
        )
        for plan in world["plans"]:
            plan["id"] = plan_map[plan["id"]]
        for q in world["questions"]:
            if q["kind"] == "back":
                q["plan"] = plan_map[q["plan"]]
        if world["add_on"]:
            slots = world["add_on"]["slots"]
            slot_rank = _spread(index, 0.5, len(slots) + 1) if "slot" in kinds else None
            slot_gold = a["q"]["slot"]["gold"] if "slot" in kinds else None
            slot_map = _assign_ids(
                rng, [s["id"] for s in slots], slot_gold, slot_rank, SLOT_BEFORE, SLOT_AFTER
            )
            for s in slots:
                s["id"] = slot_map[s["id"]]
        world["style"] = {
            "word": rng.choice(PLAN_WORDS),
            "best": rng.randrange(len(BEST_TEMPLATES)),
            "back": rng.randrange(len(BACK_TEMPLATES)),
            "slot": rng.randrange(len(SLOT_TEMPLATES)),
            "none": rng.randrange(len(NONE_PLAN_TEXT)),
        }
        return world

    # ---- gold -------------------------------------------------------------------------------

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        return solve_world(world)

    def explain(self, world: dict[str, Any]) -> str | None:
        a = analyse(world)
        parts: list[str] = []
        for q in world["questions"]:
            info = a["q"][q["kind"]]
            if q["kind"] == "best":
                if info["gold"] is None:
                    parts.append("best: every plan misses a window, so none")
                else:
                    total = info["feasible"][0][0]
                    shorter = [
                        f"{pid} {sim['total']} min misses a window"
                        for pid, sim in a["plans"].items()
                        if not sim["feasible"] and sim["total"] < total
                    ]
                    runner = f", next feasible {info['gap']} min longer" if info["gap"] is not None else ""
                    bait = f" ({'; '.join(shorter)})" if shorter else ""
                    parts.append(
                        f"best: {info['gold']} is the shortest on-time plan at {total} min{runner}{bait}"
                    )
            elif q["kind"] == "back":
                sim = info["sim"]
                parts.append(
                    f"back: {q['plan']} returns {hhmm(sim['back'])} vs shift end {hhmm(world['shift_end'])} "
                    f"(margin {info['margin']} min)"
                )
            else:
                if info["gold"] is None:
                    parts.append("slot: no insertion position keeps every window, so none")
                else:
                    total = info["feasible"][0][0]
                    parts.append(f"slot: {info['gold']} gives {total} min with every window met")
        traps = sorted(a["traps"])
        return "; ".join(parts) + (f"; traps: {', '.join(traps)}" if traps else "; control")

    # ---- rendering --------------------------------------------------------------------------

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        a = analyse(world)
        traps = sorted(a["traps"])
        questions = self._questions(world)
        if regime == "fair":
            state, fmt = self._fair_state(world, a, rng)
        else:
            state, fmt = self._stress_state(world, rng)
        n = len(world["stops"])
        difficulty = (1 if regime == "fair" else 2) + len(traps)
        if regime != "fair" and n >= 5:
            difficulty += 1
        difficulty = max(1, min(5, difficulty))
        skills = ["insertion_heuristic"] if world["add_on"] else []
        if regime != "fair":
            skills.append("matrix_lookup")
        return Rendered(
            request={"state": state, "questions": questions},
            format=fmt,
            difficulty=difficulty,
            traps=traps,
            skills=skills,
            control=not traps,
        )

    # questions are identical across regimes: they depend on the world only
    def _questions(self, world: dict[str, Any]) -> dict[str, Any]:
        style = world["style"]
        w = style["word"]
        out: dict[str, Any] = {}
        for q in world["questions"]:
            if q["kind"] == "best":
                criteria = {p["id"]: f"{w.capitalize()} {p['id']}" for p in world["plans"]}
                criteria[NONE_ID] = NONE_PLAN_TEXT[style["none"]].format(w=w)
                out[q["qid"]] = {
                    "type": "choice",
                    "instructions": BEST_TEMPLATES[style["best"]].format(w=w),
                    "criteria": dict(sorted(criteria.items(), key=lambda kv: _stable_key(kv[0], world))),
                }
            elif q["kind"] == "back":
                out[q["qid"]] = {
                    "type": "noul",
                    "instructions": BACK_TEMPLATES[style["back"]].format(w=w, pid=q["plan"]),
                }
            else:
                add_on = world["add_on"]
                criteria = {s["id"]: self._slot_text(world, s["pos"]) for s in add_on["slots"]}
                criteria[NONE_ID] = NONE_SLOT_TEXT[style["none"]]
                out[q["qid"]] = {
                    "type": "choice",
                    "instructions": SLOT_TEMPLATES[style["slot"]].format(x=add_on["town"]),
                    "criteria": dict(sorted(criteria.items(), key=lambda kv: _stable_key(kv[0], world))),
                }
        return out

    def _slot_text(self, world: dict[str, Any], pos: int) -> str:
        route = world["add_on"]["route"]
        before = "the depot" if pos == 0 else world["stops"][route[pos - 1] - 1]["town"]
        after = "the depot" if pos == len(route) else world["stops"][route[pos] - 1]["town"]
        return f"Between {before} and {after}"

    def _town(self, world: dict[str, Any], node: int) -> str:
        return "depot" if node == 0 else node_info(world, node)["town"]

    def _seq(self, world: dict[str, Any], order: list[int], arrow: str = " → ") -> str:
        return arrow.join(["depot", *(self._town(world, x) for x in order), "depot"])

    def _window(self, info: dict[str, Any], clock: Any = hhmm) -> str:
        sep = "-" if clock is hhmm else " to "
        return f"{clock(info['open'])}{sep}{clock(info['close'])}"

    # ---- fair -------------------------------------------------------------------------------

    def _check_text(self, world: dict[str, Any], sim: dict[str, Any]) -> str:
        misses = []
        waits = []
        for leg in sim["legs"]:
            info = node_info(world, leg["node"])
            if not leg["on_time"]:
                misses.append(
                    f"reaches {info['town']} {hhmm(leg['arrive'])}, window closes {hhmm(info['close'])} "
                    f"({leg['late']} min late)"
                )
            if leg["wait"]:
                waits.append(f"waits {leg['wait']} min at {info['town']} for opening")
        text = "; ".join(misses) if misses else "all windows met"
        if waits:
            text += " (" + ", ".join(waits) + ")"
        return text

    def _margin_text(self, world: dict[str, Any], back: int) -> str:
        margin = world["shift_end"] - back
        if margin == 0:
            return "exactly at shift end"
        if margin > 0:
            return f"{margin} min before shift end"
        return f"{-margin} min after shift end"

    def _fair_state(self, world: dict[str, Any], a: dict[str, Any], rng: random.Random) -> tuple[Any, Format]:
        fmt: Format = rng.choice(("prose", "json", "table", "log"))
        w = world["style"]["word"]
        rules = rng.choice(RULES).format(w=w)
        kinds = {q["kind"] for q in world["questions"]}
        plans = []
        for p in world["plans"]:
            sim = a["plans"][p["id"]]
            plans.append(
                {
                    "id": p["id"],
                    "seq": self._seq(world, p["order"]),
                    "total": sim["total"],
                    "check": self._check_text(world, sim),
                    "ok": sim["feasible"],
                    "back": hhmm(sim["back"]),
                    "margin": self._margin_text(world, sim["back"]),
                }
            )
        slots = []
        if world["add_on"] and "slot" in kinds:
            sims = a["q"]["slot"]["sims"]
            for s in sorted(world["add_on"]["slots"], key=lambda s: s["pos"]):
                sim = sims[s["id"]]
                slots.append(
                    {
                        "id": s["id"],
                        "where": "b" + self._slot_text(world, s["pos"])[1:],
                        "total": sim["total"],
                        "check": self._check_text(world, sim),
                        "ok": sim["feasible"],
                    }
                )
        add_on = world["add_on"]
        stops = [
            {"town": s["town"], "name": s["name"], "window": self._window(s), "service_min": s["service"]}
            for s in world["stops"]
        ]
        if fmt == "json":
            state: dict[str, Any] = {
                "carrier": world["carrier"],
                "depot": world["depot"],
                "departure": hhmm(world["depart"]),
                "shift_end": hhmm(world["shift_end"]),
                "rules": rules,
                "stops": stops,
                f"{w}s": {
                    p["id"]: {
                        "sequence": p["seq"],
                        "total_min": p["total"],
                        "window_check": p["check"],
                        "back_at_depot": f"{p['back']} ({p['margin']})",
                    }
                    for p in plans
                },
            }
            if add_on:
                state["add_on"] = {
                    "stop": f"{add_on['name']}, {add_on['town']}",
                    "window": self._window(add_on),
                    "service_min": add_on["service"],
                    "fixed_route": self._seq(world, add_on["route"]),
                }
                if slots:
                    state["add_on"]["positions"] = {
                        s["id"]: {"where": s["where"], "total_min": s["total"], "window_check": s["check"]}
                        for s in slots
                    }
            return state, "json"
        header = rng.choice(
            (
                f"{world['carrier']} — {world['depot']}. Driver {world['driver']} departs {hhmm(world['depart'])}; "
                f"shift ends {hhmm(world['shift_end'])}.",
                f"Shift sheet for {world['driver']} ({world['carrier']}), leaving {world['depot']} at "
                f"{hhmm(world['depart'])}, shift end {hhmm(world['shift_end'])}.",
                f"Departure {hhmm(world['depart'])} from {world['depot']}; the shift closes at "
                f"{hhmm(world['shift_end'])}. Carrier: {world['carrier']}.",
            )
        )
        stop_lines = [
            f"{s['town']} ({s['name']}): window {s['window']}, service {s['service_min']} min" for s in stops
        ]
        lines: list[str] = [header, rules, "", "Stops:", *(f"- {x}" for x in stop_lines)]
        if add_on:
            lines += [
                "",
                f"Add-on request: {add_on['name']}, {add_on['town']}, window {self._window(add_on)}, "
                f"service {add_on['service']} min. Fixed route: {self._seq(world, add_on['route'])}.",
            ]
        lines.append("")
        if fmt == "prose":
            for p in plans:
                lines.append(
                    f"{w.capitalize()} {p['id']} ({p['seq']}) takes {p['total']} min in total and is back at "
                    f"{p['back']}, {p['margin']}; {p['check']}."
                )
            if slots:
                lines.append("")
                lines.append(f"Inserting {add_on['town'] if add_on else ''} into the fixed route:")
                for s in slots:
                    lines.append(f"Position {s['id']} ({s['where']}): {s['total']} min total; {s['check']}.")
        elif fmt == "table":
            lines.append(f"| {w.capitalize()} | Sequence | Total (min) | Back at depot | Window check |")
            lines.append("|---|---|---|---|---|")
            for p in plans:
                lines.append(
                    f"| {p['id']} | {p['seq']} | {p['total']} | {p['back']} ({p['margin']}) | {p['check']} |"
                )
            if slots:
                lines += ["", "| Position | Where | Total (min) | Window check |", "|---|---|---|---|"]
                for s in slots:
                    lines.append(f"| {s['id']} | {s['where']} | {s['total']} | {s['check']} |")
        else:  # log
            stamp = world["depart"] - rng.randint(20, 90)
            for p in plans:
                stamp += rng.randint(0, 2)
                lines.append(
                    f'{hhmm(stamp)} planner {w}={p["id"]} seq="{p["seq"]}" total={p["total"]}min '
                    f'return={p["back"]} ({p["margin"]}) windows="{p["check"]}"'
                )
            for s in slots:
                stamp += rng.randint(0, 2)
                lines.append(
                    f'{hhmm(stamp)} insert pos={s["id"]} where="{s["where"]}" total={s["total"]}min '
                    f'windows="{s["check"]}"'
                )
        return "\n".join(lines), fmt

    # ---- stress -----------------------------------------------------------------------------

    def _stress_state(self, world: dict[str, Any], rng: random.Random) -> tuple[Any, Format]:
        fmt: Format = rng.choice(("prose", "json", "table", "mixed"))
        clock = hhmm12 if rng.random() < 0.3 else hhmm
        w = world["style"]["word"]
        rules = rng.choice(RULES).format(w=w)
        add_on = world["add_on"]
        size = len(world["travel"])
        labels = [self._town(world, i) for i in range(size)]
        labels[0] = "depot"
        travel = world["travel"]
        asym = (
            "Travel times differ by direction (row = from, column = to)."
            if not world["symmetric"]
            else ("Travel times are the same in both directions.")
        )
        if fmt == "json":
            state: dict[str, Any] = {
                "carrier": world["carrier"],
                "depot": world["depot"],
                "departure": clock(world["depart"]),
                "shift_end": clock(world["shift_end"]),
                "rules": rules,
                "stops": [
                    {
                        "town": s["town"],
                        "name": s["name"],
                        "window_open": clock(s["open"]),
                        "window_close": clock(s["close"]),
                        "service_min": s["service"],
                    }
                    for s in world["stops"]
                ],
                "travel_min": {
                    labels[i]: {labels[j]: travel[i][j] for j in range(size) if j != i} for i in range(size)
                },
                "travel_note": asym,
                f"{w}s": {p["id"]: [self._town(world, x) for x in p["order"]] for p in world["plans"]},
                "note": f"Each {w} starts and ends at the depot.",
            }
            if add_on:
                state["add_on"] = {
                    "town": add_on["town"],
                    "name": add_on["name"],
                    "window_open": clock(add_on["open"]),
                    "window_close": clock(add_on["close"]),
                    "service_min": add_on["service"],
                    "fixed_route": [self._town(world, x) for x in add_on["route"]],
                }
            return state, "json"
        header = rng.choice(
            (
                f"{world['carrier']} dispatch, {world['depot']}. Driver {world['driver']} leaves at "
                f"{clock(world['depart'])} (shift end {clock(world['shift_end'])}).",
                f"Depot: {world['depot']} ({world['carrier']}). Wheels up {clock(world['depart'])}, "
                f"shift end {clock(world['shift_end'])}",
            )
        )
        header += "" if header.endswith(".") else "."
        lines: list[str] = [header, rules, ""]
        stop_rows = [*world["stops"], *([add_on] if add_on else [])]
        if fmt in ("table", "mixed"):
            lines += ["| Stop | Customer | Window | Service (min) |", "|---|---|---|---|"]
            for s in stop_rows:
                tag = " (add-on)" if add_on is not None and s is add_on else ""
                lines.append(
                    f"| {s['town']}{tag} | {s['name']} | {self._window(s, clock)} | {s['service']} |"
                )
        else:
            for s in stop_rows:
                tag = " — add-on request" if add_on is not None and s is add_on else ""
                lines.append(
                    f"{s['town']}{tag}: {s['name']}, open {clock(s['open'])} to {clock(s['close'])}, "
                    f"{s['service']} min on site."
                )
        lines += ["", f"Travel minutes. {asym}"]
        if fmt == "table":
            lines.append("| from \\ to | " + " | ".join(labels) + " |")
            lines.append("|---" * (size + 1) + "|")
            for i in range(size):
                cells = ["—" if i == j else str(travel[i][j]) for j in range(size)]
                lines.append(f"| {labels[i]} | " + " | ".join(cells) + " |")
        else:
            legs = []
            for i in range(size):
                for j in range(size):
                    if i == j or (world["symmetric"] and j < i):
                        continue
                    arrow = "<->" if world["symmetric"] else "->"
                    legs.append(f"{labels[i]} {arrow} {labels[j]}: {travel[i][j]}")
            if fmt == "mixed":
                lines.append(json.dumps({"legs": legs}, ensure_ascii=False))
            else:
                lines.append("; ".join(legs) + ".")
        lines.append("")
        lines.append(f"Candidate {w}s (each starts and ends at the depot):")
        for p in world["plans"]:
            lines.append(f"- {w} {p['id']}: " + " → ".join(self._town(world, x) for x in p["order"]))
        if add_on:
            lines.append("")
            lines.append(
                f"Fixed route for the {add_on['town']} add-on: "
                + " → ".join(["depot", *(self._town(world, x) for x in add_on["route"]), "depot"])
            )
        return "\n".join(lines), fmt


def _stable_key(option_id: str, world: dict[str, Any]) -> str:
    """Written option order: a world-seeded shuffle (Clef sorts by id anyway)."""
    salt = str(world["depart"]) + world["carrier"]
    return str(hash_str(salt + option_id))


def hash_str(text: str) -> int:
    value = 2166136261
    for ch in text.encode():
        value = ((value ^ ch) * 16777619) & 0xFFFFFFFF
    return value


GENERATOR = RouteOptGenerator()
