"""G21 `calendar_units`: calendar windows, business days, month ends, time zones and unit tolerances.

Each world is one of five kinds:

- ``window``: a return or price-adjustment window of N days, inclusive or exclusive;
- ``month_end``: a warranty or plan of M months that ends on the same day of the month, clamped
  to the month's last day (month ends and leap years);
- ``business``: a delivery commitment of K business days, excluding weekends and listed holidays;
- ``timezone``: a deadline in one zone and a submission time in another (no daylight-saving
  transitions: every time carries its UTC offset);
- ``units``: a measurement against a nominal value and a tolerance, in mm/in, kg/lb or °C/°F.

Questions: noul ``inside`` (date and time kinds) or ``pass`` (units), and, for the three date kinds
in some worlds, choice ``last`` (the latest still-valid date among four candidates). The full
specification is ``specs/families/calendar_units.md``.

Labels are fixed first with :func:`balanced_slot` (kind, noul truth, whether ``last`` is asked,
the gold's sorted position, whether a trap is wanted), then the scenario is built around them.
Traps are measured, not assumed: one naive reader per trap answers every question, and a trap is
recorded only when its reader gets an answer wrong in that rendering. Scenario draws are retried
(with the labels held fixed) until the wanted trap fires, or, for controls, until none does.
"""

from __future__ import annotations

import calendar
import datetime as dt
import random
from fractions import Fraction
from typing import Any

from s1bench.gens.base import FamilySpec, Generator, Rendered, balanced_slot
from s1bench.schema import Answer, Format, Regime

KINDS = ("window", "month_end", "business", "timezone", "units")
DATE_KINDS = ("window", "month_end", "business")
TRAPS = ("inclusive_boundary", "leap_day", "holiday_monday", "unit_tolerance", "zone_offset")
STRESS_ONLY = {"leap_day", "holiday_monday", "unit_tolerance", "zone_offset"}
KIND_TRAPS = {
    "window": ("inclusive_boundary", "leap_day"),
    "month_end": ("inclusive_boundary", "leap_day"),
    "business": ("inclusive_boundary", "holiday_monday"),
    "timezone": ("inclusive_boundary", "zone_offset"),
    "units": ("inclusive_boundary", "unit_tolerance"),
}
LETTER_SETS = ("ABCD", "PQRS", "KLMN", "WXYZ", "EFGH")
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
LEAP_YEARS = (2028, 2032)
YEARS = (2026, 2027, 2028, 2029, 2030, 2031, 2032)
MAX_TRIES = 400

# --------------------------------------------------------------------------------------------
# Vocabulary (render only; solve never reads it)
# --------------------------------------------------------------------------------------------

STORES = [
    "Quincaillerie Belle-Rive",
    "Boutique Saint-Roch",
    "Électro Fleuve",
    "Meubles Charlevoix",
    "Vélo Outaouais",
    "Sports Mauricie",
    "Librairie du Plateau",
    "Cuisine Kamouraska",
    "Plein Air Témiscouata",
    "Maison Lotbinière",
    "Atelier Bellechasse",
    "Comptoir Rimouski",
]
CUSTOMERS = [
    "Mélanie Gagnon",
    "Étienne Bouchard",
    "Annie Lavoie",
    "Karim Benali",
    "Sophie Côté",
    "Jean-Philippe Roy",
    "Nadia Pelletier",
    "Olivier Fortin",
    "Chloé Morin",
    "Samuel Ouellet",
    "Isabelle Girard",
    "Mathieu Caron",
]
PRODUCTS = [
    "cordless drill",
    "espresso machine",
    "pair of winter boots",
    "Wi-Fi router",
    "standing desk",
    "snow blower",
    "e-bike battery",
    "air purifier",
    "pair of hockey skates",
    "stand mixer",
    "camping stove",
    "robot vacuum",
    "dehumidifier",
    "office chair",
]
CARRIERS = ["Messagerie Trois-Rives", "Colipont", "Fret Urbain MTL", "Courrier Boréal", "Livraison Côte-Nord"]
HOLIDAY_NAMES = [
    "Journée du Fleuve",
    "Fête de la Moisson",
    "Lundi du Carnaval",
    "Congé de la Saint-Laurent",
    "Journée des Bâtisseurs",
    "Fête des Érables",
    "Congé des Patineurs",
    "Journée de la Batture",
]
PORTALS = [
    "rebate portal",
    "warranty registration form",
    "refund request form",
    "price-match claim form",
    "trade-in submission page",
    "bid submission portal",
]
ZONES = [
    # name, standard abbr, standard offset, daylight abbr, daylight offset
    ("Pacific", "PST", -480, "PDT", -420),
    ("Mountain", "MST", -420, "MDT", -360),
    ("Central", "CST", -360, "CDT", -300),
    ("Eastern", "EST", -300, "EDT", -240),
    ("Atlantic", "AST", -240, "ADT", -180),
    ("Newfoundland", "NST", -210, "NDT", -150),
    ("Central European", "CET", 60, "CEST", 120),
    ("UTC", "UTC", 0, "UTC", 0),
]
DEADLINE_TIMES = ("23:59", "17:00", "12:00", "20:00", "23:00", "18:30")
SUBMIT_PLACES = {
    "Pacific": ["Vancouver", "Victoria", "Kelowna"],
    "Mountain": ["Calgary", "Edmonton", "Banff"],
    "Central": ["Winnipeg", "Brandon", "Thunder Bay"],
    "Eastern": ["Gatineau", "Québec", "Sherbrooke", "Trois-Rivières"],
    "Atlantic": ["Moncton", "Halifax", "Charlottetown"],
    "Newfoundland": ["St. John's", "Gander"],
    "Central European": ["Lyon", "Bruxelles", "Genève"],
    "UTC": ["Reykjavik", "Dakar"],
}

UNIT_THEMES: dict[str, dict[str, Any]] = {
    "length": {
        "items": ["bushing bore", "shaft diameter", "bracket hole spacing", "spacer thickness", "pin length"],
        "measure": "dimension",
        "tool": ["inch micrometer", "caliper", "bore gauge", "height gauge"],
        "site": ["Usine Drummond", "Atelier Beauce Précision", "Machinage Granby", "Pièces Lévis"],
    },
    "mass": {
        "items": [
            "bag of dry mortar",
            "sack of green coffee",
            "drum of resin",
            "carton of nails",
            "bag of road salt",
        ],
        "measure": "net weight",
        "tool": ["platform scale", "floor scale", "bench scale"],
        "site": ["Entrepôt Fleuve-Est", "Dépôt Laurentien", "Centre Chaudière", "Quai Bas-Saint-Laurent"],
    },
    "temperature": {
        "items": ["vaccine fridge", "cold room", "proofing cabinet", "curing chamber", "dairy cooler"],
        "measure": "temperature",
        "tool": ["data logger", "probe thermometer", "wireless sensor"],
        "site": [
            "Pharmacie Saint-Jovite",
            "Fromagerie Kamouraska",
            "Boulangerie Lanaudière",
            "Clinique Magog",
        ],
    },
}
UNIT_SYMBOL = {"mm": "mm", "in": "in", "kg": "kg", "lb": "lb", "C": "°C", "F": "°F"}
SPEC_UNIT = {"length": "mm", "mass": "kg", "temperature": "C"}
ALT_UNIT = {"length": "in", "mass": "lb", "temperature": "F"}
CONVERSION_RULE = {
    "length": "1 in = 25.4 mm exactly.",
    "mass": "1 lb = 0.45359237 kg exactly.",
    "temperature": "°F = °C × 9/5 + 32; a temperature difference of 1.8 °F equals 1 °C.",
}

# --------------------------------------------------------------------------------------------
# Date and number helpers
# --------------------------------------------------------------------------------------------


def _d(iso: str) -> dt.date:
    return dt.date.fromisoformat(iso)


def _iso(day: dt.date) -> str:
    return day.isoformat()


def _add_months(day: dt.date, months: int, feb_days: int | None = None) -> dt.date:
    y, m = divmod(day.month - 1 + months, 12)
    year, month = day.year + y, m + 1
    last = calendar.monthrange(year, month)[1]
    if feb_days is not None and month == 2:
        last = feb_days
    return dt.date(year, month, min(day.day, last))


def _is_bday(day: dt.date, holidays: set[dt.date]) -> bool:
    return day.weekday() < 5 and day not in holidays


def _nth_bday(start: dt.date, k: int, holidays: set[dt.date]) -> dt.date:
    day, count = start, 0
    while count < k:
        day += dt.timedelta(days=1)
        if _is_bday(day, holidays):
            count += 1
    return day


def _bday_index(start: dt.date, day: dt.date, holidays: set[dt.date]) -> int:
    count, cur = 0, start
    while cur < day:
        cur += dt.timedelta(days=1)
        if _is_bday(cur, holidays):
            count += 1
    return count


def _holidays(world: dict[str, Any]) -> set[dt.date]:
    return {_d(h["date"]) for h in world["params"]["holidays"]}


def _local(stamp: str) -> dt.datetime:
    return dt.datetime.fromisoformat(stamp)


def _utc(point: dict[str, Any]) -> dt.datetime:
    return _local(point["local"]) - dt.timedelta(minutes=point["utc_offset_min"])


def _dec(x: Fraction, min_places: int = 0) -> str:
    """Exact decimal string of a terminating fraction."""
    sign = "-" if x < 0 else ""
    x = abs(x)
    for places in range(min_places, 16):
        scaled = x * 10**places
        if scaled.denominator == 1:
            digits = str(scaled.numerator).rjust(places + 1, "0")
            return sign + (f"{digits[:-places]}.{digits[-places:]}" if places else digits)
    raise ValueError(f"{x} does not terminate")


def _a(word: str) -> str:
    return f"{'an' if word[0] in 'aeiou' else 'a'} {word}"


def _ordinal(n: int) -> str:
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def _offset_text(minutes: int) -> str:
    sign = "+" if minutes >= 0 else "−"
    h, m = divmod(abs(minutes), 60)
    return f"UTC{sign}{h:02d}:{m:02d}"


# --------------------------------------------------------------------------------------------
# Gold
# --------------------------------------------------------------------------------------------


def last_valid(world: dict[str, Any]) -> dt.date:
    """The last date that still counts, for the three date kinds."""
    kind, p = world["kind"], world["params"]
    start = _d(p["start"])
    if kind == "window":
        n = p["days"] if p["convention"] == "inclusive" else p["days"] - 1
        return start + dt.timedelta(days=n)
    if kind == "month_end":
        end = _add_months(start, p["months"])
        return end if p["convention"] == "inclusive" else end - dt.timedelta(days=1)
    return _nth_bday(start, p["bdays"], _holidays(world))


def _deviation(p: dict[str, Any]) -> tuple[Fraction, Fraction]:
    """(measured - nominal, tolerance), both exact and in the spec unit."""
    q = p["quantity"]
    measured, tol = Fraction(p["measured"]), Fraction(p["tol"])
    if p["measured_unit"] != SPEC_UNIT[q]:
        measured = _to_spec_value(q, measured)
    if p["tol_unit"] != SPEC_UNIT[q]:
        tol = _to_spec_delta(q, tol)
    return measured - Fraction(p["nominal"]), tol


def _to_spec_value(quantity: str, x: Fraction) -> Fraction:
    if quantity == "length":
        return x * Fraction("25.4")
    if quantity == "mass":
        return x * Fraction("0.45359237")
    return (x - 32) * Fraction(5, 9)


def _to_spec_delta(quantity: str, x: Fraction) -> Fraction:
    if quantity == "temperature":
        return x * Fraction(5, 9)
    return _to_spec_value(quantity, x)


def _from_spec_value(quantity: str, x: Fraction) -> Fraction:
    if quantity == "length":
        return x / Fraction("25.4")
    if quantity == "mass":
        return x / Fraction("0.45359237")
    return x * Fraction(9, 5) + 32


def _latest_valid(candidates: dict[str, str], limit: dt.date) -> str | None:
    valid = [(d, oid) for oid, d in candidates.items() if _d(d) <= limit]
    return max(valid)[1] if valid else None


def solve_world(world: dict[str, Any]) -> dict[str, Answer]:
    kind = world["kind"]
    if kind == "units":
        dev, tol = _deviation(world["params"])
        return {"pass": abs(dev) <= tol}
    if kind == "timezone":
        p = world["params"]
        return {"inside": _utc(p["submit"]) <= _utc(p["deadline"])}
    limit = last_valid(world)
    gold: dict[str, Answer] = {"inside": _d(world["params"]["request"]) <= limit}
    if world["candidates"] is not None:
        best = _latest_valid(world["candidates"], limit)
        assert best is not None
        gold["last"] = best
    return gold


# --------------------------------------------------------------------------------------------
# Naive readers (traps)
# --------------------------------------------------------------------------------------------


def _naive_limit(world: dict[str, Any], trap: str) -> dt.date | None:
    """The last valid date a naive reader of ``trap`` would compute (date kinds), or None."""
    kind, p = world["kind"], world["params"]
    start = _d(p["start"])
    if trap == "inclusive_boundary":
        if kind == "window":
            n = p["days"] - 1 if p["convention"] == "inclusive" else p["days"]
            return start + dt.timedelta(days=n)
        if kind == "month_end":
            end = _add_months(start, p["months"])
            return end - dt.timedelta(days=1) if p["convention"] == "inclusive" else end
        return _nth_bday(start, p["bdays"] - 1, _holidays(world))
    if trap == "leap_day":
        if kind == "window":
            limit = last_valid(world)
            day = start + dt.timedelta(days=1)
            while day <= limit:
                if day.month == 2 and day.day == 29:
                    return limit + dt.timedelta(days=1)
                day += dt.timedelta(days=1)
            return limit
        if kind == "month_end":
            end = _add_months(start, p["months"], feb_days=28)
            return end if p["convention"] == "inclusive" else end - dt.timedelta(days=1)
        return None
    if trap == "holiday_monday" and kind == "business":
        return _nth_bday(start, p["bdays"], set())
    return None


def _naive_answers(world: dict[str, Any], trap: str) -> dict[str, Answer | None]:
    kind, p = world["kind"], world["params"]
    if kind in DATE_KINDS:
        limit = _naive_limit(world, trap)
        if limit is None:
            return {}
        out: dict[str, Answer | None] = {"inside": _d(p["request"]) <= limit}
        if world["candidates"] is not None:
            out["last"] = _latest_valid(world["candidates"], limit)
        return out
    if kind == "timezone":
        if trap == "inclusive_boundary":
            return {"inside": _utc(p["submit"]) < _utc(p["deadline"])}
        if trap == "zone_offset":
            return {"inside": _local(p["submit"]["local"]) <= _local(p["deadline"]["local"])}
        return {}
    dev, tol = _deviation(p)
    if trap == "inclusive_boundary":
        return {"pass": abs(dev) < tol}
    if trap == "unit_tolerance" and p["tol_unit"] != SPEC_UNIT[p["quantity"]]:
        return {"pass": abs(dev) <= Fraction(p["tol"])}
    return {}


def fired_traps(world: dict[str, Any], regime: str) -> list[str]:
    """Traps whose naive reader gets an answer wrong in this rendering."""
    gold = solve_world(world)
    fired = []
    for trap in KIND_TRAPS[world["kind"]]:
        if regime == "fair" and trap in STRESS_ONLY:
            continue
        naive = _naive_answers(world, trap)
        if any(naive[q] != gold[q] for q in naive):
            fired.append(trap)
    return fired


def _shapes(world: dict[str, Any], regime: str) -> list[str]:
    """Traps whose shape the rendering carries (shape:<trap> tags on controls)."""
    kind, p = world["kind"], world["params"]
    out: list[str] = []
    if kind in DATE_KINDS:
        limit = last_valid(world)
        dates = [_d(p["request"])] + [_d(x) for x in (world["candidates"] or {}).values()]
        if any(abs((x - limit).days) <= 1 for x in dates):
            out.append("inclusive_boundary")
        start = _d(p["start"])
        if regime == "stress" and kind == "window":
            span_end = max([limit, *dates])
            if any(start < dt.date(y, 2, 29) <= span_end for y in LEAP_YEARS):
                out.append("leap_day")
        if regime == "stress" and kind == "month_end":
            end = _add_months(start, p["months"])
            if (start.month, start.day) == (2, 29) or (end.month == 2 and calendar.isleap(end.year)):
                out.append("leap_day")
        if regime == "stress" and kind == "business" and p["holidays"]:
            out.append("holiday_monday")
    elif kind == "timezone":
        margin = (_utc(p["submit"]) - _utc(p["deadline"])).total_seconds() / 60
        if abs(margin) <= 10:
            out.append("inclusive_boundary")
        if regime == "stress" and p["submit"]["utc_offset_min"] != p["deadline"]["utc_offset_min"]:
            out.append("zone_offset")
    else:
        dev, tol = _deviation(p)
        if abs(abs(dev) - tol) <= tol / 10:
            out.append("inclusive_boundary")
        if regime == "stress" and p["tol_unit"] != SPEC_UNIT[p["quantity"]]:
            out.append("unit_tolerance")
    return [t for t in TRAPS if t in out]


# --------------------------------------------------------------------------------------------
# Generator
# --------------------------------------------------------------------------------------------


def _skewed(rng: random.Random, lo: int, hi: int) -> int:
    """An int in lo..hi, skewed toward lo."""
    if hi <= lo:
        return lo
    return lo + int((hi - lo + 1) * rng.random() ** 2.2)


def _random_day(rng: random.Random, year: int, months: tuple[int, int] = (1, 12)) -> dt.date:
    month = rng.randint(*months)
    return dt.date(year, month, rng.randint(1, calendar.monthrange(year, month)[1]))


class CalendarUnitsGenerator(Generator):
    spec = FamilySpec(
        code="G21",
        name="calendar_units",
        version=1,
        domain="reasoning",
        title="Calendar windows, business days, time zones and unit tolerances",
        skills=("date_arithmetic", "unit_conversion", "boundary_conventions"),
        default_count=150,
    )

    # ---------------------------------------------------------------- world

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        name = self.spec.name
        kind = KINDS[balanced_slot(name, index, len(KINDS), salt="kind")]
        truth = balanced_slot(name, index, 2, salt="truth") == 0
        ask_last = kind in DATE_KINDS and balanced_slot(name, index, 3, salt="ask") < 2
        rank = balanced_slot(name, index, 4, salt="rank")
        want_bait = balanced_slot(name, index, 5, salt="bait") < 3
        feasible = self._feasible_baits(kind, truth, ask_last)
        bait = rng.choice(feasible) if want_bait and feasible else None

        names = {
            "store": rng.choice(STORES),
            "customer": rng.choice(CUSTOMERS),
            "product": rng.choice(PRODUCTS),
            "carrier": rng.choice(CARRIERS),
            "ref": f"{rng.choice(['RMA', 'CLM', 'ORD', 'REQ', 'TKT'])}-{rng.randint(10000, 99999)}",
            "theme": rng.randrange(3),
        }
        world: dict[str, Any] = {}
        fallback: dict[str, Any] | None = None
        for _ in range(MAX_TRIES):
            params = getattr(self, f"_sample_{kind}")(rng, truth, bait)
            world = {
                "kind": kind,
                "names": names,
                "params": params,
                "candidates": None,
                "q_style": rng.randrange(3),
            }
            if ask_last:
                world["candidates"] = self._candidates(rng, world, rank, bait)
            if solve_world(world)[self._noul_id(kind)] != truth:
                continue
            fallback = fallback or world
            fired = fired_traps(world, "stress")
            if (bait is None and not fired) or (bait is not None and bait in fired):
                return world
        if fallback is None:
            raise RuntimeError(f"{name}: no world with the fixed label at index {index}")
        return fallback

    @staticmethod
    def _noul_id(kind: str) -> str:
        return "pass" if kind == "units" else "inside"

    @staticmethod
    def _feasible_baits(kind: str, truth: bool, ask_last: bool) -> list[str]:
        if kind == "window":
            return ["inclusive_boundary"] + (["leap_day"] if (not truth or ask_last) else [])
        if kind == "month_end":
            return ["inclusive_boundary"] + (["leap_day"] if (truth or ask_last) else [])
        if kind == "business":
            return ["inclusive_boundary", "holiday_monday"] if (truth or ask_last) else []
        if kind == "timezone":
            return ["zone_offset"] + (["inclusive_boundary"] if truth else [])
        return ["unit_tolerance"] + (["inclusive_boundary"] if truth else [])

    # window -----------------------------------------------------------------------------------

    def _sample_window(self, rng: random.Random, truth: bool, bait: str | None) -> dict[str, Any]:
        days = rng.choice([7, 10, 14, 15, 21, 30, 30, 45, 60, 90])
        convention = rng.choice(["inclusive", "exclusive"])
        if bait == "inclusive_boundary":
            convention = "inclusive" if truth else "exclusive"
        n_eff = days if convention == "inclusive" else days - 1
        if bait == "leap_day":
            feb29 = dt.date(rng.choice(LEAP_YEARS), 2, 29)
            start = feb29 - dt.timedelta(days=rng.randint(1, min(n_eff, 58)))
        else:
            start = _random_day(rng, rng.choice(YEARS))
        limit = start + dt.timedelta(days=n_eff)
        if bait == "inclusive_boundary":
            request = start + dt.timedelta(days=days)
        elif bait == "leap_day" and not truth:
            request = limit + dt.timedelta(days=1)
        elif truth:
            request = limit - dt.timedelta(days=_skewed(rng, 0, min(n_eff - 1, 25)))
        else:
            request = limit + dt.timedelta(days=_skewed(rng, 1, 30))
        return {
            "event": rng.choice(["delivery", "purchase"]),
            "start": _iso(start),
            "days": days,
            "convention": convention,
            "request": _iso(request),
        }

    # month_end --------------------------------------------------------------------------------

    def _sample_month_end(self, rng: random.Random, truth: bool, bait: str | None) -> dict[str, Any]:
        convention = rng.choice(["inclusive", "exclusive"])
        if bait == "inclusive_boundary":
            convention = "inclusive" if truth else "exclusive"
        months = rng.choice([1, 2, 3, 6, 12, 12, 18, 24, 36])
        if bait == "leap_day":
            # the end date must be Feb 29 of a leap year, so the start day is 29-31
            target = dt.date(rng.choice(LEAP_YEARS), 2, 1)
            for _ in range(50):
                months = rng.choice([1, 2, 3, 6, 12, 18, 24, 36])
                first = _add_months(target, -months)
                last_day = calendar.monthrange(first.year, first.month)[1]
                if last_day >= 29:
                    start = dt.date(first.year, first.month, rng.randint(29, last_day))
                    break
            else:
                months, start = 1, dt.date(target.year, 1, 31)
        elif rng.random() < 0.35:
            # month-end starts: the 29th-31st, or Feb 29 itself
            year = rng.choice(YEARS)
            if rng.random() < 0.25:
                year = rng.choice(LEAP_YEARS)
                start = dt.date(year, 2, 29)
            else:
                month = rng.choice([1, 3, 5, 7, 8, 10, 12, 4, 6, 9, 11])
                start = dt.date(year, month, rng.randint(29, calendar.monthrange(year, month)[1]))
        else:
            start = _random_day(rng, rng.choice(YEARS))
        end = _add_months(start, months)
        limit = end if convention == "inclusive" else end - dt.timedelta(days=1)
        if bait == "inclusive_boundary":
            request = end
        elif bait == "leap_day" and truth:
            request = limit
        elif truth:
            request = limit - dt.timedelta(days=_skewed(rng, 0, 40))
        else:
            request = limit + dt.timedelta(days=_skewed(rng, 1, 40))
        return {
            "plan": rng.choice(["warranty", "protection plan", "satisfaction guarantee"]),
            "start": _iso(start),
            "months": months,
            "convention": convention,
            "request": _iso(request),
        }

    # business ---------------------------------------------------------------------------------

    def _sample_business(self, rng: random.Random, truth: bool, bait: str | None) -> dict[str, Any]:
        bdays = rng.randint(2, 10)
        start = _random_day(rng, rng.choice(YEARS))
        horizon = start + dt.timedelta(days=bdays * 2 + 10)
        mondays = []
        day = start - dt.timedelta(days=14)
        while day <= horizon + dt.timedelta(days=14):
            if day.weekday() == 0:
                mondays.append(day)
            day += dt.timedelta(days=1)
        inside_mondays = [m for m in mondays if start < m <= _nth_bday(start, bdays, set())]
        n_hol = rng.choice([0, 1, 1, 2, 2, 3])
        if bait == "holiday_monday":
            n_hol = max(1, n_hol)
        chosen: list[dt.date] = []
        if bait == "holiday_monday" and inside_mondays:
            chosen.append(rng.choice(inside_mondays))
        pool = [m for m in mondays if m not in chosen]
        chosen += rng.sample(pool, max(0, n_hol - len(chosen)))
        names = rng.sample(HOLIDAY_NAMES, len(chosen))
        holidays = [{"date": _iso(d), "name": n} for d, n in sorted(zip(chosen, names, strict=True))]
        hol = set(chosen)
        limit = _nth_bday(start, bdays, hol)
        if bait == "inclusive_boundary" and truth:
            request = limit
        elif bait == "holiday_monday" and truth:
            naive = _nth_bday(start, bdays, set())
            options = [
                d
                for d in (naive + dt.timedelta(days=i) for i in range(1, (limit - naive).days + 1))
                if _is_bday(d, hol)
            ]
            request = rng.choice(options) if options else limit
        elif truth:
            request = _nth_bday(start, max(1, bdays - _skewed(rng, 0, bdays - 1)), hol)
        else:
            request = _nth_bday(start, bdays + _skewed(rng, 1, 5), hol)
        return {
            "start": _iso(start),
            "bdays": bdays,
            "holidays": holidays,
            "request": _iso(request),
        }

    # timezone ---------------------------------------------------------------------------------

    def _sample_timezone(self, rng: random.Random, truth: bool, bait: str | None) -> dict[str, Any]:
        summer = rng.random() < 0.5
        year = rng.choice(YEARS)
        if summer:
            day = dt.date(year, rng.randint(6, 8), rng.randint(5, 25))
        else:
            day = dt.date(year, rng.choice([1, 2]), rng.randint(8, 24))

        def pick_zone() -> tuple[str, str, int]:
            zname, sabbr, soff, dabbr, doff = rng.choice(ZONES)
            return (zname, dabbr, doff) if summer else (zname, sabbr, soff)

        z1 = pick_zone()
        z2 = pick_zone()
        hhmm = rng.choice(DEADLINE_TIMES)
        deadline_local = dt.datetime.combine(day, dt.time.fromisoformat(hhmm))
        if bait == "zone_offset":
            for _ in range(60):
                z2 = pick_zone()
                d = z2[2] - z1[2]
                if (truth and d > 0) or (not truth and d < 0):
                    break
            d = z2[2] - z1[2]
            margin = -rng.randint(0, d - 1) if truth and d > 0 else rng.randint(1, max(1, -d))
        elif bait == "inclusive_boundary":
            margin = 0
        elif truth:
            margin = -_skewed(rng, 0, 600)
        else:
            margin = _skewed(rng, 1, 600)
        deadline_utc = deadline_local - dt.timedelta(minutes=z1[2])
        submit_local = deadline_utc + dt.timedelta(minutes=margin + z2[2])
        return {
            "portal": rng.choice(PORTALS),
            "place": rng.choice(SUBMIT_PLACES[z2[0]]),
            "deadline": {
                "local": submit_fmt(deadline_local),
                "utc_offset_min": z1[2],
                "zone": z1[0],
                "abbr": z1[1],
            },
            "submit": {
                "local": submit_fmt(submit_local),
                "utc_offset_min": z2[2],
                "zone": z2[0],
                "abbr": z2[1],
            },
        }

    # units ------------------------------------------------------------------------------------

    def _sample_units(self, rng: random.Random, truth: bool, bait: str | None) -> dict[str, Any]:
        if bait == "unit_tolerance":
            quantity = "length" if truth else rng.choice(["mass", "temperature"])
        else:
            quantity = rng.choice(["length", "mass", "temperature"])
        spec = SPEC_UNIT[quantity]
        alt = ALT_UNIT[quantity]
        tol_unit = alt if (bait == "unit_tolerance" or rng.random() < 0.4) else spec
        if bait == "inclusive_boundary" and quantity == "mass":
            tol_unit = spec
        measured_unit = alt if rng.random() < 0.6 else spec
        if quantity == "length":
            nominal = Fraction(rng.randint(300, 15000), 100)
            tol = (
                Fraction(rng.choice([2, 5, 10, 15, 20, 25, 30, 50]), 100)
                if tol_unit == "mm"
                else Fraction(rng.choice([1, 2, 3, 4, 5, 8, 10, 15, 20]), 1000)
            )
            m_places = 2 if measured_unit == "mm" else 4
        elif quantity == "mass":
            nominal = Fraction(rng.choice([500, 1000, 2000, 5000, 10000, 20000, 22680, 25000, 40000]), 1000)
            tol = (
                Fraction(rng.choice([5, 10, 20, 25, 50, 100, 150, 250]), 1000)
                if tol_unit == "kg"
                else Fraction(rng.choice([1, 2, 5, 10, 20, 25, 50]), 100)
            )
            m_places = 3 if measured_unit == "kg" else 2
        else:
            nominal = Fraction(rng.choice([40, 50, 20, -180, 210, 270, 30, 120]), 10)
            tol_c = Fraction(rng.choice([5, 10, 15, 20, 25, 30]), 10)
            tol = tol_c if tol_unit == "C" else tol_c * Fraction(9, 5)
            m_places = 1 if measured_unit == "C" else 2
        tol_spec = tol if tol_unit == spec else _to_spec_delta(quantity, tol)
        if bait == "inclusive_boundary":
            measured_unit = spec
            m_places = 4 if quantity == "length" else 3 if quantity == "mass" else 1
            dev = tol_spec
        elif bait == "unit_tolerance":
            lo, hi = sorted([tol, tol_spec])
            dev = lo + (hi - lo) * Fraction(rng.randint(15, 85), 100)
        elif truth:
            dev = tol_spec * Fraction(rng.choice([0, 10, 25, 40, 55, 70, 80, 90, 95]), 100)
        else:
            dev = tol_spec * Fraction(rng.choice([105, 110, 120, 140, 160, 200, 250]), 100)
        sign = rng.choice([1, -1])
        value = nominal + sign * dev
        if quantity == "temperature":
            # temperatures are logged to 0.1 °C before any conversion, so °F values stay exact
            value = Fraction(round(value * 10), 10)
        if measured_unit != spec:
            value = _from_spec_value(quantity, value)
        q = Fraction(1, 10**m_places)
        measured = Fraction(round(value / q)) * q
        return {
            "quantity": quantity,
            "item": rng.choice(UNIT_THEMES[quantity]["items"]),
            "site": rng.choice(UNIT_THEMES[quantity]["site"]),
            "tool": rng.choice(UNIT_THEMES[quantity]["tool"]),
            "spec_unit": spec,
            "nominal": _dec(nominal, 1 if quantity == "temperature" else 2),
            "tol": _dec(tol, 1),
            "tol_unit": tol_unit,
            "measured": _dec(measured, 1),
            "measured_unit": measured_unit,
        }

    # candidates -------------------------------------------------------------------------------

    def _candidates(
        self, rng: random.Random, world: dict[str, Any], rank: int, bait: str | None
    ) -> dict[str, str]:
        limit = last_valid(world)
        if world["kind"] == "business":
            hol = _holidays(world)
            start = _d(world["params"]["start"])
            before = [
                d
                for d in (limit - dt.timedelta(days=i) for i in range(0, 12))
                if _is_bday(d, hol) and d > start
            ]
            after = [d for d in (limit + dt.timedelta(days=i) for i in range(1, 12)) if _is_bday(d, hol)]
        else:
            start = _d(world["params"]["start"])
            before = [d for d in (limit - dt.timedelta(days=i) for i in range(0, 12)) if d > start]
            after = [limit + dt.timedelta(days=i) for i in range(1, 12)]
        if not before:
            before = [limit]
        weights_b = [6 if i == 0 else 3 if i == 1 else 1 for i in range(len(before))]
        if bait in ("holiday_monday",):
            naive = _naive_limit(world, bait)
            assert naive is not None
            pref = [d for d in before if d > naive]
            gold = rng.choice(pref) if pref else before[0]
        elif bait == "inclusive_boundary" and rng.random() < 0.7:
            gold = before[0]
        else:
            gold = rng.choices(before, weights=weights_b)[0]
        n_after = rng.choice([1, 1, 2, 2, 3])
        weights_a = [5 if i == 0 else 2 if i < 3 else 1 for i in range(len(after))]
        picks_after: list[dt.date] = []
        while len(picks_after) < n_after:
            d = rng.choices(after, weights=weights_a)[0]
            if d not in picks_after:
                picks_after.append(d)
        lower = [d for d in before if d < gold] + [
            d for d in (gold - dt.timedelta(days=i) for i in range(12, 30)) if d > start
        ]
        picks_before: list[dt.date] = []
        while len(picks_before) < 3 - n_after and lower:
            d = rng.choice(lower[:8])
            lower.remove(d)
            picks_before.append(d)
        for d in after:
            if len(picks_after) + len(picks_before) >= 3:
                break
            if d not in picks_after:
                picks_after.append(d)
        others = picks_before + picks_after
        rng.shuffle(others)
        dates = [*others[:rank], gold, *others[rank:]]
        letters = rng.choice(LETTER_SETS)
        return {letters[i]: _iso(d) for i, d in enumerate(dates)}

    # ---------------------------------------------------------------- gold

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        return solve_world(world)

    def explain(self, world: dict[str, Any]) -> str | None:
        kind, p = world["kind"], world["params"]
        gold = solve_world(world)
        fired = fired_traps(world, "stress")
        tail = f"; stress traps: {', '.join(fired)}" if fired else "; stress control"
        if kind == "units":
            dev, tol = _deviation(p)
            return (
                f"units: deviation {_dec(dev)} {p['spec_unit']} vs tolerance {_dec(tol)} "
                f"{p['spec_unit']} -> pass {gold['pass']}{tail}"
            )
        if kind == "timezone":
            margin = int((_utc(p["submit"]) - _utc(p["deadline"])).total_seconds() // 60)
            return f"timezone: submission margin {margin:+d} min vs deadline -> inside {gold['inside']}{tail}"
        limit = last_valid(world)
        last = f"; last={gold['last']} ({world['candidates'][gold['last']]})" if "last" in gold else ""
        return f"{kind}: last valid day {_iso(limit)}; request {p['request']} -> inside {gold['inside']}{last}{tail}"

    # ---------------------------------------------------------------- rendering

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        state, fmt = _Renderer(world, regime, rng).state()
        traps = fired_traps(world, regime)
        control = not traps
        tags = [f"shape:{t}" for t in _shapes(world, regime)] if control else []
        near = "inclusive_boundary" in _shapes(world, regime)
        difficulty = 1 + (regime == "stress") + near + min(2, len(traps))
        return Rendered(
            request={"state": state, "questions": _questions(world)},
            format=fmt,
            difficulty=min(5, difficulty),
            traps=traps,
            control=control,
            tags=tags,
            constraints=_constraints(world),
        )


def submit_fmt(stamp: dt.datetime) -> str:
    return stamp.strftime("%Y-%m-%dT%H:%M")


# --------------------------------------------------------------------------------------------
# Questions and constraints
# --------------------------------------------------------------------------------------------


def _option_label(iso: str) -> str:
    day = _d(iso)
    return f"{WEEKDAYS[day.weekday()]} {iso}"


def _questions(world: dict[str, Any]) -> dict[str, Any]:
    kind, style, p = world["kind"], world["q_style"], world["params"]
    if kind == "units":
        text = [
            f"Does the measured {p['item']} pass the stated specification?",
            "Is the measurement within the stated tolerance of the nominal value?",
            f"Should the {p['item']} be accepted under the stated tolerance rule?",
        ][style]
        return {
            "pass": {
                "type": "noul",
                "instructions": text,
                "criteria": {"true": "Within tolerance: accept", "false": "Out of tolerance: reject"},
            }
        }
    texts = {
        "window": [
            "Under the stated policy, is the customer's request inside the window?",
            "Is the request accepted under the stated window rule?",
            "Does the request fall within the stated window?",
        ],
        "month_end": [
            "Is the claim covered under the stated coverage rule?",
            "Was the claim filed within the coverage period as defined?",
            "Under the stated rule, does the coverage still apply to this claim?",
        ],
        "business": [
            "Did the delivery meet the stated business-day commitment?",
            "Was the parcel delivered within the committed number of business days?",
            "Under the stated rule, was the delivery on time?",
        ],
        "timezone": [
            "Was the submission received in time under the stated deadline rule?",
            "Does the submission meet the deadline?",
            "Under the stated rule, does the submission count as on time?",
        ],
    }
    questions: dict[str, Any] = {
        "inside": {
            "type": "noul",
            "instructions": texts[kind][style],
            "criteria": {"true": "Yes, it counts", "false": "No, it is too late"},
        }
    }
    if world["candidates"] is not None:
        last_text = {
            "window": "Which listed date is the latest on which such a request would still be accepted?",
            "month_end": "Which listed date is the latest on which a claim would still be covered?",
            "business": "Which listed date is the latest delivery date that still meets the commitment?",
        }[kind]
        questions["last"] = {
            "type": "choice",
            "instructions": last_text,
            "criteria": {oid: _option_label(d) for oid, d in sorted(world["candidates"].items())},
        }
    return questions


def _constraints(world: dict[str, Any]) -> list[dict[str, Any]]:
    cands = world["candidates"]
    if cands is None:
        return []
    request = _d(world["params"]["request"])
    out = []
    ordered = sorted(cands.items(), key=lambda kv: kv[1])
    for i, (oid, iso) in enumerate(ordered):
        if request <= _d(iso):
            out.append({"kind": "implies", "a": {"q": "last", "is": oid}, "b": {"q": "inside", "is": True}})
        elif i + 1 < len(ordered) and request >= _d(ordered[i + 1][1]):
            out.append({"kind": "implies", "a": {"q": "last", "is": oid}, "b": {"q": "inside", "is": False}})
    return out


# --------------------------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------------------------

DATE_STYLES = ("iso", "long", "dmy", "wd_iso", "wd_long")


def _fmt_date(iso: str, style: str) -> str:
    day = _d(iso)
    month = calendar.month_name[day.month]
    if style == "iso":
        return iso
    if style == "long":
        return f"{month} {day.day}, {day.year}"
    if style == "dmy":
        return f"{day.day} {month[:3]} {day.year}"
    if style == "wd_iso":
        return f"{WEEKDAYS[day.weekday()][:3]} {iso}"
    return f"{WEEKDAYS[day.weekday()]}, {month} {day.day}, {day.year}"


def _fmt_stamp(point: dict[str, Any], style: int) -> str:
    local = _local(point["local"])
    off = point["utc_offset_min"]
    if style == 0:
        sign = "+" if off >= 0 else "-"
        h, m = divmod(abs(off), 60)
        return f"{point['local']}{sign}{h:02d}:{m:02d}"
    if style == 1:
        return f"{local:%Y-%m-%d %H:%M} {point['abbr']} ({_offset_text(off)})"
    hour = local.hour % 12 or 12
    ampm = "a.m." if local.hour < 12 else "p.m."
    return (
        f"{WEEKDAYS[local.weekday()][:3]} {calendar.month_name[local.month][:3]} {local.day} {local.year}, "
        f"{hour}:{local.minute:02d} {ampm} {point['zone']} time ({_offset_text(off)})"
    )


def _num(x: str, unit: str) -> str:
    return f"{x} {UNIT_SYMBOL[unit]}"


class _Renderer:
    def __init__(self, world: dict[str, Any], regime: Regime, rng: random.Random):
        self.w = world
        self.p = world["params"]
        self.n = world["names"]
        self.regime = regime
        self.rng = rng
        self.fair = regime == "fair"
        self.ds = rng.choice(DATE_STYLES) if not self.fair else rng.choice(("iso", "wd_iso"))

    def date(self, iso: str) -> str:
        return _fmt_date(iso, self.ds)

    def state(self) -> tuple[Any, Format]:
        kind = self.w["kind"]
        rules, facts, record, intro = getattr(self, f"_{kind}")()
        options = self._option_facts() if self.w["candidates"] is not None else []
        formats: list[Format] = (
            ["prose", "json", "table", "email"] if self.fair else ["json", "log", "table", "email", "prose"]
        )
        if kind in ("timezone", "units") and not self.fair:
            formats = ["json", "log", "table", "prose"]
        fmt: Format = self.rng.choice(formats)
        if fmt == "json":
            state: dict[str, Any] = {"policy": " ".join(rules), "record": dict(record)}
            if facts and self.fair:
                state["computed"] = facts
            if options:
                state["candidate_dates"] = options
            return state, fmt
        if fmt == "table":
            lines = [intro, "", *rules, "", "| field | value |", "|---|---|"]
            lines += [f"| {k.replace('_', ' ')} | {v} |" for k, v in record.items()]
            if facts and self.fair:
                lines += ["", "Computed:", *[f"- {f}" for f in facts]]
            if options:
                lines += ["", "Candidate dates:", *[f"- {o}" for o in options]]
            return "\n".join(lines), fmt
        if fmt == "log":
            lines = [f"# {intro}", *[f"# {r}" for r in rules]]
            lines += [f"{k}={v}" for k, v in record.items()]
            if options:
                lines += [f"candidate {o}" for o in options]
            return "\n".join(lines), fmt
        if fmt == "email":
            sender = self.rng.choice(
                ["Service client", "Soutien technique", "Back office", "Claims desk", "Ops"]
            )
            body = [
                f"From: {sender} <{self.rng.choice(['service', 'support', 'claims', 'ops'])}@{self.rng.choice(['fleuve', 'rive', 'colis', 'boreal'])}.example>",
                f"Subject: {self.n['ref']} – {self.rng.choice(['please confirm', 'eligibility check', 'review needed', 'quick question'])}",
                "",
                intro,
                "",
                *[f"{k.replace('_', ' ').capitalize()}: {v}" for k, v in record.items()],
                "",
                *rules,
            ]
            if facts and self.fair:
                body += ["", *facts]
            if options:
                body += ["", "Dates under discussion:", *options]
            return "\n".join(body), fmt
        parts = [intro, *rules, *[f"{k.replace('_', ' ').capitalize()}: {v}." for k, v in record.items()]]
        if facts and self.fair:
            parts += facts
        if options:
            parts.append("Candidate dates: " + "; ".join(options) + ".")
        return " ".join(parts), "prose"

    # per-option facts --------------------------------------------------------------------------

    def _option_facts(self) -> list[str]:
        out = []
        kind, p = self.w["kind"], self.p
        start = _d(p["start"])
        for oid, iso in sorted(self.w["candidates"].items(), key=lambda kv: kv[1]):
            label = f"{oid}: {self.date(iso)}"
            if self.fair:
                day = _d(iso)
                if kind == "window":
                    label += f" (day {(day - start).days} after {p['event']})"
                elif kind == "month_end":
                    end = _add_months(start, p["months"])
                    diff = (day - end).days
                    rel = (
                        "the coverage end date"
                        if diff == 0
                        else f"{abs(diff)} day{'s' if abs(diff) != 1 else ''} {'after' if diff > 0 else 'before'} the coverage end date"
                    )
                    label += f" ({rel})"
                else:
                    label += f" (business day {_bday_index(start, day, _holidays(self.w))} after the order)"
            out.append(label)
        return out

    # kinds -------------------------------------------------------------------------------------

    def _window(self) -> tuple[list[str], list[str], dict[str, str], str]:
        p, n = self.p, self.n
        days, ev = p["days"], p["event"]
        theme = n["theme"]
        what = ["return", "price adjustment", "exchange"][theme]
        if p["convention"] == "inclusive":
            rule = self.rng.choice(
                [
                    f"{n['store']} policy: {_a(what)} may be requested up to and including the {_ordinal(days)} day after {ev}. The {ev} date is day 0.",
                    f"{_a(what).capitalize()} request is accepted within {days} days of {ev}, counting the {ev} date as day 0; a request on day {days} is still accepted.",
                    f"{what.capitalize()} window: {days} days from {ev}, inclusive. Day 0 is the {ev} date, and day {days} still counts.",
                ]
            )
        else:
            rule = self.rng.choice(
                [
                    f"{n['store']} policy: {_a(what)} must be requested before the {_ordinal(days)} day after {ev}. The {ev} date is day 0, so a request on day {days} is too late.",
                    f"{_a(what).capitalize()} request is accepted only if made less than {days} days after {ev}; the {ev} date is day 0 and day {days} is already outside the window.",
                    f"{what.capitalize()} window: {days} days from {ev}, exclusive. Day 0 is the {ev} date; a request on day {days} or later is refused.",
                ]
            )
        rules = [rule]
        record = {
            "reference": n["ref"],
            "customer": n["customer"],
            "item": n["product"],
            f"{ev}_date": self.date(p["start"]),
            "request_date": self.date(p["request"]),
        }
        facts = []
        if self.fair:
            diff = (_d(p["request"]) - _d(p["start"])).days
            facts.append(f"The request came {diff} days after {ev} (day {diff}).")
        intro = self.rng.choice(
            [
                f"{n['customer']} contacted {n['store']} about {_a(what)} on {_a(n['product'])}.",
                f"{what.capitalize()} request {n['ref']} at {n['store']}.",
                f"Case note from the {n['store']} service desk ({n['ref']}).",
            ]
        )
        return rules, facts, record, intro

    def _month_end(self) -> tuple[list[str], list[str], dict[str, str], str]:
        p, n = self.p, self.n
        months, plan = p["months"], p["plan"]
        span = f"{months} month{'s' if months != 1 else ''}"
        base = self.rng.choice(
            [
                f"The {plan} runs {span} from the purchase date and ends on the same day of the month {span} later; if that month has no such day, it ends on that month's last day.",
                f"Coverage term: {span}. The end date is the purchase date's day of the month, {span} on; when that month is too short, the end date is the month's last day.",
                f"{n['store']} {plan}: {span} from purchase, ending on the matching day of the month (or the last day of a shorter month).",
            ]
        )
        if p["convention"] == "inclusive":
            tail = self.rng.choice(
                ["A claim filed on the end date is covered.", "The end date itself is still covered."]
            )
        else:
            tail = self.rng.choice(
                [
                    "A claim must be filed before the end date; a claim filed on the end date is not covered.",
                    "Coverage stops at the start of the end date, so the end date itself is not covered.",
                ]
            )
        record = {
            "reference": n["ref"],
            "customer": n["customer"],
            "item": n["product"],
            "purchase_date": self.date(p["start"]),
            "claim_date": self.date(p["request"]),
        }
        facts = []
        if self.fair:
            start = _d(p["start"])
            end = _add_months(start, months)
            clamped = end.day != start.day
            facts.append(
                f"Coverage end date under this rule: {_iso(end)} ({span} after {_iso(start)}"
                + (", moved to the last day of that month" if clamped else "")
                + ")."
            )
            diff = (_d(p["request"]) - end).days
            facts.append(
                "The claim was filed on the coverage end date."
                if diff == 0
                else f"The claim was filed {abs(diff)} day{'s' if abs(diff) != 1 else ''} {'after' if diff > 0 else 'before'} the coverage end date."
            )
        intro = self.rng.choice(
            [
                f"{plan.capitalize()} claim from {n['customer']} for {_a(n['product'])}.",
                f"Claim {n['ref']} under the {n['store']} {plan}.",
                f"{n['store']} claims queue, {plan} review.",
            ]
        )
        return [base, tail], facts, record, intro

    def _business(self) -> tuple[list[str], list[str], dict[str, str], str]:
        p, n = self.p, self.n
        k = p["bdays"]
        rule = self.rng.choice(
            [
                f"{n['carrier']} commits to delivery within {k} business days: delivery on or before the {_ordinal(k)} business day after the order date meets the commitment.",
                f"Service commitment: {k} business days. A parcel delivered on or before business day {k} after the order is on time.",
            ]
        )
        days_rule = (
            "Business days are Monday to Friday, excluding the holidays listed. The order date itself is not counted; "
            "the first business day after it is business day 1."
        )
        hols = (
            "; ".join(f"{h['name']} ({self.date(h['date'])})" for h in p["holidays"])
            if p["holidays"]
            else "none in this period"
        )
        record = {
            "order": n["ref"],
            "shipper": n["store"],
            "order_date": self.date(p["start"]),
            "delivered": self.date(p["request"]),
            "holidays": hols,
        }
        facts = []
        if self.fair:
            idx = _bday_index(_d(p["start"]), _d(p["request"]), _holidays(self.w))
            facts.append(
                f"The parcel was delivered on business day {idx} after the order (weekends and listed holidays excluded)."
            )
        intro = self.rng.choice(
            [
                f"Delivery audit for order {n['ref']} shipped with {n['carrier']}.",
                f"{n['store']} asks whether {n['carrier']} kept its delivery commitment.",
                f"On-time check, carrier {n['carrier']}.",
            ]
        )
        return [rule, days_rule], facts, record, intro

    def _timezone(self) -> tuple[list[str], list[str], dict[str, str], str]:
        p, n = self.p, self.n
        dl, sb = p["deadline"], p["submit"]
        style = self.rng.randrange(3)
        dl_local = _local(dl["local"])
        rule = (
            f"The {p['portal']} closes at {dl_local:%H:%M} on {_iso(dl_local.date())}, {dl['zone']} time "
            f"({_offset_text(dl['utc_offset_min'])}). A submission received at or before that instant counts; "
            "one received after it does not. Every time below carries its UTC offset."
        )
        record = {
            "reference": n["ref"],
            "deadline": _fmt_stamp(dl, style),
            "submitted_from": p["place"],
            "received": _fmt_stamp(sb, style),
        }
        facts = []
        if self.fair:
            margin = int((_utc(sb) - _utc(dl)).total_seconds() // 60)
            conv = _utc(sb) + dt.timedelta(minutes=dl["utc_offset_min"])
            rel = (
                "exactly at the deadline"
                if margin == 0
                else f"{abs(margin)} minutes {'after' if margin > 0 else 'before'} the deadline"
            )
            facts.append(
                f"Converted to {dl['zone']} time, the submission was received at {conv:%Y-%m-%d %H:%M}, {rel}."
            )
        intro = self.rng.choice(
            [
                f"{n['customer']} used the {n['store']} {p['portal']} from {p['place']}.",
                f"Late-submission review for {n['ref']}.",
                f"Submission log excerpt, {p['portal']}.",
            ]
        )
        return [rule], facts, record, intro

    def _units(self) -> tuple[list[str], list[str], dict[str, str], str]:
        p = self.p
        q = p["quantity"]
        theme = UNIT_THEMES[q]
        spec = p["spec_unit"]
        rule = (
            f"Specification for the {p['item']}: {theme['measure']} {_num(p['nominal'], spec)} ± {_num(p['tol'], p['tol_unit'])}. "
            "It passes when the measured value differs from nominal by no more than the tolerance; "
            "a deviation exactly equal to the tolerance passes."
        )
        rules = [rule, f"Conversions: {CONVERSION_RULE[q]}"]
        record = {
            "site": p["site"],
            "instrument": p["tool"],
            "item": p["item"],
            "reading": _num(p["measured"], p["measured_unit"]),
        }
        facts = []
        if self.fair:
            dev, tol = _deviation(p)
            measured = Fraction(p["nominal"]) + dev
            sym = UNIT_SYMBOL[spec]
            rel = (
                "exactly at nominal"
                if dev == 0
                else f"{_dec(abs(dev))} {sym} {'above' if dev > 0 else 'below'} nominal"
            )
            facts.append(f"Reading in {sym}: {_dec(measured)} {sym}, which is {rel}.")
            facts.append(f"Tolerance in {sym}: ±{_dec(tol)} {sym}.")
        intro = self.rng.choice(
            [
                f"Incoming inspection at {p['site']}.",
                f"QC check on {_a(p['item'])} ({p['tool']}).",
                f"{p['site']}: {theme['measure']} check.",
            ]
        )
        return rules, facts, record, intro


GENERATOR = CalendarUnitsGenerator()
