"""G08 carrier_pick: carrier selection with per-option feasibility beside a "best" choice.

A world is one shipment (pickup date, a deadline in calendar days, an all-in budget, and which of
three services it needs: hazmat certification, liftgate, temperature control) and 3 to 6 carrier
quotes (base rate, fuel surcharge, transit days, and each service as yes / no / on request).
Questions:

- ``ok_<id>`` (noul), one per carrier: does that carrier meet every requirement
- ``best`` (choice): the cheapest qualifying carrier by all-in price, or ``none``

``implies`` constraints tie the two: best = X -> ok_X is true. The gold rules are specified in
``specs/families/carrier_pick.md``.
"""

from __future__ import annotations

import datetime as dt
import json
import math
import random
from typing import Any

from s1bench.gens.base import FamilySpec, Generator, Rendered, balanced_slot
from s1bench.schema import Answer, Format, Regime

NAME = "carrier_pick"
NONE_ID = "none"
CAPS = ("hazmat", "liftgate", "temp")
MAX_ATTEMPTS = 80
PCTS = (4, 8, 12, 16, 20, 24)  # fuel surcharge percents; with bases in $25 steps the fuel is whole dollars

# Option ids (Clef reads them) mapped to fictional carrier names. Ids before "none" in sorted
# order and ids after it, so the gold's sorted position can be set by choosing the ids.
CARRIERS_BEFORE = {
    "alizee": "Transports Alizée",
    "boreal": "Camionnage Boréal",
    "cabot": "Fret Cabot",
    "estran": "Messagerie Estran",
    "fjord": "Logistique Fjord",
    "givre": "Express Givre",
    "harfang": "Transport Harfang",
    "ibis": "Cargo Ibis",
    "jaseur": "Livraisons Jaseur",
    "lynx": "Lynx Routier",
    "manitou": "Fret Manitou",
    "mistral": "Distribution Mistral",
}
CARRIERS_AFTER = {
    "nordet": "Transports Nordet",
    "orignal": "Camionnage Orignal",
    "outarde": "Fret Outarde",
    "pluvier": "Messagerie Pluvier",
    "quartz": "Quartz Logistique",
    "rorqual": "Express Rorqual",
    "sterne": "Transport Sterne",
    "toundra": "Cargo Toundra",
    "vigie": "Livraisons Vigie",
    "zephyr": "Distribution Zéphyr",
}
CARRIER_NAMES = {**CARRIERS_BEFORE, **CARRIERS_AFTER}

TOWNS = (
    "Laval",
    "Rimouski",
    "Saguenay",
    "Gatineau",
    "Sherbrooke",
    "Trois-Rivières",
    "Drummondville",
    "Rouyn-Noranda",
    "Val-d'Or",
    "Baie-Comeau",
    "Sept-Îles",
    "Matane",
    "Gaspé",
    "Lévis",
    "Saint-Georges",
    "Victoriaville",
    "Granby",
    "Joliette",
    "Alma",
    "Thetford Mines",
    "Rivière-du-Loup",
    "Mont-Laurier",
    "La Tuque",
    "Montmagny",
)
SHIPPERS = (
    "Produits Laurentiens",
    "Atelier Bois-Joli",
    "Chimie Saint-Maurice",
    "Fromagerie Lac-Doré",
    "Quincaillerie Belle-Anse",
    "Imprimerie du Fjord",
    "Usinage Petite-Nation",
    "Coopérative Agricole des Cantons",
    "Peintures Mont-Royal-Est",
    "Laboratoires Pointe-Bleue",
    "Meubles Haute-Rive",
    "Pêcheries Anse-aux-Cormorans",
)
COMMODITY_HAZ = (
    "drums of industrial solvent (UN1993, class 3)",
    "lithium battery packs (UN3480, class 9)",
    "pool chlorine pails (UN2880, class 5.1)",
    "aerosol paint cases (UN1950, class 2.1)",
    "corrosive descaler totes (UN1760, class 8)",
)
COMMODITY_TEMP = (
    "frozen wild blueberries",
    "fresh salmon fillets on ice",
    "aged cheddar wheels (keep 2-4 °C)",
    "chocolate pallets (keep 12-18 °C)",
    "maple butter tubs (keep cool)",
)
COMMODITY_HAZ_TEMP = (
    "lab reagents (UN2810, class 6.1), keep at 2-8 °C",
    "organic peroxide kits (UN3110, class 5.2), keep below 15 °C",
    "temperature-sensitive resin hardener (UN1759, class 8)",
)
COMMODITY_GENERAL = (
    "flat-packed office furniture",
    "boxed hardware fittings",
    "printed catalogues on skids",
    "machined pump parts",
    "rolled vinyl flooring",
    "crated hardwood stair treads",
)

NEED_NAMES = {"hazmat": "hazmat certification", "liftgate": "liftgate", "temp": "temperature control"}
FAIR_STATUS = {"yes": "yes", "no": "no", "on_request": "on request"}
NEED_PROSE = {
    "hazmat": (
        "Dangerous goods: the carrier must hold hazmat (TDG) certification.",
        "This load is regulated, so hazmat certification is required.",
        "Hazmat-certified carrier required (TDG).",
    ),
    "liftgate": (
        "No dock at the consignee: liftgate delivery required.",
        "Liftgate required at delivery (ground-level door only).",
        "The receiver has no loading dock, so a liftgate is a must.",
    ),
    "temp": (
        "Must ride in a temperature-controlled (reefer) trailer.",
        "Temperature control required for the whole trip.",
        "Reefer required; the load cannot travel in a dry van.",
    ),
}
NO_NEED_PROSE = {
    "hazmat": "No dangerous goods on this load.",
    "liftgate": "Both ends have a dock, no liftgate needed.",
    "temp": "No temperature control needed.",
}
CAP_PROSE = {
    "hazmat": {
        "yes": (
            "TDG-certified drivers for dangerous goods",
            "hazmat certified (TDG)",
            "dangerous goods accepted, certified crew",
        ),
        "no": ("no dangerous goods", "we do not haul hazmat", "not TDG certified"),
        "on_request": (
            "hazmat certification available on request",
            "dangerous goods subject to availability of a certified driver",
            "TDG-certified driver to be confirmed",
        ),
    },
    "liftgate": {
        "yes": ("liftgate on every truck", "tailgate lift included", "liftgate-equipped straight truck"),
        "no": ("dock-to-dock only, no liftgate", "no liftgate equipment", "consignee must have a dock"),
        "on_request": (
            "liftgate on request",
            "liftgate subject to availability",
            "liftgate unit to be confirmed",
        ),
    },
    "temp": {
        "yes": (
            "reefer trailer, set point held door to door",
            "temperature-controlled trailer included",
            "refrigerated unit with data logger",
        ),
        "no": ("dry van only", "no refrigerated equipment", "unheated, uncooled trailer"),
        "on_request": (
            "reefer available on request",
            "temperature control subject to availability",
            "reefer to be confirmed at booking",
        ),
    },
}
EXTRAS = (
    "tracking portal included",
    "two-hour delivery window available",
    "driver calls 30 min ahead",
    "insurance $100,000 cargo",
    "pickup between 08:00 and 12:00",
    "photo proof of delivery",
    "team drivers on long lanes",
)

RULES = (
    "A carrier qualifies only when all of these hold: its all-in price (base rate plus fuel surcharge) is at or "
    "below the budget; its delivery date is on or before the deadline (delivering on the deadline day counts); "
    "and it confirms every required service. A service marked 'on request', 'subject to availability' or 'to be "
    "confirmed' is not confirmed. Among qualifying carriers the lowest all-in price wins; on a tie, the shorter "
    "transit, then the carrier id that sorts first.",
    "Selection policy: base rate + fuel surcharge = all-in price, which must not exceed the budget (equal to the "
    "budget is fine). Delivery must land no later than the deadline date; arriving on that day is on time. Every "
    "required service must be confirmed outright; 'on request', 'subject to availability' and 'to be confirmed' "
    "do not count. Pick the cheapest qualifying carrier (ties: fewer transit days, then the id first in "
    "alphabetical order).",
    "How we decide: a quote passes if (1) all-in cost, fuel included, is no more than the budget, with an exact "
    "match passing; (2) it delivers by the deadline, the deadline day itself included; (3) each service the load "
    "needs is a firm yes. Anything 'on request', 'subject to availability' or 'to be confirmed' is not a yes. "
    "The cheapest passing quote wins; ties go to shorter transit, then to the id that sorts first.",
    "Booking rules — all-in price means base plus fuel and has to be at or below the budget; the delivery date has "
    "to be on or before the deadline (same-day as the deadline is OK); required services have to be confirmed, "
    "and 'on request', 'subject to availability' or 'to be confirmed' is treated as not offered. Choose the "
    "lowest all-in price among passing quotes; break ties by transit days, then by id order.",
)

OK_TEMPLATES = (
    "Does {name} meet every requirement of this shipment (budget, deadline and required services)?",
    "Is the {name} quote acceptable under the stated rules for budget, deadline and services?",
    "Does {name} qualify for this load under the booking rules?",
)
BEST_TEMPLATES = (
    "Which carrier is the cheapest one that meets every requirement? Choose none if no carrier qualifies.",
    "Book the lowest all-in quote among carriers that pass every rule. Which carrier? Answer none if none pass.",
    "Under the stated rules, which qualifying carrier should get this load? Pick none when no quote qualifies.",
)
NONE_TEXT = ("No carrier qualifies", "None of the quotes qualifies", "Do not book any of these carriers")

SCENARIOS = (
    "control",
    "control",
    "control",
    "cheapest_infeasible",
    "surcharge_changes_ranking",
    "surcharge_changes_ranking",
    "available_on_request",
    "budget_boundary",
)


# --------------------------------------------------------------------------------------------
# Gold logic
# --------------------------------------------------------------------------------------------


def total_price(carrier: dict[str, Any]) -> int:
    return carrier["base"] + carrier["fuel"]


def carrier_ok(
    world: dict[str, Any],
    carrier: dict[str, Any],
    *,
    strict_budget: bool = False,
    on_request_ok: bool = False,
    ignore_fuel: bool = False,
) -> bool:
    """Whether a carrier meets every requirement. The keyword flags model naive readers (traps)."""
    ship = world["shipment"]
    price = carrier["base"] if ignore_fuel else total_price(carrier)
    within = price < ship["budget"] if strict_budget else price <= ship["budget"]
    if not within or carrier["transit_days"] > ship["deadline_days"]:
        return False
    accepted = ("yes", "on_request") if on_request_ok else ("yes",)
    return all(carrier["caps"][cap] in accepted for cap in CAPS if ship["needs"][cap])


def solve_world(world: dict[str, Any], **naive: bool) -> dict[str, Answer]:
    gold: dict[str, Answer] = {}
    qualifying: list[tuple[int, int, str]] = []
    for carrier in world["carriers"]:
        ok = carrier_ok(world, carrier, **naive)
        gold[f"ok_{carrier['id']}"] = ok
        if ok:
            price = carrier["base"] if naive.get("ignore_fuel") else total_price(carrier)
            qualifying.append((price, carrier["transit_days"], carrier["id"]))
    gold["best"] = min(qualifying)[2] if qualifying else NONE_ID
    return gold


def analyse(world: dict[str, Any]) -> dict[str, Any]:
    """Gold plus every trap that fires (before the regime decides which apply)."""
    gold = solve_world(world)
    traps: set[str] = set()
    if solve_world(world, on_request_ok=True) != gold:
        traps.add("available_on_request")
    if solve_world(world, strict_budget=True) != gold:
        traps.add("budget_boundary")
    if solve_world(world, ignore_fuel=True) != gold:
        traps.add("surcharge_changes_ranking")
    cheapest = min(world["carriers"], key=lambda c: (total_price(c), c["transit_days"], c["id"]))
    if cheapest["id"] != gold["best"]:
        traps.add("cheapest_infeasible")
    return {"gold": gold, "traps": traps, "cheapest": cheapest["id"]}


def fail_reasons(world: dict[str, Any], carrier: dict[str, Any]) -> list[str]:
    ship = world["shipment"]
    out: list[str] = []
    total = total_price(carrier)
    if total > ship["budget"]:
        out.append(f"${total - ship['budget']:,} over budget")
    if carrier["transit_days"] > ship["deadline_days"]:
        out.append(f"{carrier['transit_days'] - ship['deadline_days']} day(s) late")
    for cap in CAPS:
        if ship["needs"][cap] and carrier["caps"][cap] != "yes":
            status = "on request only" if carrier["caps"][cap] == "on_request" else "not offered"
            out.append(f"{NEED_NAMES[cap]} {status}")
    return out


# --------------------------------------------------------------------------------------------
# Formatting helpers
# --------------------------------------------------------------------------------------------


def money(amount: int, style: int = 0) -> str:
    if style == 1:
        return f"{amount:,} $".replace(",", " ")
    if style == 2:
        return f"CAD {amount:,}.00"
    return f"${amount:,}"


def sentence(text: str) -> str:
    return text[:1].upper() + text[1:]


def days(n: int) -> str:
    return f"{n} day" if n == 1 else f"{n} days"


def budget_check(margin: int) -> str:
    if margin > 0:
        return f"${margin:,} under budget"
    if margin == 0:
        return "exactly at budget ($0 margin)"
    return f"${-margin:,} over budget"


def deadline_check(spare: int) -> str:
    if spare > 0:
        return f"{days(spare)} to spare"
    if spare == 0:
        return "arrives on the deadline day"
    return f"{days(-spare)} late"


def date_of(world: dict[str, Any], offset: int) -> dt.date:
    return dt.date.fromisoformat(world["shipment"]["pickup"]) + dt.timedelta(days=offset)


def date_text(day: dt.date, style: int) -> str:
    if style == 1:
        return f"{day:%a} {day:%b} {day.day}, {day.year}"
    if style == 2:
        return f"{day.day} {day:%B} {day.year}"
    return day.isoformat()


# --------------------------------------------------------------------------------------------
# Sampling helpers
# --------------------------------------------------------------------------------------------


def _price(
    rng: random.Random,
    lo: float,
    hi: float,
    used: set[int],
    pcts: tuple[int, ...] = PCTS,
    base_min: int | None = None,
    base_max: int | None = None,
) -> tuple[int, int, int] | None:
    """(base, fuel_pct, fuel) with base a multiple of 25 and lo <= base + fuel <= hi, total unused."""
    for _ in range(200):
        pct = rng.choice(pcts)
        factor = 1 + pct / 100
        blo = max(1, math.ceil(lo / factor / 25))
        bhi = math.floor(hi / factor / 25)
        if base_min is not None:
            blo = max(blo, math.ceil(base_min / 25))
        if base_max is not None:
            bhi = min(bhi, base_max // 25)
        if blo > bhi:
            continue
        base = 25 * rng.randint(blo, bhi)
        fuel = base * pct // 100
        total = base + fuel
        if lo <= total <= hi and total not in used:
            return base, pct, fuel
    return None


def _frac_slot(index: int, salt: str, k: int) -> int:
    """Balanced slot 0..k-1 for any k in 2..7 (420 is divisible by each)."""
    return balanced_slot(NAME, index, 420, salt=salt) * k // 420


def _assign_ids(rng: random.Random, n: int, gold: int | None, rank: int) -> list[str]:
    """Ids for carrier labels 0..n-1 so the gold (label ``gold``, or "none") sorts at ``rank``."""
    k = n + 1
    none_rank = rank if gold is None else rng.choice([r for r in range(k) if r != rank])
    ids = (
        rng.sample(sorted(CARRIERS_BEFORE), none_rank)
        + rng.sample(sorted(CARRIERS_AFTER), n - none_rank)
        + [NONE_ID]
    )
    ids.sort()
    assert ids.index(NONE_ID) == none_rank
    free = [i for i in ids if i != NONE_ID]
    out: list[str | None] = [None] * n
    if gold is not None:
        out[gold] = ids[rank]
        free.remove(ids[rank])
    rng.shuffle(free)
    for label in range(n):
        if out[label] is None:
            out[label] = free.pop()
    return [i for i in out if i is not None]


class CarrierPickGenerator(Generator):
    spec = FamilySpec(
        code="G08",
        name=NAME,
        version=1,
        domain="transportation",
        title="Carrier selection: per-quote feasibility nouls beside the cheapest qualifying carrier",
        skills=("constraint_check", "cost_comparison"),
        default_count=180,
    )

    # ---- sampling -------------------------------------------------------------------------

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        n = 3 + balanced_slot(NAME, index, 4, salt="n")
        rank = _frac_slot(index, "rank", n + 1)
        want_none = balanced_slot(NAME, index, 6, salt="none") == 0
        n_feasible = 0 if want_none else 1 + _frac_slot(index, "others", n)
        scenario = SCENARIOS[balanced_slot(NAME, index, len(SCENARIOS), salt="scenario")]
        n_infeasible = n - n_feasible
        if n_infeasible == 0 and scenario == "cheapest_infeasible":
            scenario = "surcharge_changes_ranking"
        if n_infeasible == 0 and scenario == "available_on_request":
            scenario = "budget_boundary"
        if want_none and scenario in ("control", "budget_boundary"):
            scenario = "cheapest_infeasible"  # with no qualifying carrier, the cheapest always fails

        while True:
            needs = {cap: rng.random() < 0.5 for cap in CAPS}
            if any(needs.values()):
                break
        needed = [cap for cap in CAPS if needs[cap]]

        # Failure reasons of the infeasible carriers (labels n_feasible..n-1).
        reasons: list[set[str]] = []
        for _ in range(n_infeasible):
            pool = ["late", "over_budget", "missing", "on_request"]
            primary = rng.choice(pool[:3] if scenario == "control" else pool)
            rs = {primary}
            if rng.random() < 0.3:
                rs.add(rng.choice(pool))
            reasons.append(rs)
        bait: int | None = None  # infeasible slot priced below the gold (cheapest_infeasible)
        budget_bait: int | None = None  # infeasible slot over budget only by its fuel (surcharge, mode B)
        surcharge_rival = False  # mode A: a dearer qualifying carrier with a lower base rate
        boundary: int | None = None  # carrier label priced exactly at the budget
        if scenario == "available_on_request":
            reasons[rng.randrange(n_infeasible)] = {"on_request"}
        elif scenario == "cheapest_infeasible" and not want_none:
            bait = rng.randrange(n_infeasible)
            reasons[bait].discard("over_budget")
            if not reasons[bait]:
                reasons[bait].add(rng.choice(["late", "missing", "on_request"]))
        elif scenario == "surcharge_changes_ranking":
            if n_feasible >= 2:
                surcharge_rival = True
            else:
                budget_bait = rng.randrange(n_infeasible)
                reasons[budget_bait] = {"over_budget"}
        elif scenario == "budget_boundary":
            boundary = 1 if n_feasible >= 2 else 0
        for rs in reasons:
            if "missing" in rs and "on_request" in rs and len(needed) == 1:
                rs.discard("on_request")

        plan = {
            "n": n,
            "n_feasible": n_feasible,
            "needs": needs,
            "reasons": reasons,
            "scenario": scenario,
            "bait": bait,
            "budget_bait": budget_bait,
            "surcharge_rival": surcharge_rival,
            "boundary": boundary,
        }
        world: dict[str, Any] | None = None
        for _ in range(MAX_ATTEMPTS):
            draft = self._draw(rng, plan)
            if draft is None:
                continue
            world = draft
            traps = analyse(draft)["traps"]
            if scenario == "control" and not traps:
                break
            if scenario != "control" and scenario in traps:
                break
        if world is None:  # pragma: no cover - a draw succeeds within a few attempts
            raise RuntimeError("carrier_pick: could not draw a world")
        return self._finalise(rng, world, index, n_feasible, want_none, rank)

    def _draw(self, rng: random.Random, plan: dict[str, Any]) -> dict[str, Any] | None:
        n, n_feasible, scenario = plan["n"], plan["n_feasible"], plan["scenario"]
        control = scenario == "control"
        deadline = rng.randint(2, 10)
        b0 = rng.randrange(700, 6200)
        used: set[int] = set()
        prices: list[tuple[int, int, int] | None] = [None] * n
        boundary = plan["boundary"]
        if boundary is not None:
            p = _price(rng, b0 * 0.9, b0 * 1.1, used)
            if p is None:
                return None
            budget = p[0] + p[2]
            prices[boundary] = p
        else:
            step = rng.choice((5, 10, 25, 50, 100))
            budget = round(b0 / step) * step
        used.add(budget)
        gold_total = gold_base = 0
        if n_feasible:
            if boundary != 0:
                pcts = (4, 8) if plan["surcharge_rival"] else (4, 8, 12) if control else PCTS
                prices[0] = _price(rng, 0.55 * budget, 0.88 * budget, used, pcts)
            p0 = prices[0]
            if p0 is None:
                return None
            gold_base, gold_total = p0[0], p0[0] + p0[2]
            used.add(gold_total)
            for label in range(1, n_feasible):
                if label == boundary:
                    continue
                if plan["surcharge_rival"] and label == 1:
                    hi = min(budget - 1, gold_total + max(60, 0.1 * budget))
                    p = _price(rng, gold_total + 1, hi, used, (20, 24), base_max=gold_base - 25)
                else:
                    p = _price(
                        rng, gold_total + 1, budget - 1, used, base_min=gold_base + 25 if control else None
                    )
                if p is None:
                    return None
                prices[label] = p
                used.add(p[0] + p[2])
        for j, rs in enumerate(plan["reasons"]):
            label = n_feasible + j
            if "over_budget" in rs:
                if j == plan["budget_bait"]:
                    p = _price(rng, budget + 1, budget * 1.25, used, (16, 20, 24), base_max=budget)
                elif scenario == "surcharge_changes_ranking":
                    p = _price(rng, budget + 1, budget * 1.45, used)
                else:
                    p = _price(rng, budget + 1, budget * 1.5, used, base_min=budget + 1)
            elif j == plan["bait"]:
                p = _price(rng, 0.45 * budget, gold_total - 1, used)
            elif control and n_feasible:
                p = _price(rng, gold_total + 1, budget - 1, used)
            else:
                p = _price(rng, 0.5 * budget, budget - 1, used)
            if p is None:
                return None
            prices[label] = p
            used.add(p[0] + p[2])

        needs = plan["needs"]
        needed = [cap for cap in CAPS if needs[cap]]
        carriers: list[dict[str, Any]] = []
        for label in range(n):
            rs: set[str] = plan["reasons"][label - n_feasible] if label >= n_feasible else set()
            late = "late" in rs
            transit = rng.randint(deadline + 1, deadline + 4) if late else rng.randint(1, deadline - 1)
            caps = {
                cap: "yes" if needs[cap] else rng.choice(("yes", "yes", "no", "on_request")) for cap in CAPS
            }
            if "missing" in rs:
                caps[rng.choice(needed)] = "no"
            if "on_request" in rs:
                caps[rng.choice([c for c in needed if caps[c] == "yes"])] = "on_request"
            price = prices[label]
            assert price is not None
            carriers.append(
                {
                    "label": label,
                    "id": "",
                    "name": "",
                    "base": price[0],
                    "fuel_pct": price[1],
                    "fuel": price[2],
                    "transit_days": transit,
                    "caps": caps,
                    "valid_days": rng.choice((3, 5, 7, 10, 14, 30)),
                    "extra": rng.choice(EXTRAS),
                }
            )
        if needs["hazmat"] and needs["temp"]:
            commodity = rng.choice(COMMODITY_HAZ_TEMP)
        elif needs["hazmat"]:
            commodity = rng.choice(COMMODITY_HAZ)
        elif needs["temp"]:
            commodity = rng.choice(COMMODITY_TEMP)
        else:
            commodity = rng.choice(COMMODITY_GENERAL)
        origin, destination = rng.sample(TOWNS, 2)
        pickup = dt.date(2026, 1, 1) + dt.timedelta(days=rng.randrange(0, 700))
        return {
            "shipment": {
                "ref": f"{rng.choice(('PO', 'BL', 'LD', 'EXP'))}-{rng.randint(10000, 99999)}",
                "shipper": rng.choice(SHIPPERS),
                "origin": origin,
                "destination": destination,
                "commodity": commodity,
                "pickup": pickup.isoformat(),
                "deadline_days": deadline,
                "budget": budget,
                "needs": needs,
            },
            "carriers": carriers,
            "style": {},
        }

    def _finalise(
        self,
        rng: random.Random,
        world: dict[str, Any],
        index: int,
        n_feasible: int,
        want_none: bool,
        rank: int,
    ) -> dict[str, Any]:
        carriers = world["carriers"]
        n = len(carriers)
        ids = _assign_ids(rng, n, None if want_none else 0, rank)
        for carrier in carriers:
            carrier["id"] = ids[carrier["label"]]
            carrier["name"] = CARRIER_NAMES[carrier["id"]]
        expected_best = NONE_ID if want_none else ids[0]
        gold = solve_world(world)
        assert gold["best"] == expected_best, (gold, expected_best)
        assert sum(bool(gold[f"ok_{c['id']}"]) for c in carriers) == n_feasible
        for carrier in carriers:
            del carrier["label"]
        rng.shuffle(carriers)
        world["style"] = {
            "ok": rng.randrange(len(OK_TEMPLATES)),
            "best": rng.randrange(len(BEST_TEMPLATES)),
            "none": rng.randrange(len(NONE_TEXT)),
            "best_first": rng.random() < 0.4,
            "none_at": rng.randrange(n + 1),
        }
        return world

    # ---- gold -------------------------------------------------------------------------------

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        return solve_world(world)

    def explain(self, world: dict[str, Any]) -> str | None:
        a = analyse(world)
        gold = a["gold"]
        by_id = {c["id"]: c for c in world["carriers"]}
        n_ok = sum(bool(gold[f"ok_{c['id']}"]) for c in world["carriers"])
        n = len(world["carriers"])
        if gold["best"] == NONE_ID:
            head = f"best none: 0 of {n} carriers qualify"
        else:
            best = by_id[str(gold["best"])]
            head = (
                f"best {best['id']}: cheapest qualifying all-in ${total_price(best):,} "
                f"(budget ${world['shipment']['budget']:,}); {n_ok} of {n} qualify"
            )
        cheapest = by_id[a["cheapest"]]
        if a["cheapest"] != gold["best"]:
            head += f"; cheapest overall {cheapest['id']} (${total_price(cheapest):,}) fails: " + ", ".join(
                fail_reasons(world, cheapest)
            )
        traps = sorted(a["traps"])
        return head + (f"; traps: {', '.join(traps)}" if traps else "; control")

    # ---- rendering --------------------------------------------------------------------------

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        a = analyse(world)
        traps = set(a["traps"])
        if regime == "fair":
            traps.discard("surcharge_changes_ranking")  # fair shows fuel-inclusive totals only
            state, fmt = self._fair_state(world, rng)
        else:
            state, fmt = self._stress_state(world, rng)
        n = len(world["carriers"])
        difficulty = (1 if regime == "fair" else 2) + len(traps)
        if regime != "fair" and n >= 5:
            difficulty += 1
        difficulty = max(1, min(5, difficulty))
        control = not traps
        tags: list[str] = []
        if control:
            if a["traps"] - traps:
                tags.append("shape:surcharge_changes_ranking")
            if any(c["caps"][cap] == "on_request" for c in world["carriers"] for cap in CAPS):
                tags.append("shape:available_on_request")
        skills = ["date_arithmetic", "price_arithmetic"] if regime != "fair" else []
        constraints = [
            {"kind": "implies", "a": {"q": "best", "is": c["id"]}, "b": {"q": f"ok_{c['id']}", "is": True}}
            for c in world["carriers"]
        ]
        return Rendered(
            request={"state": state, "questions": self._questions(world)},
            format=fmt,
            difficulty=difficulty,
            traps=sorted(traps),
            skills=skills,
            control=control,
            tags=tags,
            constraints=constraints,
        )

    def _questions(self, world: dict[str, Any]) -> dict[str, Any]:
        style = world["style"]
        carriers = world["carriers"]
        criteria: dict[str, Any] = {c["id"]: c["name"] for c in carriers}
        items = list(criteria.items())
        items.insert(style["none_at"], (NONE_ID, NONE_TEXT[style["none"]]))
        best = {
            "type": "choice",
            "instructions": BEST_TEMPLATES[style["best"]],
            "criteria": dict(items),
        }
        oks = {
            f"ok_{c['id']}": {
                "type": "noul",
                "instructions": OK_TEMPLATES[style["ok"]].format(name=c["name"]),
            }
            for c in carriers
        }
        return {"best": best, **oks} if style["best_first"] else {**oks, "best": best}

    # ---- fair -------------------------------------------------------------------------------

    def _fair_state(self, world: dict[str, Any], rng: random.Random) -> tuple[Any, Format]:
        ship = world["shipment"]
        fmt: Format = rng.choice(("json", "table", "prose"))
        rules = rng.choice(RULES)
        deadline_date = date_of(world, ship["deadline_days"])
        required = [NEED_NAMES[c] for c in CAPS if ship["needs"][c]]
        not_required = [NEED_NAMES[c] for c in CAPS if not ship["needs"][c]]
        rows = []
        for c in world["carriers"]:
            total = total_price(c)
            rows.append(
                {
                    "c": c,
                    "all_in": money(total),
                    "budget_check": budget_check(ship["budget"] - total),
                    "deadline_check": deadline_check(ship["deadline_days"] - c["transit_days"]),
                }
            )
        if fmt == "json":
            state: dict[str, Any] = {
                "shipment": {
                    "ref": ship["ref"],
                    "shipper": ship["shipper"],
                    "lane": f"{ship['origin']} → {ship['destination']}",
                    "commodity": ship["commodity"],
                    "pickup": ship["pickup"],
                    "deadline": f"{days(ship['deadline_days'])} after pickup ({deadline_date.isoformat()})",
                    "budget": f"{money(ship['budget'])} all-in",
                    "required_services": required,
                    "not_required": not_required,
                },
                "rules": rules,
                "quotes": [
                    {
                        "id": r["c"]["id"],
                        "carrier": r["c"]["name"],
                        "all_in_price": r["all_in"],
                        "budget_check": r["budget_check"],
                        "transit_days": r["c"]["transit_days"],
                        "deadline_check": r["deadline_check"],
                        "hazmat_certified": FAIR_STATUS[r["c"]["caps"]["hazmat"]],
                        "liftgate": FAIR_STATUS[r["c"]["caps"]["liftgate"]],
                        "temperature_control": FAIR_STATUS[r["c"]["caps"]["temp"]],
                    }
                    for r in rows
                ],
            }
            return state, "json"
        header = rng.choice(
            (
                f"Load {ship['ref']} for {ship['shipper']}: {ship['commodity']}, {ship['origin']} to "
                f"{ship['destination']}. Pickup {ship['pickup']}.",
                f"{ship['shipper']} needs {ship['commodity']} moved from {ship['origin']} to "
                f"{ship['destination']} (ref {ship['ref']}), picking up {ship['pickup']}.",
                f"Shipment {ship['ref']} · {ship['origin']} → {ship['destination']} · {ship['commodity']} · "
                f"pickup {ship['pickup']}.",
            )
        )
        req_line = (
            f"Deadline: {days(ship['deadline_days'])} after pickup ({deadline_date.isoformat()}). "
            f"Budget: {money(ship['budget'])} all-in. Required: {', '.join(required)}."
            + (f" Not required: {', '.join(not_required)}." if not_required else "")
        )
        lines = [header, req_line, rules, ""]
        if fmt == "table":
            lines += [
                "| Carrier (id) | All-in | Budget check | Transit | Deadline check | Hazmat | Liftgate | Temp. control |",
                "|---|---|---|---|---|---|---|---|",
            ]
            for r in rows:
                c = r["c"]
                lines.append(
                    f"| {c['name']} ({c['id']}) | {r['all_in']} | {r['budget_check']} | {days(c['transit_days'])} "
                    f"| {r['deadline_check']} | {FAIR_STATUS[c['caps']['hazmat']]} "
                    f"| {FAIR_STATUS[c['caps']['liftgate']]} | {FAIR_STATUS[c['caps']['temp']]} |"
                )
            return "\n".join(lines), "table"
        lines.append("Quotes received:")
        for r in rows:
            c = r["c"]
            caps = "; ".join(
                f"{NEED_NAMES[cap]}: {FAIR_STATUS[c['caps'][cap]]}" for cap in rng.sample(CAPS, len(CAPS))
            )
            lines.append(
                f"- {c['name']} (id {c['id']}): all-in {r['all_in']}, {r['budget_check']}; "
                f"{days(c['transit_days'])} in transit, {r['deadline_check']}; {caps}."
            )
        return "\n".join(lines), "prose"

    # ---- stress -----------------------------------------------------------------------------

    def _cap_notes(self, carrier: dict[str, Any], rng: random.Random) -> str:
        parts = [rng.choice(CAP_PROSE[cap][carrier["caps"][cap]]) for cap in CAPS]
        parts.append(carrier["extra"])
        rng.shuffle(parts)
        return "; ".join(parts)

    def _fuel_text(self, carrier: dict[str, Any], rng: random.Random, mstyle: int) -> str:
        if rng.random() < 0.5:
            return f"{carrier['fuel_pct']}% of base"
        return money(carrier["fuel"], mstyle)

    def _stress_state(self, world: dict[str, Any], rng: random.Random) -> tuple[Any, Format]:
        ship = world["shipment"]
        fmt: Format = rng.choice(("email", "json", "table", "log"))
        rules = rng.choice(RULES)
        dstyle = rng.randrange(3)
        mstyle = rng.randrange(3)
        pickup = date_of(world, 0)
        deadline_date = date_of(world, ship["deadline_days"])
        need_lines = [
            rng.choice(NEED_PROSE[cap]) if ship["needs"][cap] else NO_NEED_PROSE[cap]
            for cap in rng.sample(CAPS, len(CAPS))
        ]
        if fmt == "json":
            state: dict[str, Any] = {
                "shipment": {
                    "ref": ship["ref"],
                    "shipper": ship["shipper"],
                    "origin": ship["origin"],
                    "destination": ship["destination"],
                    "commodity": ship["commodity"],
                    "pickup_date": date_text(pickup, dstyle),
                    "deliver_by": date_text(deadline_date, dstyle),
                    "budget_incl_fuel": money(ship["budget"], mstyle),
                    "requirements": need_lines,
                },
                "rules": rules,
                "quotes": [
                    {
                        "id": c["id"],
                        "carrier": c["name"],
                        "base_rate": money(c["base"], mstyle),
                        "fuel_surcharge": self._fuel_text(c, rng, mstyle),
                        "est_delivery": date_text(date_of(world, c["transit_days"]), dstyle),
                        "notes": self._cap_notes(c, rng),
                        "quote_valid_days": c["valid_days"],
                    }
                    for c in world["carriers"]
                ],
            }
            return state, "json"
        if fmt == "email":
            lines = [
                f"Subject: carrier quotes for {ship['ref']} ({ship['origin']} → {ship['destination']})",
                "",
                rng.choice(("Hi team,", "Bonjour,", "Hello all,")),
                f"{ship['shipper']} is shipping {ship['commodity']}. Pickup {date_text(pickup, dstyle)}; it must be "
                f"delivered by {date_text(deadline_date, dstyle)}. Budget {money(ship['budget'], mstyle)} including "
                "fuel.",
                " ".join(need_lines),
                rules,
                "",
                "Quotes so far:",
            ]
            for i, c in enumerate(world["carriers"], 1):
                lines.append(
                    f"{i}) {c['name']} (id {c['id']}): linehaul {money(c['base'], mstyle)} plus fuel surcharge "
                    f"{self._fuel_text(c, rng, mstyle)}. Estimated delivery "
                    f"{date_text(date_of(world, c['transit_days']), dstyle)}. {sentence(self._cap_notes(c, rng))}. "
                    f"Quote valid {c['valid_days']} days."
                )
            lines += ["", rng.choice(("Thanks,", "Merci,", "Cheers,")), "Dispatch"]
            return "\n".join(lines), "email"
        header = [
            f"Shipment {ship['ref']} for {ship['shipper']}: {ship['commodity']}, {ship['origin']} → "
            f"{ship['destination']}.",
            f"Pickup {date_text(pickup, dstyle)}. Deliver by {date_text(deadline_date, dstyle)}. "
            f"Budget {money(ship['budget'], mstyle)} (fuel included).",
            " ".join(need_lines),
            rules,
            "",
        ]
        if fmt == "table":
            lines = [
                *header,
                "| Carrier | id | Base rate | Fuel surcharge | Est. delivery | Notes |",
                "|---|---|---|---|---|---|",
            ]
            for c in world["carriers"]:
                lines.append(
                    f"| {c['name']} | {c['id']} | {money(c['base'], mstyle)} | {self._fuel_text(c, rng, mstyle)} "
                    f"| {date_text(date_of(world, c['transit_days']), dstyle)} | {self._cap_notes(c, rng)} |"
                )
            return "\n".join(lines), "table"
        lines = [*header, "Quote log:"]
        stamp = dt.datetime.combine(pickup - dt.timedelta(days=rng.randint(2, 6)), dt.time(8, 0))
        for c in world["carriers"]:
            stamp += dt.timedelta(minutes=rng.randint(7, 190))
            notes = json.dumps(self._cap_notes(c, rng), ensure_ascii=False)
            lines.append(
                f"{stamp:%Y-%m-%d %H:%M} QUOTE id={c['id']} carrier={json.dumps(c['name'], ensure_ascii=False)} "
                f"base={money(c['base'], mstyle)} fsc={json.dumps(self._fuel_text(c, rng, mstyle))} "
                f"eta={date_text(date_of(world, c['transit_days']), 0)} notes={notes}"
            )
        return "\n".join(lines), "log"


GENERATOR = CarrierPickGenerator()
