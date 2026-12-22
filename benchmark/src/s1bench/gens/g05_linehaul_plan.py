"""G05 linehaul_plan: linehaul planning decisions, solved exactly.

Each world is one planning decision of one sub-type:

- ``mode``: FTL, LTL or rail; the cheapest option that arrives by the deadline (or ``none``)
- ``consolidate``: put two loads on one trailer or split them (consolidate only if the combined
  load fits and both deadlines hold on the consolidated run)
- ``dispatch``: dispatch now or wait for a late inbound (wait only if it is ready by the dispatch
  deadline and adds at least the threshold of pallets)
- ``crossdock``: the hub with the earliest final delivery among hubs with enough free doors
- ``loading``: the candidate load with the most revenue within the weight and volume caps

Every world asks one choice question plus 1-3 feasibility nouls. The full specification (world
schema and gold rules) is ``specs/families/linehaul_plan.md``.

Traps are decided by naive readers: a trap fires in a world exactly when the reader it describes
answers some asked question differently from the gold.
"""

from __future__ import annotations

import json
import math
import random
from typing import Any

from s1bench.gens.base import FamilySpec, Generator, Rendered, balanced_slot
from s1bench.schema import Answer, Format, Regime

NAME = "linehaul_plan"
SUBTYPES = ("mode", "consolidate", "dispatch", "crossdock", "loading")
CHOICE_QID = {
    "mode": "mode",
    "consolidate": "plan",
    "dispatch": "call",
    "crossdock": "hub",
    "loading": "load",
}
NONE_ID = "none"
WEEK = 7 * 1440
CONTROL_TRIES = 40
RANK_SLOTS = 60  # divisible by every option count (2-6), so gold ranks spread evenly

TRAP_DEADLINE = "cheapest_misses_deadline"
TRAP_FASTEST = "fastest_not_required"
TRAP_CAP = "capacity_just_exceeded"
TRAP_THRESHOLD = "threshold_not_met"
READER_TRAP = {
    "deadline": TRAP_DEADLINE,
    "fastest": TRAP_FASTEST,
    "cap": TRAP_CAP,
    "threshold": TRAP_THRESHOLD,
}
READERS = {
    "mode": ("deadline", "fastest"),
    "consolidate": ("deadline", "cap"),
    "dispatch": ("deadline", "cap", "threshold"),
    "crossdock": ("cap",),
    "loading": ("cap",),
}
SHAPE = {
    "mode": TRAP_DEADLINE,
    "consolidate": TRAP_CAP,
    "dispatch": TRAP_THRESHOLD,
    "crossdock": TRAP_CAP,
    "loading": TRAP_CAP,
}

# Option id pools: every word in the first half sorts before "none", every word in the second after.
POOLS = (
    (
        ("alder", "aspen", "birch", "cedar", "cherry", "elm", "fir", "hazel", "juniper", "larch"),
        ("oak", "pine", "poplar", "rowan", "spruce", "sumac", "tamarack", "willow"),
    ),
    (
        ("agate", "basalt", "cobalt", "garnet", "gneiss", "jasper", "lapis", "marble", "mica"),
        ("obsidian", "onyx", "opal", "quartz", "shale", "slate", "topaz", "zircon"),
    ),
    (
        ("bittern", "crane", "eider", "finch", "grebe", "heron", "junco", "kestrel", "loon", "merlin"),
        ("osprey", "plover", "redpoll", "sparrow", "tern", "veery", "warbler", "wren"),
    ),
)
# Binary option ids, (first meaning, second meaning) -> pairs of ids. Within a pair the ids sort in
# either order, so the gold's sorted position is set by picking the pair.
PAIRS = {
    "consolidate": (
        {"consolidate": "combine", "split": "split"},
        {"consolidate": "merge", "split": "separate"},
        {"consolidate": "one_trailer", "split": "two_trailers"},
        {"consolidate": "together", "split": "apart"},
        {"consolidate": "pool", "split": "divide"},
        {"consolidate": "shared", "split": "individual"},
    ),
    "dispatch": (
        {"now": "go", "wait": "hold"},
        {"now": "depart", "wait": "wait"},
        {"now": "release", "wait": "standby"},
        {"now": "roll", "wait": "hold"},
        {"now": "send", "wait": "delay"},
        {"now": "now", "wait": "later"},
    ),
}

CARRIERS = (
    "Transports Boréal",
    "Camionnage Haute-Côte",
    "Fret Bois-Francs",
    "Express Val-Morin",
    "Messagerie Fleuve-Bleu",
    "Cargo Mont-Orignal",
    "Logistique Anse-Claire",
    "Transport Pointe-Grise",
    "Groupe Rivière-Noire",
    "Lignes Kamouraska",
    "Rail Laurentien",
    "Ferroviaire Côte-Sud",
)
TOWNS = (
    "Laval",
    "Lévis",
    "Rimouski",
    "Sherbrooke",
    "Trois-Rivières",
    "Drummondville",
    "Saguenay",
    "Gatineau",
    "Rouyn-Noranda",
    "Granby",
    "Victoriaville",
    "Matane",
    "Baie-Comeau",
    "Saint-Georges",
    "Thetford Mines",
    "Joliette",
    "Saint-Hyacinthe",
    "Val-d'Or",
    "Sept-Îles",
    "Alma",
    "Magog",
    "Shawinigan",
    "Rivière-du-Loup",
    "Montmagny",
)
SHIPPERS = (
    "Fromagerie Lac-Brûlé",
    "Meubles Saint-Ours",
    "Papeterie Grand-Mère",
    "Érablière Sainte-Odile",
    "Quincaillerie Beaurivage",
    "Brasserie Cap-Chat",
    "Plastiques Val-Jalbert",
    "Acier Rive-Sud",
    "Coopérative Mont-Laurier",
    "Textiles Bécancour",
)
HUBS = (
    "Plateforme Lévis-Est",
    "Quai Lachenaie",
    "Centre Carignan",
    "Terminal Chaudière",
    "Plateforme Bécancour",
    "Centre Sainte-Rose",
    "Quai Beauport-Est",
    "Terminal Saint-Romuald",
    "Centre Pointe-aux-Trembles",
    "Plateforme Mirabel-Nord",
)
MODE_LABEL = {"ftl": "Full truckload (FTL)", "ltl": "Less-than-truckload (LTL)", "rail": "Intermodal rail"}
MODE_SHORT = {"ftl": "FTL", "ltl": "LTL", "rail": "rail"}
DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
DAYS_LONG = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


# --------------------------------------------------------------------------------------------
# Formatting helpers
# --------------------------------------------------------------------------------------------


def clock(t: int, h12: bool = False, long: bool = False) -> str:
    day, minute = divmod(t, 1440)
    h, m = divmod(minute, 60)
    name = (DAYS_LONG if long else DAYS)[day]
    if h12:
        return f"{name} {(h - 1) % 12 + 1}:{m:02d} {'a.m.' if h < 12 else 'p.m.'}"
    return f"{name} {h:02d}:{m:02d}"


def dur(minutes: int) -> str:
    h, m = divmod(abs(minutes), 60)
    if not h:
        return f"{m} min"
    return f"{h} h {m:02d} min" if m else f"{h} h"


def margin_text(value: int, limit: int, what: str) -> str:
    """Time margin of ``value`` against ``limit`` (positive = before)."""
    d = limit - value
    if d == 0:
        return f"exactly at {what}"
    return f"{dur(d)} before {what}" if d > 0 else f"{dur(-d)} after {what}"


def qty_margin(total: int, cap: int, unit: str) -> str:
    d = cap - total
    if d == 0:
        return "exactly at the limit"
    return f"{abs(d):,} {unit} {'under' if d > 0 else 'over'} the limit"


def money(cents: int) -> str:
    return f"${cents // 100:,}.{cents % 100:02d}"


def transit(miles: int, speed: int) -> int:
    """Driving minutes; the generator only draws miles for which this is exact."""
    return miles * 60 // speed


def snap_miles(rng: random.Random, lo: float, hi: float, speed: int) -> int:
    step = speed // math.gcd(speed, 60)
    first = max(step, math.ceil(lo / step) * step)
    last = max(first, int(hi))
    return rng.randrange(first, last + 1, step)


def pick5(rng: random.Random, lo: int, hi: int) -> int:
    """A minute in ``lo..hi``: usually a multiple of 5 when one exists, sometimes any minute (so an
    exact-boundary deadline, which falls on an arbitrary minute, does not stand out)."""
    start = math.ceil(lo / 5) * 5
    if start <= hi and rng.random() < 0.65:
        return rng.randrange(start, hi + 1, 5)
    return rng.randint(lo, hi)


def limit_for(rng: random.Random, arrive: int, ok: bool, exact_p: float = 0.15, slack: int = 240) -> int:
    """A deadline that ``arrive`` meets (``ok``, inclusive) or misses."""
    if ok:
        if rng.random() < exact_p:
            return arrive
        return pick5(rng, arrive, arrive + slack)
    return pick5(rng, arrive - slack, arrive - 1)


# --------------------------------------------------------------------------------------------
# Gold logic (shared with the naive readers)
# --------------------------------------------------------------------------------------------


def mode_cost(world: dict[str, Any], opt: dict[str, Any]) -> int:
    if opt["rate_unit"] == "mile":
        base = opt["rate_cents"] * opt["miles"]
    else:
        base = opt["rate_cents"] * world["weight_lb"] // 100
    return max(base, opt["min_cents"]) + opt["fixed_cents"]


def mode_arrival(opt: dict[str, Any]) -> int:
    return opt["depart"] + transit(opt["miles"], opt["speed_mph"]) + opt["handling_min"]


def consolidated_arrivals(world: dict[str, Any]) -> tuple[int, int]:
    first = world["depart"] + transit(world["leg_miles"][0], world["speed_mph"])
    second = first + world["unload_min"] + transit(world["leg_miles"][1], world["speed_mph"])
    return first, second


def within(total: int, cap: int, tolerant: bool) -> bool:
    """A weight or volume limit; the capacity reader accepts up to 3% over."""
    return total * 100 <= cap * 103 if tolerant else total <= cap


def inbound_ready(world: dict[str, Any]) -> int:
    inbound = world["inbound"]
    return inbound["depart"] + transit(inbound["miles"], inbound["speed_mph"]) + world["transfer_min"]


def hub_times(world: dict[str, Any], hub: dict[str, Any]) -> tuple[int, int, int]:
    """(arrival at the hub, door start, final delivery)."""
    arrive = world["depart"] + transit(hub["in_miles"], hub["speed_mph"])
    start = max(arrive, hub["door_open"])
    final = start + hub["handling_min"] + transit(hub["out_miles"], hub["speed_mph"])
    return arrive, start, final


def door_ok(world: dict[str, Any], hub: dict[str, Any], tolerant: bool) -> bool:
    need = world["doors_needed"]
    free = hub["doors_free"]
    if tolerant:
        return free >= need - 1 and free >= 1
    return free >= need


def shipment_revenue(shipment: dict[str, Any]) -> int:
    return shipment["rate_cents"] * shipment["weight_lb"] // 100


def candidate_totals(world: dict[str, Any], cand: dict[str, Any]) -> tuple[int, int, int]:
    by_ref = {s["ref"]: s for s in world["shipments"]}
    items = [by_ref[r] for r in cand["items"]]
    return (
        sum(s["weight_lb"] for s in items),
        sum(s["cuft"] for s in items),
        sum(shipment_revenue(s) for s in items),
    )


def candidate_fits(world: dict[str, Any], cand: dict[str, Any], tolerant: bool) -> bool:
    w, v, _ = candidate_totals(world, cand)
    return within(w, world["cap_lb"], tolerant) and within(v, world["cap_cuft"], tolerant)


def evaluate(world: dict[str, Any], reader: str | None = None) -> dict[str, Answer]:
    """Answers for every asked question, by the gold rules (``reader`` None) or a naive reader.

    Readers: ``deadline`` ignores deadlines in the choice; ``fastest`` picks the earliest option;
    ``threshold`` waits whenever the inbound is ready in time; ``cap`` accepts a capacity limit
    exceeded by a hair (3% of a weight or volume cap, one pallet position or one door) in every
    question.
    """
    st = world["subtype"]
    cap = reader == "cap"
    out: dict[str, Answer] = {}
    for q in world["questions"]:
        kind, qid = q["kind"], q["qid"]
        if st == "mode":
            if kind == "mode":
                out[qid] = _mode_choice(world, reader)
            else:
                opt = next(o for o in world["options"] if o["id"] == q["target"])
                out[qid] = mode_arrival(opt) <= world["deadline"]
        elif st == "consolidate":
            a1, a2 = consolidated_arrivals(world)
            loads = world["loads"]
            fit = within(sum(x["weight_lb"] for x in loads), world["cap_lb"], cap) and sum(
                x["pallets"] for x in loads
            ) <= world["positions"] + (1 if cap else 0)
            t1, t2 = a1 <= loads[0]["deadline"], a2 <= loads[1]["deadline"]
            if kind == "plan":
                ok = fit and (reader == "deadline" or (t1 and t2))
                out[qid] = world["option_ids"]["consolidate" if ok else "split"]
            else:
                out[qid] = {"fit": fit, "first": t1, "second": t2}[kind]
        elif st == "dispatch":
            space = world["positions"] - world["loaded"]
            pallets = world["inbound"]["pallets"]
            room = pallets <= space + (1 if cap else 0)
            added = pallets if room else space
            arrival = inbound_ready(world) <= world["deadline"]
            volume = added >= world["threshold"]
            if kind == "call":
                wait = (arrival or reader == "deadline") and (volume or reader == "threshold")
                out[qid] = world["option_ids"]["wait" if wait else "now"]
            else:
                out[qid] = {"arrival": arrival, "volume": volume, "room": room}[kind]
        elif st == "crossdock":
            if kind == "hub":
                ok = [h for h in world["hubs"] if door_ok(world, h, cap)]
                out[qid] = min(ok, key=lambda h: (hub_times(world, h)[2], h["id"]))["id"] if ok else NONE_ID
            else:
                hub = next(h for h in world["hubs"] if h["id"] == q["target"])
                if kind == "door":
                    out[qid] = door_ok(world, hub, cap)
                else:
                    out[qid] = hub_times(world, hub)[2] <= world["deadline"]
        elif st == "loading":
            if kind == "load":
                ok = [c for c in world["candidates"] if candidate_fits(world, c, cap)]

                def key(c: dict[str, Any]) -> tuple[int, int, str]:
                    w, _, rev = candidate_totals(world, c)
                    return (-rev, w, c["id"])

                out[qid] = min(ok, key=key)["id"] if ok else NONE_ID
            else:
                cand = next(c for c in world["candidates"] if c["id"] == q["target"])
                out[qid] = candidate_fits(world, cand, cap)
        else:
            raise ValueError(f"unknown subtype {st!r}")
    return out


def _mode_choice(world: dict[str, Any], reader: str | None) -> str:
    opts = world["options"]
    if reader == "fastest":
        return min(opts, key=lambda o: (mode_arrival(o), o["id"]))["id"]
    pool = opts if reader == "deadline" else [o for o in opts if mode_arrival(o) <= world["deadline"]]
    if not pool:
        return NONE_ID
    return min(pool, key=lambda o: (mode_cost(world, o), mode_arrival(o), o["id"]))["id"]


def fired_traps(world: dict[str, Any]) -> list[str]:
    gold = evaluate(world)
    return sorted(READER_TRAP[r] for r in READERS[world["subtype"]] if evaluate(world, r) != gold)


# --------------------------------------------------------------------------------------------
# Option ids
# --------------------------------------------------------------------------------------------


def assign_ids(
    rng: random.Random, labels: list[str], gold: str | None, rank: int, pool: tuple[tuple[str, ...], ...]
) -> dict[str, str]:
    """Map provisional labels to option ids so the gold (``None`` = "none") sorts at ``rank``."""
    before, after = pool
    n = len(labels)
    none_rank = rank if gold is None else rng.choice([r for r in range(n + 1) if r != rank])
    ids = rng.sample(before, none_rank) + rng.sample(after, n - none_rank) + [NONE_ID]
    ids.sort()
    free = [i for i in ids if i != NONE_ID]
    mapping: dict[str, str] = {}
    if gold is not None:
        mapping[gold] = ids[rank]
        free.remove(ids[rank])
    rng.shuffle(free)
    for label in labels:
        if label not in mapping:
            mapping[label] = free.pop()
    return mapping


# --------------------------------------------------------------------------------------------
# Generator
# --------------------------------------------------------------------------------------------


class LinehaulPlanGenerator(Generator):
    spec = FamilySpec(
        code="G05",
        name=NAME,
        version=1,
        domain="transportation",
        title="Linehaul planning: mode, consolidation, dispatch, cross-dock and trailer loading",
        skills=("linehaul_planning", "constraint_check"),
        default_count=180,
    )

    # ---- sampling -------------------------------------------------------------------------

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        st = SUBTYPES[balanced_slot(NAME, index, len(SUBTYPES), salt="subtype")]
        n_nouls = 1 + balanced_slot(NAME, index, 3, salt="nouls")
        truths = [balanced_slot(NAME, index, 2, salt=f"truth{j}") == 0 for j in range(n_nouls)]
        control = balanced_slot(NAME, index, 5, salt="control") < 2
        u = (balanced_slot(NAME, index, RANK_SLOTS, salt="rank") + 0.5) / RANK_SLOTS
        build = getattr(self, f"_build_{st}")
        world: dict[str, Any] = {}
        for _ in range(CONTROL_TRIES):
            world = build(rng, truths, control)
            if bool(fired_traps(world)) != control:  # labels are fixed; only the scenario is redrawn
                break
        return self._finalise(rng, world, u)

    def _questions_for(self, choice_kind: str, nouls: list[tuple[str, str | None]]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = [{"qid": choice_kind, "kind": choice_kind}]
        for kind, target in nouls:
            q: dict[str, Any] = {"qid": kind, "kind": kind}
            if target is not None:
                q["target"] = target
            out.append(q)
        return out

    def _start(self, rng: random.Random, lo_h: int = 5, hi_h: int = 19) -> int:
        return rng.choice((0, 0, 1)) * 1440 + rng.randrange(lo_h * 60, hi_h * 60, 15)

    # mode ------------------------------------------------------------------------------------

    def _mode_option(
        self, rng: random.Random, oid: str, mode: str, carrier: str, road: int, ready: int
    ) -> dict[str, Any]:
        if mode == "ftl":
            speed = rng.choice((45, 48, 50, 55, 60))
            return {
                "id": oid,
                "mode": mode,
                "carrier": carrier,
                "depart": ready + rng.choice((0, 30, 60, 90, 120)),
                "miles": snap_miles(rng, road * 0.97, road * 1.06, speed),
                "speed_mph": speed,
                "handling_min": rng.choice((30, 45, 60, 90)),
                "rate_cents": rng.randrange(215, 400, 5),
                "rate_unit": "mile",
                "min_cents": 0,
                "fixed_cents": 0,
            }
        if mode == "ltl":
            speed = rng.choice((45, 48, 50))
            return {
                "id": oid,
                "mode": mode,
                "carrier": carrier,
                "depart": ready + rng.choice((60, 90, 120, 180, 240)),
                "miles": snap_miles(rng, road * 1.05, road * 1.3, speed),
                "speed_mph": speed,
                "handling_min": rng.choice((360, 480, 600, 720, 900, 1080)),
                "rate_cents": rng.randrange(900, 3600, 10),
                "rate_unit": "cwt",
                "min_cents": rng.randrange(15000, 45001, 500),
                "fixed_cents": 0,
            }
        speed = rng.choice((25, 30, 32, 35, 40))
        return {
            "id": oid,
            "mode": mode,
            "carrier": carrier,
            "depart": ready + rng.randrange(120, 721, 30),
            "miles": snap_miles(rng, road * 1.1, road * 1.4, speed),
            "speed_mph": speed,
            "handling_min": rng.choice((240, 300, 360, 480, 600)),
            "rate_cents": rng.randrange(105, 195, 5),
            "rate_unit": "mile",
            "min_cents": 0,
            "fixed_cents": rng.randrange(25000, 70001, 500),
        }

    def _build_mode(self, rng: random.Random, truths: list[bool], control: bool) -> dict[str, Any]:
        world: dict[str, Any] = {}
        for attempt in range(200):
            towns = rng.sample(TOWNS, 2)
            world = {
                "subtype": "mode",
                "context": {"shipper": rng.choice(SHIPPERS), "origin": towns[0], "destination": towns[1]},
                "weight_lb": rng.randrange(1500, 42001, 100),
                "deadline": 0,
                "options": [],
                "questions": [],
            }
            road = rng.randint(180, 900)
            ready = self._start(rng)
            world["context"]["ready"] = ready
            modes = ["ftl", "ltl", "rail"]
            if rng.random() < 0.4:
                modes.append(rng.choice(("ftl", "ltl")))
            rng.shuffle(modes)
            carriers = rng.sample(CARRIERS, len(modes))
            world["options"] = [
                self._mode_option(rng, f"o{i}", m, carriers[i], road, ready) for i, m in enumerate(modes)
            ]
            costs = [mode_cost(world, o) for o in world["options"]]
            arrs = [mode_arrival(o) for o in world["options"]]
            if len(set(costs)) < len(costs) or len(set(arrs)) < len(arrs) or max(arrs) > WEEK - 2 * 1440:
                continue
            cheapest = costs.index(min(costs))
            fastest = arrs.index(min(arrs))
            if control and cheapest != fastest and attempt < 150:
                continue
            break
        opts = world["options"]
        k = len(opts)
        n_true = sum(truths)
        lo, hi = n_true, k - (len(truths) - n_true)
        if lo == 0 and not control and rng.random() < 0.3:
            m = 0
        else:
            m = rng.randint(max(lo, 1), hi) if hi >= 1 else 0
        order = sorted(range(k), key=lambda i: mode_arrival(opts[i]))
        arrs = [mode_arrival(o) for o in opts]
        if m == 0:
            first = arrs[order[0]]
            world["deadline"] = pick5(
                rng, min(first - 10, max(first - 300, world["context"]["ready"] + 120)), first - 10
            )
        elif m == k:
            world["deadline"] = limit_for(rng, arrs[order[-1]], True, slack=360)
        else:
            low, high = arrs[order[m - 1]], arrs[order[m]] - 1
            world["deadline"] = low if rng.random() < 0.15 else pick5(rng, low, high)
        on = [opts[i]["id"] for i in order[:m]]
        off = [opts[i]["id"] for i in order[m:]]
        rng.shuffle(on)
        rng.shuffle(off)
        nouls = [("time", on.pop() if t else off.pop()) for t in truths]
        world["questions"] = self._questions_for("mode", nouls)
        return world

    # consolidate -----------------------------------------------------------------------------

    def _build_consolidate(self, rng: random.Random, truths: list[bool], control: bool) -> dict[str, Any]:
        kinds = rng.sample(["fit", "first", "second"], len(truths))
        want = dict(zip(kinds, truths, strict=True))
        for kind in ("first", "second"):
            if kind not in want:
                want[kind] = True if control else rng.random() < 0.6
        if "fit" not in want:
            want["fit"] = (want["first"] and want["second"]) if control else rng.random() < 0.55
        cap = rng.choice((42000, 43000, 44000, 44500, 45000))
        positions = rng.choice((24, 26, 28, 30))
        tol = cap * 3 // 100 // 100 * 100
        just = not control and rng.random() < 0.6
        total_w = cap if rng.random() < 0.15 else cap - rng.randrange(100, 8001, 100)
        total_p = positions - rng.choice((0, 0, 1, 2, 3, 4, 6))
        if not want["fit"]:
            dim = rng.choice(("weight", "pallets", "both"))
            if dim != "pallets":
                over = rng.randrange(100, tol + 1, 100) if just else rng.randrange(tol + 100, cap // 5, 100)
                total_w = cap + over
            if dim != "weight":
                total_p = positions + (1 if just else rng.randint(2, 8))
        w0 = round(total_w * rng.uniform(0.3, 0.7) / 100) * 100
        p0 = max(1, min(total_p - 1, round(total_p * rng.uniform(0.3, 0.7))))
        towns = rng.sample(TOWNS, 3)
        speed = rng.choice((45, 48, 50, 55, 60))
        world: dict[str, Any] = {
            "subtype": "consolidate",
            "context": {"origin": towns[0], "carrier": rng.choice(CARRIERS)},
            "cap_lb": cap,
            "positions": positions,
            "depart": self._start(rng, 4, 16),
            "speed_mph": speed,
            "leg_miles": [snap_miles(rng, 40, 320, speed), snap_miles(rng, 30, 260, speed)],
            "unload_min": rng.choice((30, 45, 60, 75, 90)),
            "loads": [],
            "option_ids": {"consolidate": "c", "split": "s"},
            "questions": [],
        }
        a1, a2 = consolidated_arrivals(world)
        refs = rng.sample(range(10000, 99999), 2)
        shippers = rng.sample(SHIPPERS, 2)
        world["loads"] = [
            {
                "ref": f"BL-{refs[0]}",
                "consignee": shippers[0],
                "town": towns[1],
                "weight_lb": w0,
                "pallets": p0,
                "deadline": limit_for(rng, a1, want["first"]),
            },
            {
                "ref": f"BL-{refs[1]}",
                "consignee": shippers[1],
                "town": towns[2],
                "weight_lb": total_w - w0,
                "pallets": total_p - p0,
                "deadline": limit_for(rng, a2, want["second"]),
            },
        ]
        world["questions"] = self._questions_for("plan", [(k, None) for k in kinds])
        return world

    # dispatch --------------------------------------------------------------------------------

    def _build_dispatch(self, rng: random.Random, truths: list[bool], control: bool) -> dict[str, Any]:
        kinds = rng.sample(["arrival", "volume", "room"], len(truths))
        want = dict(zip(kinds, truths, strict=True))
        if control:
            if "arrival" not in want and "volume" not in want:
                want["arrival"] = want["volume"] = rng.random() < 0.6
            elif "arrival" not in want:
                want["arrival"] = want["volume"]
            elif "volume" not in want:
                want["volume"] = want["arrival"]
        want.setdefault("arrival", rng.random() < 0.6)
        want.setdefault("volume", rng.random() < 0.6)
        want.setdefault("room", rng.random() < 0.5)
        threshold = rng.randint(3, 10)
        just = not control and rng.random() < 0.6
        over = 1 if just else rng.randint(2, 8)
        boundary = rng.random() < 0.2
        if want["room"] and want["volume"]:
            pallets = threshold + (0 if boundary else rng.randint(1, 5))
            space = pallets + rng.randint(0, 6)
        elif want["room"]:
            pallets = rng.randint(1, threshold - 1)
            space = pallets + rng.randint(0, 8)
        elif want["volume"]:
            space = threshold + (0 if boundary else rng.randint(1, 5))
            pallets = space + over
        else:
            space = rng.randint(1, threshold - 1)
            pallets = space + over
        positions = rng.choice((24, 26, 28, 30))
        towns = rng.sample(TOWNS, 3)
        speed = rng.choice((45, 48, 50, 55, 60))
        world: dict[str, Any] = {
            "subtype": "dispatch",
            "context": {
                "terminal": rng.choice(HUBS),
                "destination": towns[0],
                "carrier": rng.choice(CARRIERS),
            },
            "positions": positions,
            "loaded": positions - space,
            "threshold": threshold,
            "deadline": 0,
            "transfer_min": rng.choice((20, 30, 40, 45, 60)),
            "inbound": {
                "origin": towns[1],
                "depart": self._start(rng, 2, 18),
                "miles": snap_miles(rng, 30, 260, speed),
                "speed_mph": speed,
                "pallets": pallets,
            },
            "option_ids": {"now": "n", "wait": "w"},
            "questions": [],
        }
        world["deadline"] = limit_for(rng, inbound_ready(world), want["arrival"], slack=180)
        world["questions"] = self._questions_for("call", [(k, None) for k in kinds])
        return world

    # crossdock -------------------------------------------------------------------------------

    def _build_crossdock(self, rng: random.Random, truths: list[bool], control: bool) -> dict[str, Any]:
        need = rng.choice((1, 2, 2, 3))
        n_hubs = rng.randint(max(2, len(truths)), 4)
        kinds = [rng.choice(("door", "time")) for _ in truths]
        world: dict[str, Any] = {}
        for _ in range(200):
            towns = rng.sample(TOWNS, 2)
            names = rng.sample(HUBS, n_hubs)
            world = {
                "subtype": "crossdock",
                "context": {"origin": towns[0], "destination": towns[1], "carrier": rng.choice(CARRIERS)},
                "doors_needed": need,
                "depart": self._start(rng, 3, 15),
                "deadline": 0,
                "hubs": [],
                "questions": [],
            }
            for i in range(n_hubs):
                speed = rng.choice((45, 48, 50, 55, 60))
                hub = {
                    "id": f"h{i}",
                    "name": names[i],
                    "in_miles": snap_miles(rng, 60, 380, speed),
                    "out_miles": snap_miles(rng, 40, 320, speed),
                    "speed_mph": speed,
                    "door_open": 0,
                    "doors_free": 0,
                    "handling_min": rng.choice((30, 45, 60, 90, 120)),
                }
                arrive = world["depart"] + transit(hub["in_miles"], speed)
                hub["door_open"] = max(
                    0, (arrive + rng.choice((-240, -120, -60, -30, 0, 30, 60, 120, 180))) // 15 * 15
                )
                world["hubs"].append(hub)
            finals = [hub_times(world, h)[2] for h in world["hubs"]]
            if len(set(finals)) == n_hubs and max(finals) < WEEK - 1440:
                break
        hubs = world["hubs"]
        door_true = sum(1 for k, t in zip(kinds, truths, strict=True) if k == "door" and t)
        door_false = sum(1 for k, t in zip(kinds, truths, strict=True) if k == "door" and not t)
        lo, hi = door_true, n_hubs - door_false
        f = 0 if (lo == 0 and rng.random() < 0.25) else rng.randint(max(lo, 1), hi) if hi >= 1 else 0
        ids = [h["id"] for h in hubs]
        rng.shuffle(ids)
        feasible, infeasible = ids[:f], ids[f:]
        for hub in hubs:
            if hub["id"] in feasible:
                hub["doors_free"] = need + (0 if rng.random() < 0.3 else rng.randint(1, 3))
            elif need >= 2 and not control and rng.random() < 0.7:
                hub["doors_free"] = need - 1
            else:
                hub["doors_free"] = rng.randint(0, max(0, need - 2))
        finals = {h["id"]: hub_times(world, h)[2] for h in hubs}
        order = sorted(finals, key=lambda h: finals[h])
        t_true = sum(1 for k, t in zip(kinds, truths, strict=True) if k == "time" and t)
        t_false = sum(1 for k, t in zip(kinds, truths, strict=True) if k == "time" and not t)
        m = rng.randint(t_true, n_hubs - t_false) if "time" in kinds else rng.randint(1, n_hubs)
        if m == 0:
            first = finals[order[0]]
            world["deadline"] = pick5(rng, min(first - 5, max(first - 240, world["depart"] + 90)), first - 5)
        elif m == n_hubs:
            world["deadline"] = limit_for(rng, finals[order[-1]], True)
        else:
            low, high = finals[order[m - 1]], finals[order[m]] - 1
            world["deadline"] = low if rng.random() < 0.15 else pick5(rng, low, high)
        pools = {
            ("door", True): list(feasible),
            ("door", False): list(infeasible),
            ("time", True): order[:m],
            ("time", False): order[m:],
        }
        for pool in pools.values():
            rng.shuffle(pool)
        nouls = [(k, pools[(k, t)].pop()) for k, t in zip(kinds, truths, strict=True)]
        world["questions"] = self._questions_for("hub", nouls)
        return world

    # loading ---------------------------------------------------------------------------------

    def _build_loading(self, rng: random.Random, truths: list[bool], control: bool) -> dict[str, Any]:
        n_true = sum(truths)
        n_false = len(truths) - n_true
        world: dict[str, Any] = {}
        feasible: list[str] = []
        for _ in range(400):
            cap_w0 = rng.choice((42000, 43000, 44000, 45000))
            cap_v0 = rng.choice((3400, 3600, 3800, 4000))
            n = rng.randint(4, 7)
            c = rng.randint(max(3, len(truths)), 5)
            refs = sorted(rng.sample(range(100000, 999999), n))
            shipments = [
                {
                    "ref": f"PRO {r}",
                    "weight_lb": rng.randrange(int(cap_w0 * 0.12) // 100 * 100, int(cap_w0 * 0.42), 100),
                    "cuft": rng.randint(int(cap_v0 * 0.12), int(cap_v0 * 0.42)),
                    "rate_cents": rng.randrange(800, 4201, 10),
                }
                for r in refs
            ]
            subsets: list[list[str]] = []
            while len(subsets) < c:
                size = rng.randint(2, min(4, n - 1))
                pick = sorted(rng.sample([s["ref"] for s in shipments], size))
                if pick not in subsets:
                    subsets.append(pick)
            world = {
                "subtype": "loading",
                "context": {"terminal": rng.choice(HUBS), "carrier": rng.choice(CARRIERS)},
                "cap_lb": cap_w0,
                "cap_cuft": cap_v0,
                "shipments": shipments,
                "candidates": [{"id": f"c{i}", "items": s} for i, s in enumerate(subsets)],
                "questions": [],
            }
            totals = {cd["id"]: candidate_totals(world, cd) for cd in world["candidates"]}
            revenues = [t[2] for t in totals.values()]
            if len(set(revenues)) < c:
                continue
            ratio = {cid: max(t[0] / cap_w0, t[1] / cap_v0) for cid, t in totals.items()}
            ranked = sorted(ratio, key=lambda cid: ratio[cid])
            r = [ratio[cid] for cid in ranked]
            if len(set(r)) < c:
                continue
            lo, hi = n_true, c - n_false
            f = 0 if (hi < 1 or (lo == 0 and rng.random() < 0.2)) else rng.randint(max(lo, 1), hi)
            just = not control and rng.random() < 0.6
            if f == 0:
                s = r[0] * rng.uniform(0.8, 0.96)
            elif f == c:
                s = r[-1] * rng.uniform(1.0, 1.12)
            else:
                low, high = r[f - 1], r[f]
                if just:
                    low = max(low, high / 1.03)
                else:
                    high = min(high, high / 1.035)
                if low >= high:
                    continue
                s = rng.uniform(low, high)
            world["cap_lb"] = math.ceil(cap_w0 * s / 10) * 10
            world["cap_cuft"] = math.ceil(cap_v0 * s)
            if f and rng.random() < 0.15:  # the tightest feasible candidate sits exactly on a cap
                w, v, _ = totals[ranked[f - 1]]
                if w / world["cap_lb"] >= v / world["cap_cuft"]:
                    world["cap_lb"] = w
                else:
                    world["cap_cuft"] = v
            if not (30000 <= world["cap_lb"] <= 52000 and 2800 <= world["cap_cuft"] <= 4600):
                continue
            feasible = [cd["id"] for cd in world["candidates"] if candidate_fits(world, cd, False)]
            if sorted(feasible) == sorted(ranked[:f]):
                break
        infeasible = [cd["id"] for cd in world["candidates"] if cd["id"] not in feasible]
        rng.shuffle(feasible)
        rng.shuffle(infeasible)
        nouls = [("fit", feasible.pop() if t else infeasible.pop()) for t in truths]
        world["questions"] = self._questions_for("load", nouls)
        return world

    # ---- ids, qids, style ---------------------------------------------------------------------

    def _finalise(self, rng: random.Random, world: dict[str, Any], u: float) -> dict[str, Any]:
        st = world["subtype"]
        gold = evaluate(world)[CHOICE_QID[st]]
        if st in PAIRS:
            meaning = next(k for k, v in world["option_ids"].items() if v == gold)
            rank = int(u * 2)
            fits = [p for p in PAIRS[st] if sorted(p.values()).index(p[meaning]) == rank]
            world["option_ids"] = dict(rng.choice(fits))
            mapping: dict[str, str] = {}
        else:
            key = {"mode": "options", "crossdock": "hubs", "loading": "candidates"}[st]
            labels = [o["id"] for o in world[key]]
            rank = int(u * (len(labels) + 1))
            mapping = assign_ids(rng, labels, None if gold == NONE_ID else str(gold), rank, rng.choice(POOLS))
            for o in world[key]:
                o["id"] = mapping[o["id"]]
        for q in world["questions"]:
            if "target" in q:
                q["target"] = mapping[q["target"]]
                q["qid"] = f"{q['kind']}_{q['target']}"
        world["style"] = {
            "choice": rng.randrange(3),
            "noul": rng.randrange(2),
            "header": rng.randrange(3),
            "rules": rng.randrange(2),
            "flip": rng.random() < 0.5,
        }
        return world

    # ---- gold -------------------------------------------------------------------------------

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        return evaluate(world)

    def explain(self, world: dict[str, Any]) -> str | None:
        st = world["subtype"]
        gold = evaluate(world)
        choice = gold[CHOICE_QID[st]]
        if st == "mode":
            parts = []
            for o in world["options"]:
                arr = mode_arrival(o)
                parts.append(
                    f"{o['id']} {MODE_SHORT[o['mode']]} {money(mode_cost(world, o))} "
                    f"{'on time' if arr <= world['deadline'] else 'late'}"
                )
            text = f"mode: {choice} is the cheapest on-time option ({'; '.join(parts)})"
        elif st == "consolidate":
            loads = world["loads"]
            a1, a2 = consolidated_arrivals(world)
            text = (
                f"plan: {choice}; combined {sum(x['weight_lb'] for x in loads):,}/{world['cap_lb']:,} lb, "
                f"{sum(x['pallets'] for x in loads)}/{world['positions']} pallets, first drop margin "
                f"{loads[0]['deadline'] - a1} min, second {loads[1]['deadline'] - a2} min"
            )
        elif st == "dispatch":
            space = world["positions"] - world["loaded"]
            added = min(space, world["inbound"]["pallets"])
            text = (
                f"call: {choice}; inbound ready margin {world['deadline'] - inbound_ready(world)} min, "
                f"adds {added} pallets vs threshold {world['threshold']}"
            )
        elif st == "crossdock":
            parts = [
                f"{h['id']} final {clock(hub_times(world, h)[2])} doors {h['doors_free']}/{world['doors_needed']}"
                for h in world["hubs"]
            ]
            text = f"hub: {choice} is the earliest hub with enough doors ({'; '.join(parts)})"
        else:
            parts = []
            for cd in world["candidates"]:
                rev = candidate_totals(world, cd)[2]
                parts.append(
                    f"{cd['id']} {money(rev)} {'fits' if candidate_fits(world, cd, False) else 'over'}"
                )
            text = f"load: {choice} earns most within caps ({'; '.join(parts)})"
        traps = fired_traps(world)
        return text + (f"; traps: {', '.join(traps)}" if traps else "; control")

    # ---- rendering --------------------------------------------------------------------------

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        st = world["subtype"]
        traps = fired_traps(world)
        fair = regime == "fair"
        fmt: Format = rng.choice(
            ("prose", "json", "table", "log") if fair else ("prose", "json", "table", "mixed")
        )
        h12 = not fair and rng.random() < 0.3
        facts = getattr(self, f"_facts_{st}")(world, fair, h12)
        state = _layout(facts, fmt, rng)
        difficulty = (1 if fair else 2) + len(traps) + (1 if not fair and st in ("mode", "loading") else 0)
        tags = [f"subtype:{st}"]
        if not traps:
            tags.append(f"shape:{SHAPE[st]}")
        return Rendered(
            request={"state": state, "questions": self._questions(world)},
            format=fmt,
            difficulty=max(1, min(5, difficulty)),
            traps=traps,
            skills=[] if fair else ["unit_arithmetic"],
            control=not traps,
            tags=tags,
        )

    def _questions(self, world: dict[str, Any]) -> dict[str, Any]:
        st = world["subtype"]
        style = world["style"]
        out: dict[str, Any] = {}
        for q in world["questions"]:
            kind = q["kind"]
            if kind == CHOICE_QID[st]:
                criteria = self._criteria(world)
                out[q["qid"]] = {
                    "type": "choice",
                    "instructions": CHOICE_TEMPLATES[st][style["choice"]],
                    "criteria": criteria,
                }
            else:
                out[q["qid"]] = {"type": "noul", "instructions": self._noul_text(world, q)}
        return out

    def _criteria(self, world: dict[str, Any]) -> dict[str, Any]:
        st = world["subtype"]
        flip = world["style"]["flip"]
        if st in PAIRS:
            ids = world["option_ids"]
            if st == "consolidate":
                first = world["loads"][0]["ref"]
                items = [
                    (ids["consolidate"], f"Both loads on one trailer, {first} dropped first"),
                    (ids["split"], "Each load on its own trailer, direct"),
                ]
            else:
                items = [
                    (ids["now"], "Dispatch the trailer now, without the inbound"),
                    (ids["wait"], "Hold for the inbound, then dispatch"),
                ]
        elif st == "mode":
            items = [(o["id"], f"{MODE_LABEL[o['mode']]} with {o['carrier']}") for o in world["options"]]
            items.append((NONE_ID, "No option arrives by the deadline"))
        elif st == "crossdock":
            items = [(h["id"], f"Cross-dock at {h['name']}") for h in world["hubs"]]
            items.append((NONE_ID, "No hub has enough free doors"))
        else:
            items = [(c["id"], "Load " + ", ".join(c["items"])) for c in world["candidates"]]
            items.append((NONE_ID, "No candidate fits both caps"))
        if flip:
            items.reverse()
        return dict(items)

    def _noul_text(self, world: dict[str, Any], q: dict[str, Any]) -> str:
        v = world["style"]["noul"]
        kind = q["kind"]
        st = world["subtype"]
        if st == "mode":
            o = next(o for o in world["options"] if o["id"] == q["target"])
            return (
                f"Does option {o['id']} ({MODE_SHORT[o['mode']]}, {o['carrier']}) arrive by the delivery deadline?",
                f"Would option {o['id']}, the {MODE_SHORT[o['mode']]} quote from {o['carrier']}, deliver on time?",
            )[v]
        if st == "consolidate":
            loads = world["loads"]
            texts = {
                "fit": (
                    "Do the two loads together fit within the trailer's weight and pallet limits?",
                    "Would the combined load stay within both the weight limit and the pallet positions?",
                ),
                "first": (
                    f"On the consolidated run, does {loads[0]['ref']} reach {loads[0]['town']} by its deadline?",
                    f"Consolidated, is {loads[0]['ref']} delivered to {loads[0]['town']} on time?",
                ),
                "second": (
                    f"On the consolidated run, does {loads[1]['ref']} reach {loads[1]['town']} by its deadline?",
                    f"Consolidated, is {loads[1]['ref']} delivered to {loads[1]['town']} on time?",
                ),
            }
            return texts[kind][v]
        if st == "dispatch":
            texts = {
                "arrival": (
                    "Is the inbound freight transferred onto the trailer by the dispatch deadline?",
                    "Would the inbound be cross-loaded and ready no later than the dispatch deadline?",
                ),
                "volume": (
                    "Would waiting add at least the threshold number of pallets to the trailer?",
                    "Does the inbound add enough pallets to reach the waiting threshold?",
                ),
                "room": (
                    "Does all of the inbound freight fit in the trailer's remaining pallet positions?",
                    "Is there room on the trailer for every inbound pallet?",
                ),
            }
            return texts[kind][v]
        if st == "crossdock":
            hub = next(h for h in world["hubs"] if h["id"] == q["target"])
            if kind == "door":
                return (
                    f"Does hub {hub['id']} ({hub['name']}) have enough free doors for this transfer?",
                    f"Can {hub['name']} (hub {hub['id']}) give the transfer the doors it needs?",
                )[v]
            return (
                f"Routed through hub {hub['id']} ({hub['name']}), does the freight reach the customer by the appointment?",
                f"Via {hub['name']} (hub {hub['id']}), is the final delivery on time for the appointment?",
            )[v]
        return (
            f"Does candidate {q['target']} stay within both the weight cap and the volume cap?",
            f"Would candidate load {q['target']} fit the trailer's weight and cube limits?",
        )[v]

    # ---- facts per subtype ----------------------------------------------------------------------
    # Each returns {"title", "rules", "globals": [(key, sentence)], "rows_key", "row_noun",
    # "rows": [(id, {label: value})], "extra": optional list of (key, rows) tables}.

    def _facts_mode(self, world: dict[str, Any], fair: bool, h12: bool) -> dict[str, Any]:
        ctx = world["context"]
        style = world["style"]
        title = (
            f"{ctx['shipper']} is booking a shipment from {ctx['origin']} to {ctx['destination']}.",
            f"Lane {ctx['origin']} → {ctx['destination']}: quote comparison for {ctx['shipper']}.",
            f"Booking desk — {ctx['shipper']}, {ctx['origin']} to {ctx['destination']}.",
        )[style["header"]]
        rules = MODE_RULES[style["rules"]]
        if not fair:
            rules += " " + MODE_FORMULA
        glob = [
            ("weight", f"Shipment weight: {world['weight_lb']:,} lb."),
            ("freight_ready", f"Freight ready at the dock {clock(ctx['ready'], h12)}."),
            ("delivery_deadline", f"Delivery deadline: {clock(world['deadline'], h12)}."),
        ]
        rows = []
        for o in world["options"]:
            row: dict[str, str] = {"mode": MODE_LABEL[o["mode"]], "carrier": o["carrier"]}
            if fair:
                arr = mode_arrival(o)
                row["total cost"] = money(mode_cost(world, o))
                row["departs"] = clock(o["depart"])
                row["arrives"] = clock(arr)
                row["versus deadline"] = margin_text(arr, world["deadline"], "the deadline")
            else:
                if o["mode"] == "ltl":
                    row["rate"] = (
                        f"{money(o['rate_cents'])} per cwt (100 lb), minimum charge {money(o['min_cents'])}"
                    )
                elif o["mode"] == "rail":
                    row["rate"] = (
                        f"{money(o['rate_cents'])} per rail mile plus {money(o['fixed_cents'])} drayage"
                    )
                else:
                    row["rate"] = f"{money(o['rate_cents'])} per mile"
                row["departs"] = clock(o["depart"], h12)
                row["distance"] = f"{o['miles']:,} mi"
                row["average speed"] = f"{o['speed_mph']} mph"
                row["handling"] = dur(o["handling_min"]) + (
                    " terminal dwell" if o["mode"] != "ftl" else " stop time"
                )
            rows.append((o["id"], row))
        return {
            "title": title,
            "rules": rules,
            "globals": glob,
            "rows_key": "options",
            "row_noun": "Option",
            "rows": rows,
        }

    def _facts_consolidate(self, world: dict[str, Any], fair: bool, h12: bool) -> dict[str, Any]:
        ctx = world["context"]
        style = world["style"]
        loads = world["loads"]
        title = (
            f"{ctx['carrier']} planner, {ctx['origin']}: two loads could share one trailer.",
            f"Consolidation check at {ctx['origin']} ({ctx['carrier']}).",
            f"From {ctx['origin']}: {loads[0]['ref']} and {loads[1]['ref']}, one trailer or two?",
        )[style["header"]]
        rules = CONS_RULES[style["rules"]]
        if not fair:
            rules += " " + CONS_FORMULA
        glob = [
            (
                "trailer_limits",
                f"Trailer limits: {world['cap_lb']:,} lb and {world['positions']} pallet positions.",
            ),
            (
                "drop_order",
                f"Consolidated run: {ctx['origin']} → {loads[0]['town']} → {loads[1]['town']}, leaving "
                f"{clock(world['depart'], h12)}.",
            ),
        ]
        rows = []
        for x in loads:
            rows.append(
                (
                    x["ref"],
                    {
                        "consignee": f"{x['consignee']}, {x['town']}",
                        "weight": f"{x['weight_lb']:,} lb",
                        "pallets": str(x["pallets"]),
                        "deadline": clock(x["deadline"], h12),
                    },
                )
            )
        a1, a2 = consolidated_arrivals(world)
        if fair:
            tw = sum(x["weight_lb"] for x in loads)
            tp = sum(x["pallets"] for x in loads)
            glob += [
                ("combined_weight", f"Combined weight {tw:,} lb ({qty_margin(tw, world['cap_lb'], 'lb')})."),
                (
                    "combined_pallets",
                    f"Combined pallets {tp} ({qty_margin(tp, world['positions'], 'pallets')}).",
                ),
            ]
            rows[0][1]["consolidated arrival"] = (
                f"{clock(a1)} ({margin_text(a1, loads[0]['deadline'], 'its deadline')})"
            )
            rows[1][1]["consolidated arrival"] = (
                f"{clock(a2)} ({margin_text(a2, loads[1]['deadline'], 'its deadline')})"
            )
        else:
            glob += [
                (
                    "legs",
                    f"Legs: {ctx['origin']} to {loads[0]['town']} {world['leg_miles'][0]} mi, then "
                    f"{loads[0]['town']} to {loads[1]['town']} {world['leg_miles'][1]} mi, at "
                    f"{world['speed_mph']} mph average.",
                ),
                ("unload", f"Unloading at the first drop takes {dur(world['unload_min'])}."),
            ]
        return {
            "title": title,
            "rules": rules,
            "globals": glob,
            "rows_key": "loads",
            "row_noun": "Load",
            "rows": rows,
        }

    def _facts_dispatch(self, world: dict[str, Any], fair: bool, h12: bool) -> dict[str, Any]:
        ctx = world["context"]
        style = world["style"]
        inbound = world["inbound"]
        title = (
            f"{ctx['terminal']}: the trailer for {ctx['destination']} is waiting on a late inbound.",
            f"Dispatch decision, {ctx['carrier']} at {ctx['terminal']} (outbound to {ctx['destination']}).",
            f"Outbound {ctx['destination']} from {ctx['terminal']}: go now or hold for the {inbound['origin']} inbound?",
        )[style["header"]]
        rules = DISPATCH_RULES[style["rules"]].format(t=world["threshold"])
        if not fair:
            rules += " " + DISPATCH_FORMULA
        glob = [
            ("dispatch_deadline", f"Dispatch deadline: {clock(world['deadline'], h12)}."),
            ("threshold", f"Waiting threshold: {world['threshold']} pallets."),
        ]
        space = world["positions"] - world["loaded"]
        if fair:
            ready = inbound_ready(world)
            added = min(space, inbound["pallets"])
            rows = [
                (
                    "trailer",
                    {
                        "open pallet positions": str(space),
                        "status": f"{world['loaded']} of {world['positions']} positions filled",
                    },
                ),
                (
                    "inbound",
                    {
                        "from": inbound["origin"],
                        "pallets": str(inbound["pallets"]),
                        "ready on the dock": f"{clock(ready)} ({margin_text(ready, world['deadline'], 'the dispatch deadline')})",
                        "pallets that would fit": f"{added} (overflow {max(0, inbound['pallets'] - space)})",
                    },
                ),
            ]
        else:
            rows = [
                (
                    "trailer",
                    {"pallet positions": str(world["positions"]), "pallets loaded": str(world["loaded"])},
                ),
                (
                    "inbound",
                    {
                        "from": inbound["origin"],
                        "pallets": str(inbound["pallets"]),
                        "left origin": clock(inbound["depart"], h12),
                        "distance": f"{inbound['miles']} mi",
                        "average speed": f"{inbound['speed_mph']} mph",
                        "cross-load time": dur(world["transfer_min"]),
                    },
                ),
            ]
        return {
            "title": title,
            "rules": rules,
            "globals": glob,
            "rows_key": "units",
            "row_noun": "Unit",
            "rows": rows,
        }

    def _facts_crossdock(self, world: dict[str, Any], fair: bool, h12: bool) -> dict[str, Any]:
        ctx = world["context"]
        style = world["style"]
        need = world["doors_needed"]
        title = (
            f"{ctx['carrier']}: freight from {ctx['origin']} to {ctx['destination']} must cross-dock once.",
            f"Cross-dock selection, {ctx['origin']} → {ctx['destination']}.",
            f"Hub options for the {ctx['origin']}–{ctx['destination']} transfer ({ctx['carrier']}).",
        )[style["header"]]
        rules = HUB_RULES[style["rules"]].format(n=need)
        if not fair:
            rules += " " + HUB_FORMULA
        glob = [
            ("doors_needed", f"The transfer needs {need} free door{'s' if need > 1 else ''} at the hub."),
            (
                "appointment",
                f"Customer appointment in {ctx['destination']}: {clock(world['deadline'], h12)}.",
            ),
            ("departure", f"Departs {ctx['origin']} {clock(world['depart'], h12)}."),
        ]
        rows = []
        for h in world["hubs"]:
            row: dict[str, str] = {"name": h["name"], "free doors": str(h["doors_free"])}
            if fair:
                arrive, start, final = hub_times(world, h)
                row["arrives at hub"] = clock(arrive)
                row["door wait"] = dur(start - arrive) if start > arrive else "none"
                row["final delivery"] = clock(final)
                row["versus appointment"] = margin_text(final, world["deadline"], "the appointment")
            else:
                row["inbound leg"] = f"{h['in_miles']} mi"
                row["outbound leg"] = f"{h['out_miles']} mi"
                row["average speed"] = f"{h['speed_mph']} mph"
                row["first door free"] = clock(h["door_open"], h12)
                row["handling"] = dur(h["handling_min"])
            rows.append((h["id"], row))
        return {
            "title": title,
            "rules": rules,
            "globals": glob,
            "rows_key": "hubs",
            "row_noun": "Hub",
            "rows": rows,
        }

    def _facts_loading(self, world: dict[str, Any], fair: bool, h12: bool) -> dict[str, Any]:
        ctx = world["context"]
        style = world["style"]
        title = (
            f"{ctx['terminal']} load planning ({ctx['carrier']}): one trailer, several candidate loads.",
            f"Trailer build at {ctx['terminal']}: pick the load.",
            f"{ctx['carrier']} — candidate loads for the next trailer out of {ctx['terminal']}.",
        )[style["header"]]
        rules = LOAD_RULES[style["rules"]]
        if not fair:
            rules += " " + LOAD_FORMULA
        glob = [
            ("caps", f"Trailer caps: {world['cap_lb']:,} lb and {world['cap_cuft']:,} ft³."),
        ]
        rows = []
        extra: list[tuple[str, list[tuple[str, dict[str, str]]]]] = []
        if fair:
            for c in world["candidates"]:
                w, v, rev = candidate_totals(world, c)
                rows.append(
                    (
                        c["id"],
                        {
                            "shipments": ", ".join(c["items"]),
                            "total weight": f"{w:,} lb ({qty_margin(w, world['cap_lb'], 'lb')})",
                            "total volume": f"{v:,} ft³ ({qty_margin(v, world['cap_cuft'], 'ft³')})",
                            "revenue": money(rev),
                        },
                    )
                )
        else:
            for c in world["candidates"]:
                rows.append((c["id"], {"shipments": ", ".join(c["items"])}))
            extra.append(
                (
                    "shipments",
                    [
                        (
                            s["ref"],
                            {
                                "weight": f"{s['weight_lb']:,} lb",
                                "volume": f"{s['cuft']:,} ft³",
                                "rate": f"{money(s['rate_cents'])} per cwt",
                            },
                        )
                        for s in world["shipments"]
                    ],
                )
            )
        return {
            "title": title,
            "rules": rules,
            "globals": glob,
            "rows_key": "candidates",
            "row_noun": "Candidate",
            "rows": rows,
            "extra": extra,
        }


# --------------------------------------------------------------------------------------------
# Layout: one facts dict -> state in a format
# --------------------------------------------------------------------------------------------


def _layout(facts: dict[str, Any], fmt: str, rng: random.Random) -> Any:
    sections: list[tuple[str, str, list[tuple[str, dict[str, str]]]]] = [
        *((key, key.capitalize().rstrip("s"), rows) for key, rows in facts.get("extra", [])),
        (facts["rows_key"], facts["row_noun"], facts["rows"]),
    ]
    if fmt == "json":
        state: dict[str, Any] = {
            "summary": facts["title"],
            "rules": facts["rules"],
            "facts": {key: sentence for key, sentence in facts["globals"]},
        }
        for key, _, rows in sections:
            state[key] = {rid: row for rid, row in rows}
        return state
    lines = [facts["title"], facts["rules"], ""]
    lines += [sentence for _, sentence in facts["globals"]]
    for key, noun, rows in sections:
        lines.append("")
        if fmt == "table" and any(list(row) != list(rows[0][1]) for _, row in rows):
            for rid, row in rows:  # rows with different fields: one key/value table per row
                lines += [f"{noun} {rid}", "| Field | Value |", "|---|---|"]
                lines += [f"| {label.capitalize()} | {value} |" for label, value in row.items()]
        elif fmt == "table":
            labels = list(rows[0][1])
            lines.append(f"| {noun} | " + " | ".join(label.capitalize() for label in labels) + " |")
            lines.append("|---" * (len(labels) + 1) + "|")
            for rid, row in rows:
                lines.append(f"| {rid} | " + " | ".join(row[label] for label in labels) + " |")
        elif fmt == "log":
            stamp = rng.randrange(6 * 60, 20 * 60)
            for rid, row in rows:
                stamp += rng.randint(0, 3)
                fields = " ".join(f'{label.replace(" ", "_")}="{value}"' for label, value in row.items())
                lines.append(f"{stamp // 60:02d}:{stamp % 60:02d} planner {key[:-1]}={rid} {fields}")
        elif fmt == "mixed":
            lines.append(json.dumps({key: {rid: row for rid, row in rows}}, ensure_ascii=False))
        else:
            for rid, row in rows:
                lines.append(
                    f"{noun} {rid}: " + "; ".join(f"{label} {value}" for label, value in row.items()) + "."
                )
    return "\n".join(lines)


# --------------------------------------------------------------------------------------------
# Templates
# --------------------------------------------------------------------------------------------

CHOICE_TEMPLATES = {
    "mode": (
        "Which option is the cheapest that still arrives by the delivery deadline? Choose none if every option is late.",
        "Pick the lowest-cost option arriving at or before the deadline; answer none if no option makes it.",
        "Book the cheapest option that meets the delivery deadline, or none if none meets it.",
    ),
    "consolidate": (
        "Following the consolidation rule, should the two loads share one trailer or go on separate trailers?",
        "Under the stated rule, consolidate the two loads onto one trailer or split them?",
        "Applying the planner's rule, is this a one-trailer consolidation or a split?",
    ),
    "dispatch": (
        "Following the waiting rule, should the trailer be dispatched now or held for the inbound?",
        "Under the stated rule, dispatch now or wait for the late inbound?",
        "Applying the terminal's waiting rule, go now or hold for the inbound freight?",
    ),
    "crossdock": (
        "Which hub gives the earliest final delivery among hubs with enough free doors? Choose none if no hub has enough.",
        "Pick the cross-dock with the earliest delivery that has the doors the transfer needs, or none.",
        "Among hubs with enough free doors, which delivers first? Answer none if no hub qualifies.",
    ),
    "loading": (
        "Which candidate load earns the most revenue within both the weight and volume caps? Choose none if none fits.",
        "Pick the highest-revenue candidate that respects both trailer caps, or none if no candidate fits.",
        "Among candidates within the weight and cube caps, which earns the most? Answer none if none qualifies.",
    ),
}

MODE_RULES = (
    "Rule: book the cheapest option whose arrival is at or before the delivery deadline; arriving exactly at "
    "the deadline is on time. Speed beyond meeting the deadline earns nothing. If no option arrives in time, "
    "book none.",
    "Booking policy: an option is on time when it arrives no later than the deadline (the deadline minute "
    "itself counts). Among on-time options take the lowest total cost; faster is not better once on time. "
    "If nothing is on time, the answer is none.",
)
MODE_FORMULA = (
    "Cost: per-mile rates are multiplied by the distance and any drayage is added; per-cwt rates are "
    "multiplied by the weight in hundredweight (weight ÷ 100) and raised to the minimum charge if below it. "
    "Arrival = departure + distance ÷ average speed + handling time."
)
CONS_RULES = (
    "Rule: consolidate only if the combined load fits the trailer (weight at or under the weight limit and "
    "pallets at or under the pallet positions; exactly at a limit fits) and both loads arrive by their "
    "deadlines on the consolidated run (exactly at a deadline is on time). Otherwise split.",
    "Planner rule — one trailer is allowed only when both limits hold (a total equal to a limit still fits) "
    "and each load reaches its consignee no later than its deadline on the shared run, in the stated drop "
    "order. If any of these fails, split the loads.",
)
CONS_FORMULA = (
    "Timing on the shared run: arrival at the first drop = departure + leg 1 miles ÷ speed; arrival at the "
    "second drop = first arrival + unloading time + leg 2 miles ÷ speed."
)
DISPATCH_RULES = (
    "Rule: hold the trailer for the inbound only if the inbound is cross-loaded and ready at or before the "
    "dispatch deadline (exactly at the deadline is in time) and it adds at least {t} pallets to the trailer "
    "(exactly {t} is enough). Pallets that do not fit in open positions add nothing. Otherwise dispatch now.",
    "Terminal policy — waiting is justified only when two things hold: the inbound is ready on the dock no "
    "later than the dispatch deadline (the deadline minute counts), and the pallets it adds, capped by the "
    "open positions, reach the threshold of {t} (equal counts). If either fails, dispatch now.",
)
DISPATCH_FORMULA = (
    "Inbound ready time = departure from origin + distance ÷ average speed + cross-load time. "
    "Open positions = pallet positions − pallets loaded."
)
HUB_RULES = (
    "Rule: a hub can take the transfer only if it has at least {n} free doors (exactly {n} is enough). Among "
    "those hubs pick the earliest final delivery; if none has enough doors, the answer is none. The "
    "appointment does not change which hub is best. Delivery exactly at the appointment is on time.",
    "Cross-dock policy — the transfer needs {n} free doors, and a hub with exactly that many qualifies. Choose "
    "the qualifying hub whose final delivery is earliest, or none if no hub qualifies. Hub choice ignores the "
    "appointment; for the appointment, arriving at the appointment minute is on time.",
)
HUB_FORMULA = (
    "Timing: arrival at the hub = departure + inbound miles ÷ speed; unloading starts when the truck is there "
    "and a door is free (whichever is later); final delivery = that start + handling + outbound miles ÷ speed."
)
LOAD_RULES = (
    "Rule: a candidate fits only if its total weight is at or under the weight cap and its total volume is at "
    "or under the volume cap (exactly at a cap fits). Pick the fitting candidate with the highest revenue; if "
    "none fits, the answer is none.",
    "Load planning policy — both caps are hard limits, and a total equal to a cap still fits. Among candidates "
    "that fit both, take the one earning the most revenue. No fitting candidate means none.",
)
LOAD_FORMULA = (
    "Totals add the listed shipments. Revenue per shipment = rate per cwt × weight ÷ 100; a candidate's "
    "revenue is the sum over its shipments."
)


GENERATOR = LinehaulPlanGenerator()
