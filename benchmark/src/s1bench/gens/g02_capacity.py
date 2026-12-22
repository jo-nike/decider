"""G02 `capacity`: trailer, door-lane and route capacity checks.

A load (2 to 40 manifest lines: pallets, cases, crates, totes, bags) is checked against a capacity
in one dimension: weight (kg or lb), volume (m³ or ft³), pallet positions, or parcel count. Lines
may mix units, carry pallet or crate tare that the stated rule includes or excludes, convert cases
to pallets, or arrive as a late addition. Questions: does the load exceed the assigned unit's
capacity (`over`), what share of it does the load use (`band`), and which of 3 to 5 units is the
smallest that takes it (`pick`). Gold rules are in ``specs/families/capacity.md``.

Labels are fixed first, with :func:`balanced_slot` (one salt per attribute), and the load is then
built around them: the regular lines are drawn, and one adjuster line in the capacity's own unit
lands the exact total inside the label's interval.
"""

from __future__ import annotations

import math
import random
from fractions import Fraction
from typing import Any

from s1bench.gens.base import FamilySpec, Generator, Rendered, balanced_slot
from s1bench.schema import Answer, Format, Regime

# --------------------------------------------------------------------------------------------
# Units and gold arithmetic
# --------------------------------------------------------------------------------------------

LB = Fraction(45359237, 100_000_000)  # kg per lb (exact, international pound)
FT3 = Fraction(28316846592, 1_000_000_000)  # litres per cubic foot (exact)
FACTOR: dict[str, Fraction] = {
    "kg": Fraction(1),
    "lb": LB,
    "L": Fraction(1),
    "ft3": FT3,
    "pallet": Fraction(1),
    "case": Fraction(1),
    "parcel": Fraction(1),
}
# What a reader who takes every printed number at face value multiplies by (L is printed in m³).
FACE: dict[str, Fraction] = {
    "kg": Fraction(1),
    "lb": Fraction(1),
    "L": Fraction(1, 1000),
    "ft3": Fraction(1),
    "pallet": Fraction(1),
    "case": Fraction(1),
    "parcel": Fraction(1),
}
DIM_UNITS = {"weight": ("kg", "lb"), "volume": ("L", "ft3"), "pallets": ("pallet",), "parcels": ("parcel",)}
# Smallest non-zero distance between the load and a capacity (base units) so rounded fair figures
# never mislead, and the same for utilisation against a band boundary.
DELTA = {"weight": Fraction(1), "volume": Fraction(50), "pallets": Fraction(1), "parcels": Fraction(1)}
EPS = Fraction(1, 1000)
BOUNDS = (Fraction(1, 2), Fraction(4, 5), Fraction(1))
BAND_LEVELS = [
    "Under 50% of capacity",
    "50% to under 80% of capacity",
    "80% to under 100% of capacity",
    "100% of capacity or more",
]
TRAPS = ("unit_mix", "tare_rule", "off_by_one_item", "thousands_separator")
APPLICABLE = {
    "weight": TRAPS,
    "volume": ("unit_mix", "off_by_one_item"),
    "pallets": ("unit_mix", "off_by_one_item"),
    "parcels": ("off_by_one_item",),
}

# (questions, over gold, band gold) per plan slot; over true 5/10, band levels 2/2/2/2.
PLANS: list[tuple[tuple[str, ...], bool | None, int | None]] = [
    (("over",), True, None),
    (("over",), True, None),
    (("over",), True, None),
    (("over",), True, None),
    (("over",), False, None),
    (("over",), False, None),
    (("band",), None, 0),
    (("band",), None, 1),
    (("band",), None, 2),
    (("band",), None, 3),
    (("over", "band"), True, 3),
    (("over", "band"), False, 0),
    (("over", "band"), False, 1),
    (("over", "band"), False, 2),
    (("pick",), None, None),
    (("pick",), None, None),
    (("pick",), None, None),
    (("pick",), None, None),
    (("pick",), None, None),
]


def line_amount(line: dict[str, Any], dimension: str, include_tare: bool) -> Fraction:
    """A manifest line in base units (kg, L, pallet positions, parcels), exactly."""
    count, per, unit = line["count"], line["per"], line["unit"]
    if dimension == "weight":
        raw = count * per + (count * line["tare_per"] if include_tare else 0)
        return raw * FACTOR[unit]
    if dimension == "volume":
        return count * per * FACTOR[unit]
    if dimension == "pallets":
        return Fraction(count if unit == "pallet" else -(-count // per))
    return Fraction(count * per)


def capacity(res: dict[str, Any]) -> Fraction:
    return res["amount"] * FACTOR[res["unit"]]


def band_level(load: Fraction, cap: Fraction) -> int:
    u = load / cap
    return sum(u >= b for b in BOUNDS)


def _milli(value: int) -> Fraction:
    """A period-thousands number misread as a decimal: 1.250 -> 1.25."""
    return Fraction(value, 1000) if value >= 1000 else Fraction(value)


def evaluate(
    world: dict[str, Any],
    *,
    face: bool = False,
    flip_tare: bool = False,
    drop_late: bool = False,
    milli: bool = False,
) -> dict[str, Answer]:
    """The gold (no flags), or the answers of a naive reader (flags)."""
    dim = world["dimension"]
    include = world["include_tare"] != flip_tare

    def num(v: int) -> Fraction:
        return _milli(v) if milli else Fraction(v)

    def amount(line: dict[str, Any]) -> Fraction:
        if not (face or milli):
            return line_amount(line, dim, include)
        count, per, unit = num(line["count"]), num(line["per"]), line["unit"]
        factor = FACE[unit] if face else FACTOR[unit]
        if dim == "weight":
            return (count * per + (count * num(line["tare_per"]) if include else 0)) * factor
        if dim == "volume":
            return count * per * factor
        if dim == "pallets":
            if unit == "pallet":
                return count
            return count / per if face else Fraction(-(-line["count"] // line["per"]))
        return count * per

    def cap(res: dict[str, Any]) -> Fraction:
        factor = FACE[res["unit"]] if face else FACTOR[res["unit"]]
        return num(res["amount"]) * factor

    load = sum((amount(x) for x in world["lines"] if not (drop_late and x["late"])), Fraction(0))
    gold: dict[str, Answer] = {}
    for qid in world["questions"]:
        if qid == "over":
            gold[qid] = load > cap(world["resource"])
        elif qid == "band":
            gold[qid] = band_level(load, cap(world["resource"]))
        else:
            fits = [(cap(c), c["id"]) for c in world["candidates"] if load <= cap(c)]
            gold[qid] = min(fits)[1] if fits else "none"
    return gold


def total(world: dict[str, Any], include_tare: bool | None = None) -> Fraction:
    include = world["include_tare"] if include_tare is None else include_tare
    return sum((line_amount(x, world["dimension"], include) for x in world["lines"]), Fraction(0))


def shapes(world: dict[str, Any], regime: str) -> list[str]:
    """Trap-shaped features present in this rendering (whether or not they fire), in TRAPS order.

    Fair states precomputed totals in one unit, includes the late line and uses an unambiguous
    number format, so only the tare rule can matter there.
    """
    stress = regime == "stress"
    lines = world["lines"]
    units = {x["unit"] for x in lines} | {c["unit"] for c in world["candidates"] or []}
    if world["resource"]:
        units.add(world["resource"]["unit"])
    out = []
    if stress and (len(units) > 1 or any(x["unit"] == "case" for x in lines)):
        out.append("unit_mix")
    if any(x["tare_per"] for x in lines):
        out.append("tare_rule")
    if stress and any(x["late"] for x in lines):
        out.append("off_by_one_item")
    if stress and world["style"]["sep"] == "period":
        out.append("thousands_separator")
    return out


NAIVE: dict[str, dict[str, bool]] = {
    "unit_mix": {"face": True},
    "tare_rule": {"flip_tare": True},
    "off_by_one_item": {"drop_late": True},
    "thousands_separator": {"milli": True},
}


def fired_traps(world: dict[str, Any], regime: str) -> list[str]:
    """Traps whose naive reading changes at least one asked answer in this rendering."""
    gold = evaluate(world)
    return [t for t in shapes(world, regime) if evaluate(world, **NAIVE[t]) != gold]


# --------------------------------------------------------------------------------------------
# Vocabulary (fictional carriers and sites; Québec place names)
# --------------------------------------------------------------------------------------------

CARRIERS = [
    "Transports Boréal",
    "Camionnage Fleurdelys",
    "Fret Nordet",
    "Linéaire Express",
    "Messagerie Outaouais",
    "Groupe Routier Mauricie",
    "Trans-Saguenay Logistique",
    "Colipont",
    "Remorquage Cap-Rouge",
    "Distribution Haute-Côte",
]
SITES = [
    "Centre de distribution Lévis",
    "Quai Saint-Hyacinthe",
    "Entrepôt Drummondville",
    "Hub Trois-Rivières",
    "Terminal Rimouski",
    "Plateforme Sherbrooke",
    "Dépôt Granby",
    "Cross-dock Boucherville",
    "Quai Victoriaville",
    "Entrepôt Saguenay",
    "Terminal Valleyfield",
    "Dépôt Saint-Jérôme",
]
GOODS = {
    "weight": [
        "maple syrup",
        "canned tomatoes",
        "bottled water",
        "auto parts",
        "floor tiles",
        "pet food",
        "fasteners",
        "cider",
        "detergent",
        "printing paper",
        "frozen fries",
        "cheese curds",
        "roof shingles",
        "potting soil",
        "steel brackets",
        "motor oil",
        "rice",
        "glass jars",
    ],
    "volume": [
        "insulation batts",
        "foam cushions",
        "paper towels",
        "lampshades",
        "empty bins",
        "pillows",
        "bubble wrap",
        "patio chairs",
        "toilet paper",
        "sports nets",
        "cereal",
        "plastic tubs",
    ],
    "pallets": [
        "bottled water",
        "pet food",
        "detergent",
        "canned soup",
        "diapers",
        "snack chips",
        "maple syrup",
        "paper plates",
        "juice boxes",
        "kitty litter",
        "flour",
        "batteries",
    ],
    "parcels": [
        "Zone A",
        "Zone B",
        "Zone C",
        "Zone D",
        "Zone E",
        "Zone F",
        "Zone G",
        "Zone H",
        "Zone J",
        "Zone K",
    ],
}
# Resource types per dimension: (type label, unit, capacity amount in that unit).
RESOURCES: dict[str, list[tuple[str, str, int]]] = {
    "weight": [
        ("53-ft dry van", "kg", 19500),
        ("53-ft dry van", "lb", 43000),
        ("48-ft flatbed", "kg", 20400),
        ("48-ft flatbed", "lb", 45000),
        ("26-ft straight truck", "kg", 4500),
        ("26-ft straight truck", "lb", 10000),
        ("28-ft pup trailer", "kg", 10200),
        ("28-ft pup trailer", "lb", 22500),
        ("reefer trailer", "kg", 18100),
        ("reefer trailer", "lb", 40000),
        ("cube van", "kg", 3200),
        ("cube van", "lb", 7000),
        ("tandem chassis", "kg", 24000),
        ("tandem chassis", "lb", 52900),
        ("B-train lead", "kg", 22700),
        ("five-ton truck", "kg", 5000),
        ("five-ton truck", "lb", 11000),
        ("40-ft container", "kg", 26500),
    ],
    "volume": [
        ("53-ft dry van", "ft3", 3800),
        ("53-ft dry van", "L", 101000),
        ("48-ft trailer", "ft3", 3400),
        ("48-ft trailer", "L", 96000),
        ("40-ft high-cube container", "L", 76000),
        ("40-ft high-cube container", "ft3", 2690),
        ("20-ft container", "L", 33000),
        ("20-ft container", "ft3", 1170),
        ("26-ft straight truck", "L", 45000),
        ("26-ft straight truck", "ft3", 1600),
        ("cube van", "L", 17000),
        ("cube van", "ft3", 600),
        ("28-ft pup trailer", "L", 54000),
        ("28-ft pup trailer", "ft3", 1900),
    ],
    "pallets": [
        ("53-ft trailer", "pallet", 26),
        ("48-ft trailer", "pallet", 24),
        ("40-ft container", "pallet", 20),
        ("28-ft pup trailer", "pallet", 14),
        ("26-ft straight truck", "pallet", 12),
        ("door staging lane", "pallet", 18),
        ("door staging lane", "pallet", 22),
        ("cross-dock lane", "pallet", 30),
        ("cube van", "pallet", 6),
        ("door staging lane", "pallet", 10),
        ("53-ft reefer", "pallet", 28),
        ("door staging lane", "pallet", 16),
    ],
    "parcels": [
        ("step van route", "parcel", 220),
        ("cargo van route", "parcel", 140),
        ("e-cargo bike route", "parcel", 45),
        ("parcel cage", "parcel", 60),
        ("box truck route", "parcel", 320),
        ("sprinter route", "parcel", 180),
        ("sort-lane door slot", "parcel", 400),
        ("rural route", "parcel", 110),
        ("downtown walker route", "parcel", 75),
        ("parcel cage", "parcel", 90),
    ],
}
# Line kinds: (kind, plural, per range per unit, tare range per unit or None)
WEIGHT_KINDS = {
    "kg": [
        ("pallet", "pallets", (250, 1100), (18, 30)),
        ("case", "cases", (6, 40), None),
        ("crate", "crates", (80, 600), (10, 45)),
        ("drum", "drums", (150, 260), None),
        ("roll", "rolls", (200, 900), None),
        ("bundle", "bundles", (40, 400), None),
    ],
    "lb": [
        ("pallet", "pallets", (550, 2400), (40, 66)),
        ("case", "cases", (12, 90), None),
        ("crate", "crates", (180, 1300), (22, 100)),
        ("drum", "drums", (330, 570), None),
        ("roll", "rolls", (440, 2000), None),
        ("bundle", "bundles", (90, 880), None),
    ],
}
VOLUME_KINDS = {
    "L": [
        ("tote", "totes", (300, 1200)),
        ("pallet", "pallets", (1200, 2400)),
        ("carton", "cartons", (40, 200)),
        ("crate", "crates", (500, 3000)),
    ],
    "ft3": [
        ("tote", "totes", (10, 42)),
        ("pallet", "pallets", (40, 85)),
        ("carton", "cartons", (2, 7)),
        ("crate", "crates", (18, 105)),
    ],
}
PARCEL_KINDS = [("bag", "bags", (10, 40)), ("tote", "totes", (8, 25)), ("cage", "cages", (40, 90))]
ID_POOLS = [
    (
        [
            "alma",
            "beauce",
            "chambly",
            "dorval",
            "estrie",
            "gaspe",
            "hudson",
            "joliette",
            "kamouraska",
            "levis",
            "magog",
            "bromont",
            "acton",
            "farnham",
        ],
        [
            "orford",
            "perce",
            "rimouski",
            "sorel",
            "tadoussac",
            "valdor",
            "windsor",
            "yamaska",
            "roberval",
            "shawinigan",
            "thetford",
            "warwick",
            "rigaud",
            "sutton",
        ],
    ),
    (
        [
            "alouette",
            "bruant",
            "carouge",
            "geai",
            "harfang",
            "jaseur",
            "macreuse",
            "merle",
            "busard",
            "colibri",
            "eider",
            "grive",
        ],
        [
            "oriole",
            "pic",
            "pinson",
            "roitelet",
            "sittelle",
            "tourterelle",
            "vacher",
            "pluvier",
            "quiscale",
            "sarcelle",
            "tohi",
            "vireo",
        ],
    ),
]
UNIT_TEXT = {
    "kg": "kg",
    "lb": "lb",
    "L": "m³",
    "ft3": "ft³",
    "pallet": "pallet positions",
    "parcel": "parcels",
}
CAP_WORD = {
    "weight": "weight capacity",
    "volume": "cubic capacity",
    "pallets": "pallet positions",
    "parcels": "parcel capacity",
}


# --------------------------------------------------------------------------------------------
# Number formatting
# --------------------------------------------------------------------------------------------

SEPS = {"comma": (",", "."), "space": (" ", ","), "period": (".", ",")}


def fmt(value: Fraction | int, sep: str, decimals: int = 0, exact: bool = False) -> str:
    """Format with thousands grouping. ``exact`` prints a terminating decimal in full (trailing
    zeros stripped); otherwise integers print bare and others round half up to ``decimals``."""
    thousands, point = SEPS[sep]
    q = Fraction(value)
    sign = "-" if q < 0 else ""
    q = abs(q)
    frac_text = ""
    if q.denominator == 1:
        whole = q.numerator
    elif exact:
        digits = 0
        while (q * 10**digits).denominator != 1:
            digits += 1
            if digits > 12:
                raise ValueError(f"{value} does not terminate")
        n = int(q * 10**digits)
        whole, rem = divmod(n, 10**digits)
        frac_text = point + f"{rem:0{digits}d}"
    else:
        n = math.floor(q * 10**decimals + Fraction(1, 2))
        whole, rem = divmod(n, 10**decimals)
        frac_text = (point + f"{rem:0{decimals}d}") if decimals else ""
    grouped = f"{whole:,}".replace(",", thousands)
    return sign + grouped + frac_text


def pct(load: Fraction, cap: Fraction, sep: str) -> str:
    return fmt(load / cap * 100, sep, 1) + "%"


# --------------------------------------------------------------------------------------------
# Generator
# --------------------------------------------------------------------------------------------


class CapacityGenerator(Generator):
    spec = FamilySpec(
        code="G02",
        name="capacity",
        version=1,
        domain="transportation",
        title="Trailer, door and route capacity checks",
        skills=("capacity_check", "summation", "unit_conversion"),
        default_count=180,
    )

    # ---------------------------------------------------------------- world

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        name = self.spec.name
        questions, over, band = PLANS[balanced_slot(name, index, len(PLANS), salt="plan")]
        control = balanced_slot(name, index, 10, salt="control") < 3
        none_gold = balanced_slot(name, index, 5, salt="none") == 0
        rank60 = balanced_slot(name, index, 60, salt="rank")
        dimension = rng.choices(["weight", "volume", "pallets", "parcels"], weights=[4, 2, 2, 2])[0]
        labels = {"questions": questions, "over": over, "band": band, "none": none_gold, "rank60": rank60}
        if control:
            for _attempt in range(40):
                world = self._draw(rng, dimension, labels, features=True, want=None)
                if not fired_traps(world, "stress"):
                    return world
            return self._draw(rng, dimension, labels, features=False, want=None)
        # not a control: aim at one applicable trap; retries keep the labels fixed above
        want = rng.choice(APPLICABLE[dimension])
        fallback: dict[str, Any] | None = None
        world: dict[str, Any] = {}
        for _attempt in range(60):
            world = self._draw(rng, dimension, labels, features=True, want=want)
            fired = fired_traps(world, "stress")
            if want in fired:
                return world
            if fired and fallback is None:
                fallback = world
        return fallback or world

    def _draw(
        self, rng: random.Random, dim: str, labels: dict[str, Any], features: bool, want: str | None
    ) -> dict[str, Any]:
        while True:
            world = self._try_draw(rng, dim, labels, features, want)
            if world is not None:
                return world

    def _try_draw(
        self, rng: random.Random, dim: str, labels: dict[str, Any], features: bool, want: str | None
    ) -> dict[str, Any] | None:
        questions = labels["questions"]
        units = DIM_UNITS[dim]
        mixed = features and len(units) > 1 and (want == "unit_mix" or rng.random() < 0.55)
        use_tare = features and dim == "weight" and (want == "tare_rule" or rng.random() < 0.55)
        use_cases = features and dim == "pallets" and (want == "unit_mix" or rng.random() < 0.7)
        late = features and (want == "off_by_one_item" or rng.random() < 0.4)
        exact = want != "unit_mix" and rng.random() < 0.15
        tight = want is not None or rng.random() < 0.5
        delta = DELTA[dim]

        resource = None
        candidates = None
        gold_index: int | None = None
        if "pick" in questions:
            m = rng.randint(3, 5)
            pool = RESOURCES[dim]
            if not mixed:
                home = rng.choice(units)
                pool = [r for r in pool if r[1] == home]
            picked: list[tuple[str, str, int]] = []
            for r in rng.sample(pool, len(pool)):
                base = r[2] * FACTOR[r[1]]
                if all(abs(base - p[2] * FACTOR[p[1]]) > 4 * delta + base / 20 for p in picked):
                    picked.append(r)
                if len(picked) == m:
                    break
            if len(picked) < 3:
                return None
            m = len(picked)
            picked.sort(key=lambda r: r[2] * FACTOR[r[1]])
            caps = [r[2] * FACTOR[r[1]] for r in picked]
            if labels["none"]:
                lo, hi = caps[-1] + delta, caps[-1] * Fraction(110, 100)
                home_unit = picked[-1][1]
                exact = False
            else:
                gold_index = rng.randrange(m)
                cap_g = caps[gold_index]
                home_unit = picked[gold_index][1]
                lo = caps[gold_index - 1] + delta if gold_index else cap_g * Fraction(55, 100)
                hi = cap_g - delta
                if tight:
                    lo = max(lo, hi - cap_g * Fraction(4, 100))
                if exact:
                    lo = hi = cap_g
            candidates = [
                {"id": "", "name": self._unit_name(rng, r[0]), "amount": r[2], "unit": r[1]} for r in picked
            ]
        else:
            rtype, home_unit, amount = rng.choice(RESOURCES[dim])
            resource = {"name": self._unit_name(rng, rtype), "amount": amount, "unit": home_unit}
            cap = amount * FACTOR[home_unit]
            lo, hi, exact = self._interval(labels, cap, delta, exact, tight, rng, amount)
        if lo > hi:
            return None

        if exact:
            mixed = False  # an exact total needs every line in the capacity's unit
        include_tare = rng.random() < 0.5
        n_max = {"weight": 40, "volume": 30, "pallets": 14, "parcels": 25}[dim]
        n = 2 + int((n_max - 1) * rng.random() ** 1.6)
        if dim == "pallets":
            n = max(2, min(n, int(lo * Fraction(2, 3))))
        if dim == "parcels":
            n = max(2, min(n, int(lo / 8)))
        target = lo + (hi - lo) * Fraction(rng.randint(0, 1000), 1000)
        lines = self._lines(rng, dim, n, target, home_unit, mixed, use_tare, use_cases, include_tare, units)
        if lines is None:
            return None
        rest = sum((line_amount(x, dim, include_tare) for x in lines), Fraction(0))
        factor = FACTOR[home_unit]
        k_lo = max(1, math.ceil((lo - rest) / factor))
        k_hi = math.floor((hi - rest) / factor)
        if k_lo > k_hi:
            return None
        k = min(max(round((target - rest) / factor), k_lo), k_hi)
        adjuster = self._adjuster(rng, dim, k, home_unit)
        lines.insert(rng.randrange(len(lines) + 1), adjuster)
        if late and len(lines) >= 3:
            lines[rng.randrange(len(lines))]["late"] = True

        gold_id = "none"
        if candidates is not None:
            self._assign_ids(rng, candidates, gold_index, labels["rank60"])
            if gold_index is not None:
                gold_id = candidates[gold_index]["id"]
            rng.shuffle(candidates)
        sep = "comma"
        if want == "thousands_separator":
            sep = "period"
        elif dim == "weight" and features:
            sep = rng.choices(["comma", "space", "period"], weights=[4, 2, 4])[0]
        elif rng.random() < 0.3:
            sep = "space"
        world = {
            "dimension": dim,
            "carrier": rng.choice(CARRIERS),
            "site": rng.choice(SITES),
            "ref": f"{rng.choice('BLMRSTV')}{rng.randint(10000, 99999)}",
            "include_tare": include_tare,
            "lines": lines,
            "resource": resource,
            "candidates": candidates,
            "questions": list(questions),
            "style": {
                "sep": sep,
                "q": rng.randrange(3),
                "rules": rng.randrange(3),
                "fair": rng.choice(["prose", "json", "table"]),
                "stress": rng.choice(["json", "table", "log", "email"]),
            },
        }
        if not self._labels_hold(world, labels, gold_id) or not self._display_safe(world):
            return None
        return world

    @staticmethod
    def _interval(
        labels: dict[str, Any],
        cap: Fraction,
        delta: Fraction,
        exact: bool,
        tight: bool,
        rng: random.Random,
        amount: int,
    ) -> tuple[Fraction, Fraction, bool]:
        """The exact interval [lo, hi] (base units) the load total must land in for the labels."""
        over, band = labels["over"], labels["band"]
        if band is None:
            if over:
                lo, hi = cap + delta, cap * Fraction(110, 100)
                if tight:
                    hi = max(lo, cap + cap * Fraction(2, 100))
                return lo, hi, False
            if exact:
                return cap, cap, True
            lo, hi = cap * Fraction(60, 100), cap - delta
            if tight:
                lo = hi - cap * Fraction(3, 100)
            return lo, hi, False
        edges = [Fraction(1, 5), *BOUNDS, Fraction(112, 100)]
        b_lo, b_hi = edges[band], edges[band + 1]
        # exact boundary hits: the lower edge of levels 1-3 (not with over true)
        if exact and band >= 1 and not over and (b_lo * amount).denominator == 1:
            return cap * b_lo, cap * b_lo, True
        lo = cap * b_lo + (cap * EPS if band >= 1 else 0)
        hi = cap * b_hi - (cap * EPS if band <= 2 else 0)
        if band == 2:
            hi = min(hi, cap - delta)
        if band == 3:
            lo = max(lo, cap + delta)
        if tight and rng.random() < 0.6:
            # a narrow window against the boundary that decides the level
            width = cap * Fraction(3, 100)
            upper = band == 0 or (band in (1, 2) and rng.random() < 0.5)
            if upper:
                lo = max(lo, hi - width)
            else:
                hi = min(hi, lo + width)
        return lo, hi, False

    @staticmethod
    def _unit_name(rng: random.Random, rtype: str) -> str:
        if "lane" in rtype or "slot" in rtype:
            return f"{rtype} D{rng.randint(1, 48):02d}"
        if "route" in rtype:
            return f"{rtype} R-{rng.randint(100, 989)}"
        if "cage" in rtype:
            return f"{rtype} C{rng.randint(10, 99)}"
        return f"{rtype} {rng.choice('BFKMPRTV')}-{rng.randint(1000, 9899)}"

    def _lines(
        self,
        rng: random.Random,
        dim: str,
        n: int,
        target: Fraction,
        home: str,
        mixed: bool,
        use_tare: bool,
        use_cases: bool,
        include_tare: bool,
        units: tuple[str, ...],
    ) -> list[dict[str, Any]] | None:
        """n - 1 regular lines summing to roughly target minus the adjuster's share."""
        regular = n - 1
        adj_share = target / n * Fraction(rng.randint(6, 14), 10)
        budget = float(target - adj_share)
        if budget <= 0:
            return None
        weights = [rng.uniform(0.4, 1.6) for _ in range(regular)]
        scale = budget / sum(weights)
        goods = GOODS[dim]
        other = [u for u in units if u != home]
        mixed_flags = [mixed and rng.random() < 0.45 for _ in range(regular)]
        if mixed and other and regular and not any(mixed_flags):
            mixed_flags[rng.randrange(regular)] = True
        lines: list[dict[str, Any]] = []
        for i, w in enumerate(weights):
            a = w * scale  # base units
            unit = other[0] if (mixed_flags[i] and other) else home
            label = rng.choice(goods)
            if dim == "weight":
                a_u = a / float(FACTOR[unit])
                kinds = [kd for kd in WEIGHT_KINDS[unit] if kd[2][0] <= a_u] or [WEIGHT_KINDS[unit][1]]
                kind, _plural, (p_lo, p_hi), tare_rng = rng.choice(kinds)
                top = max(1, min(p_hi, int(a_u)))
                per = rng.randint(min(p_lo, top), top)
                tare = rng.randint(*tare_rng) if (use_tare and tare_rng) else 0
                count = max(1, min(999, round(a_u / (per + (tare if include_tare else 0)))))
                lines.append(self._line(label, kind, count, per, unit, tare))
            elif dim == "volume":
                a_u = a / float(FACTOR[unit])
                kinds = [kd for kd in VOLUME_KINDS[unit] if kd[2][0] <= a_u] or [VOLUME_KINDS[unit][2]]
                kind, _plural, (p_lo, p_hi) = rng.choice(kinds)
                top = max(p_lo, min(p_hi, int(a_u)))
                per = rng.randint(p_lo, top)
                if unit == "L":
                    per = max(10, per - per % 10)
                count = max(1, min(999, round(a_u / per)))
                lines.append(self._line(label, kind, count, per, unit, 0))
            elif dim == "pallets":
                p = max(1, round(a))
                if use_cases and rng.random() < 0.6:
                    per = rng.randint(20, min(120, 999 // p))
                    count = rng.randint((p - 1) * per + 1, p * per)
                    lines.append(self._line(label, "case", count, per, "case", 0))
                else:
                    lines.append(self._line(label, "pallet", p, 1, "pallet", 0))
            else:
                if a < 12 or rng.random() < 0.15:
                    lines.append(self._line(label, "loose", max(1, round(a)), 1, "parcel", 0))
                else:
                    kinds = [kd for kd in PARCEL_KINDS if kd[2][0] <= a]
                    kind, _plural, (p_lo, p_hi) = rng.choice(kinds)
                    per = rng.randint(p_lo, max(p_lo, min(p_hi, int(a))))
                    lines.append(self._line(label, kind, max(1, round(a / per)), per, "parcel", 0))
        if dim == "pallets" and use_cases and not any(x["unit"] == "case" for x in lines) and lines:
            # make sure the case conversion shows up at least once
            x = lines[0]
            p = x["count"]
            per = rng.randint(20, min(120, 999 // p))
            lines[0] = self._line(x["label"], "case", rng.randint((p - 1) * per + 1, p * per), per, "case", 0)
        return lines

    @staticmethod
    def _line(label: str, kind: str, count: int, per: int, unit: str, tare: int) -> dict[str, Any]:
        return {
            "label": label,
            "kind": kind,
            "count": count,
            "per": per,
            "unit": unit,
            "tare_per": tare,
            "late": False,
        }

    def _adjuster(self, rng: random.Random, dim: str, k: int, unit: str) -> dict[str, Any]:
        """One line worth exactly k capacity units (no tare, so the rule never moves it)."""
        label = rng.choice(GOODS[dim])
        if dim == "pallets":
            return self._line(label, "pallet", k, 1, "pallet", 0)
        if dim == "parcels":
            divisors = [c for c in range(2, 13) if k % c == 0 and 8 <= k // c <= 90]
            if divisors and k >= 16:
                c = rng.choice(divisors)
                per = k // c
                kind = "cage" if per >= 40 else rng.choice(["bag", "tote"]) if per <= 25 else "bag"
                return self._line(label, kind, c, per, "parcel", 0)
            return self._line(label, "loose", k, 1, "parcel", 0)
        if dim == "weight":
            kinds = [kd for kd in WEIGHT_KINDS[unit] if kd[3] is None]
        else:
            kinds = list(VOLUME_KINDS[unit])
        options = []
        for kind, _plural, (p_lo, p_hi), *_ in kinds:
            for c in range(1, 25):
                if k % c == 0 and p_lo <= k // c <= p_hi:
                    options.append((kind, c, k // c))
        if options:
            kind, c, per = rng.choice(options)
            return self._line(label, kind, c, per, unit, 0)
        kind = "crate" if dim == "volume" else rng.choice(["crate", "bundle"])
        return self._line(label, kind, 1, k, unit, 0)

    def _assign_ids(
        self, rng: random.Random, candidates: list[dict[str, Any]], gold_index: int | None, rank60: int
    ) -> None:
        """Pick neutral ids so the gold (a candidate or `none`) sits at the balanced sorted rank."""
        m = len(candidates)
        k = m + 1
        rank = rank60 * k // 60
        pre_pool, post_pool = rng.choice(ID_POOLS)
        # how many ids sort before "none": its own rank when it is the gold, otherwise any other
        before = rank if gold_index is None else rng.choice([b for b in range(k) if b != rank])
        ids = sorted(rng.sample(pre_pool, before) + rng.sample(post_pool, m - before) + ["none"])
        assert ids.index("none") == before
        slots = [i for i in range(k) if ids[i] != "none"]
        if gold_index is not None:
            candidates[gold_index]["id"] = ids[rank]
            slots.remove(rank)
        rng.shuffle(slots)
        for i, cand in enumerate(candidates):
            if i != gold_index:
                cand["id"] = ids[slots.pop()]

    @staticmethod
    def _labels_hold(world: dict[str, Any], labels: dict[str, Any], gold_id: str) -> bool:
        gold = evaluate(world)
        if labels["over"] is not None and gold["over"] != labels["over"]:
            return False
        if labels["band"] is not None and gold["band"] != labels["band"]:
            return False
        return "pick" not in gold or gold["pick"] == gold_id

    @staticmethod
    def _display_safe(world: dict[str, Any]) -> bool:
        """Rounded fair figures (0.1 kg, 0.01 m³, 0.1 pp) never misstate a comparison."""
        dim = world["dimension"]
        delta = DELTA[dim]
        loads = {total(world, True), total(world, False)}
        caps = (
            [capacity(world["resource"])] if world["resource"] else [capacity(c) for c in world["candidates"]]
        )
        for load in loads:
            for cap in caps:
                if load != cap and abs(load - cap) < delta:
                    return False
                if world["resource"]:
                    u = load / cap
                    if any(u != b and abs(u - b) < EPS for b in BOUNDS):
                        return False
        return True

    # ---------------------------------------------------------------- gold

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        return evaluate(world)

    def explain(self, world: dict[str, Any]) -> str | None:
        dim = world["dimension"]
        load = total(world)
        base = {"weight": "kg", "volume": "L", "pallets": "positions", "parcels": "parcels"}[dim]
        tare = ""
        if any(x["tare_per"] for x in world["lines"]):
            tare = " with tare" if world["include_tare"] else " net of tare"
        parts = [f"Load {fmt(load, 'comma', 1)} {base}{tare} ({len(world['lines'])} lines)"]
        gold = evaluate(world)
        if world["resource"]:
            cap = capacity(world["resource"])
            parts.append(
                f"vs {fmt(cap, 'comma', 1)} {base} on {world['resource']['name']}: {pct(load, cap, 'comma')}"
            )
        for qid, answer in gold.items():
            parts.append(f"{qid}={answer}")
        stress = fired_traps(world, "stress")
        parts.append(f"stress traps: {', '.join(stress)}" if stress else "stress control")
        return "; ".join(parts)

    # ---------------------------------------------------------------- questions

    def _questions(self, world: dict[str, Any]) -> dict[str, Any]:
        dim = world["dimension"]
        word = CAP_WORD[dim]
        style = world["style"]["q"]
        out: dict[str, Any] = {}
        for qid in world["questions"]:
            if qid == "over":
                name = world["resource"]["name"]
                out[qid] = {
                    "type": "noul",
                    "instructions": [
                        f"Does the load exceed the {word} of the {name}?",
                        f"Is the whole load over the {word} limit of the {name}?",
                        f"Would putting the entire load on the {name} go over its {word}?",
                    ][style],
                    "criteria": {
                        "true": f"The load is more than the {word}",
                        "false": f"The load is at or below the {word} (exactly equal is not over)",
                    },
                }
            elif qid == "band":
                name = world["resource"]["name"]
                out[qid] = {
                    "type": "score",
                    "instructions": [
                        f"What share of the {word} of the {name} does the whole load use?",
                        f"How full would the {name} be with the whole load, as a share of its {word}?",
                        f"Which utilisation band does the load reach on the {name} ({word})?",
                    ][style],
                    "criteria": list(BAND_LEVELS),
                }
            else:
                noun = "unit" if dim != "parcels" else "route or cage"
                out[qid] = {
                    "type": "choice",
                    "instructions": [
                        f"Which {noun} is the smallest by {word} that takes the whole load? Choose none if no {noun} can.",
                        f"Pick the {noun} with the lowest {word} that still fits the entire load, or none if none fits.",
                        f"Which listed {noun} should take the load: the smallest {word} that fits it, or none?",
                    ][style],
                    "criteria": {
                        c["id"]: c["name"][0].upper() + c["name"][1:]
                        for c in sorted(world["candidates"], key=lambda c: c["id"])
                    }
                    | {"none": f"No listed {noun} can take the whole load"},
                }
        return out

    def _constraints(self, world: dict[str, Any]) -> list[dict[str, Any]]:
        if "over" in world["questions"] and "band" in world["questions"]:
            return [{"kind": "implies", "a": {"q": "over", "is": True}, "b": {"q": "band", "ge": 3}}]
        return []

    # ---------------------------------------------------------------- rules (both regimes)

    def _rules(self, world: dict[str, Any], sep: str) -> list[str]:
        dim = world["dimension"]
        v = world["style"]["rules"]
        lines = world["lines"]
        rules = [
            [
                "A load exactly equal to the capacity fits; only a load above it is over.",
                "Loading right up to the capacity is allowed: equal counts as fitting, not as over.",
                "Capacity is inclusive: a total equal to the limit is within it.",
            ][v]
        ]
        if world["candidates"]:
            rules.append(
                [
                    "The smallest unit is the one with the lowest capacity once all capacities are in the same unit.",
                    "Compare capacities in one common unit; the smallest unit is the lowest capacity.",
                    "Rank units by capacity converted to a common unit; smallest means lowest.",
                ][v]
            )
        units = {x["unit"] for x in lines} | {c["unit"] for c in world["candidates"] or []}
        if world["resource"]:
            units.add(world["resource"]["unit"])
        if {"kg", "lb"} <= units:
            rules.append(f"1 lb = {fmt(LB, sep, exact=True)} kg.")
        if {"L", "ft3"} <= units:
            rules.append(f"1 ft³ = {fmt(FT3 / 1000, sep, exact=True)} m³.")
        if any(x["tare_per"] for x in lines):
            if world["include_tare"]:
                rules.append(
                    [
                        "The capacity is on gross weight: count the goods plus the tare of every pallet and crate.",
                        "Rated payload includes packaging, so pallet and crate tare counts toward the limit.",
                        "Gross weight applies: add each pallet's and crate's tare to the goods weight.",
                    ][v]
                )
            else:
                rules.append(
                    [
                        "The capacity is on net goods weight: pallet and crate tare is not counted.",
                        "The rating already allows for pallets and crates, so count net goods weight only.",
                        "Net weight applies: leave pallet and crate tare out of the total.",
                    ][v]
                )
        if dim == "pallets":
            rules.append(
                [
                    "Each line is palletised on its own at the cases per pallet listed; a partial pallet still takes a "
                    "full position, and each pallet takes one position (no stacking).",
                    "Pallets are not stacked and lines are never mixed on a pallet; a part pallet of cases uses a "
                    "whole position.",
                    "One pallet per position, no double-stacking; cases build full pallets per line, and any "
                    "remainder needs its own position.",
                ][v]
            )
        if dim == "parcels":
            rules.append(
                [
                    "Capacity counts parcels, not bags: each bag, tote or cage holds the number of parcels listed.",
                    "Count parcels, not containers; each container holds the parcels listed for it.",
                    "The limit is in parcels; containers count by the parcels inside them.",
                ][v]
            )
        if any(x["late"] for x in lines):
            rules.append(
                [
                    "Items added after the manifest was printed travel on the same unit.",
                    "Late additions are part of the load.",
                    "Anything added after printing goes with the rest of the load.",
                ][v]
            )
        return rules

    # ---------------------------------------------------------------- render

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        if regime == "fair":
            state, fmt_ = self._render_fair(world, rng)
        else:
            state, fmt_ = self._render_stress(world, rng)
        traps = [t for t in TRAPS if t in fired_traps(world, regime)]
        control = not traps
        tags: list[str] = []
        if control:
            tags = [f"shape:{t}" for t in shapes(world, regime)]
        load = total(world)
        exact = False
        tight = False
        caps = (
            [capacity(world["resource"])] if world["resource"] else [capacity(c) for c in world["candidates"]]
        )
        for cap in caps:
            exact |= load == cap or (world["resource"] is not None and load / cap in BOUNDS)
            tight |= abs(load - cap) <= cap * Fraction(2, 100)
        if exact:
            tags.append("exact_boundary")
        difficulty = (1 if regime == "fair" else 2) + len(traps) + int(tight or exact)
        if regime == "stress" and len(world["lines"]) >= 15:
            difficulty += 1
        return Rendered(
            request={"state": state, "questions": self._questions(world)},
            format=fmt_,
            difficulty=min(5, difficulty),
            traps=traps,
            control=control,
            tags=tags,
            constraints=self._constraints(world),
        )

    # fair -----------------------------------------------------------------------------------

    def _display_unit(self, world: dict[str, Any]) -> str:
        if world["resource"]:
            return world["resource"]["unit"]
        counts: dict[str, int] = {}
        for c in world["candidates"]:
            counts[c["unit"]] = counts.get(c["unit"], 0) + 1
        return max(sorted(counts), key=lambda u: counts[u])

    def _show(self, base: Fraction, unit: str, sep: str) -> str:
        """A base amount shown in a display unit, rounded for the fair rendering."""
        value = base / FACTOR[unit]
        if unit == "L":
            return f"{fmt(value / 1000, sep, 2)} m³"
        if unit in ("pallet", "parcel"):
            return f"{fmt(value, sep)} {UNIT_TEXT[unit]}"
        return f"{fmt(value, sep, 1)} {UNIT_TEXT[unit]}"

    def _cap_text(self, res: dict[str, Any], sep: str) -> str:
        unit = res["unit"]
        if unit == "L":
            return f"{fmt(Fraction(res['amount'], 1000), sep, exact=True)} m³"
        return f"{fmt(res['amount'], sep)} {UNIT_TEXT[unit]}"

    def _margin_text(self, load: Fraction, cap: Fraction, unit: str, sep: str) -> str:
        if load == cap:
            return "exactly at capacity"
        word = "over" if load > cap else "under"
        return f"{self._show(abs(load - cap), unit, sep)} {word} capacity"

    def _fair_line(self, line: dict[str, Any], world: dict[str, Any], unit: str, sep: str) -> str:
        dim = world["dimension"]
        noun = self._line_noun(line)
        late = " (added after the manifest was printed)" if line["late"] else ""
        if dim == "weight":
            net = line_amount(line, dim, False)
            text = f"{noun}: {self._show(net, unit, sep)} goods"
            if line["tare_per"]:
                tare = line_amount(line, dim, True) - net
                text += f" + {self._show(tare, unit, sep)} tare"
            return text + late
        if dim == "volume":
            return f"{noun}: {self._show(line_amount(line, dim, False), unit, sep)}{late}"
        if dim == "pallets":
            n = line_amount(line, dim, False)
            return f"{noun}: {fmt(n, sep)} position{'s' if n != 1 else ''}{late}"
        return f"{noun}: {fmt(line_amount(line, dim, False), sep)} parcels{late}"

    @staticmethod
    def _line_noun(line: dict[str, Any]) -> str:
        kind, label = line["kind"], line["label"]
        if kind == "loose":
            return f"loose parcels ({label})"
        if line["unit"] == "parcel":
            return f"{kind}s for {label}"
        if kind == "case" and line["unit"] == "case":
            return f"cases of {label}"
        return f"{kind}s of {label}"

    def _fair_facts(self, world: dict[str, Any], sep: str) -> list[str]:
        """Precomputed totals, margins and utilisation (or per-unit room), not the decision."""
        dim = world["dimension"]
        unit = self._display_unit(world)
        net, gross = total(world, False), total(world, True)
        has_tare = net != gross
        loads = [("net goods", net), ("gross with tare", gross)] if has_tare else [("load", net)]
        facts: list[str] = []
        if has_tare:
            facts.append(
                f"Load total: {self._show(net, unit, sep)} net goods; tare {self._show(gross - net, unit, sep)}; "
                f"{self._show(gross, unit, sep)} gross with tare."
            )
        else:
            noun = {
                "weight": "Load total",
                "volume": "Load volume",
                "pallets": "Positions needed",
                "parcels": "Parcels in the load",
            }[dim]
            facts.append(f"{noun}: {self._show(net, unit, sep)} ({len(world['lines'])} lines).")
        if world["resource"]:
            res = world["resource"]
            cap = capacity(res)
            shown = self._cap_text(res, sep)
            for label, load in loads:
                facts.append(
                    f"Against the {shown} capacity of the {res['name']}, the {label} total is "
                    f"{self._margin_text(load, cap, unit, sep)} and uses {pct(load, cap, sep)} of it."
                )
        else:
            for c in sorted(world["candidates"], key=lambda c: c["id"]):
                cap = capacity(c)
                conv = "" if c["unit"] == unit else f" = {self._show(cap, unit, sep)}"
                rooms = "; ".join(
                    f"the {label} total is {self._margin_text(load, cap, unit, sep)}" for label, load in loads
                )
                facts.append(f"{c['id']} ({c['name']}), capacity {self._cap_text(c, sep)}{conv}: {rooms}.")
        return facts

    def _render_fair(self, world: dict[str, Any], rng: random.Random) -> tuple[Any, Format]:
        sep = "space" if world["style"]["sep"] == "space" else "comma"
        unit = self._display_unit(world)
        rules = self._rules(world, sep)
        facts = self._fair_facts(world, sep)
        lines = [self._fair_line(x, world, unit, sep) for x in world["lines"]]
        head = f"{world['carrier']}, {world['site']}, load {world['ref']}"
        if sep == "space":
            rules.append("Numbers use a space between thousands and a comma for decimals.")
        fmt_: Format = world["style"]["fair"]
        if fmt_ == "json":
            state: dict[str, Any] = {
                "load_ref": world["ref"],
                "carrier": world["carrier"],
                "site": world["site"],
                "rules": rules,
                "manifest": lines,
                "precomputed": facts,
            }
            if world["resource"]:
                state["unit"] = {
                    "name": world["resource"]["name"],
                    "capacity": self._cap_text(world["resource"], sep),
                }
            return state, "json"
        if fmt_ == "table":
            rows = ["| line | amount |", "|---|---|"]
            for text in lines:
                noun, _, amount = text.partition(": ")
                rows.append(f"| {noun} | {amount} |")
            out = [head, "", "Rules: " + " ".join(rules), "", *rows, "", *facts]
            return "\n".join(out), "table"
        opener = rng.choice(
            [
                f"Load check for {head}.",
                f"{world['site']}: {world['carrier']} load {world['ref']}.",
                f"Dispatch note, load {world['ref']} ({world['carrier']}, {world['site']}).",
            ]
        )
        parts = [opener, " ".join(rules), "Manifest: " + "; ".join(lines) + ".", " ".join(facts)]
        return "\n\n".join(parts), "prose"

    # stress ---------------------------------------------------------------------------------

    def _raw_amount(self, value: int, unit: str, sep: str) -> str:
        if unit == "L":
            return f"{fmt(Fraction(value, 1000), sep, exact=True)} m³"
        return f"{fmt(value, sep)} {UNIT_TEXT[unit]}"

    def _stress_line(self, line: dict[str, Any], dim: str, sep: str, v: int) -> str:
        count, per, unit, kind = line["count"], line["per"], line["unit"], line["kind"]
        c = fmt(count, sep)
        label = line["label"]

        def many(noun: str) -> str:
            return noun if count == 1 else noun + "s"

        if dim == "weight":
            each = self._raw_amount(per, unit, sep)
            text = [
                f"{c} {many(kind)} of {label}, {each} each",
                f"{label}: {c} {many(kind)} × {each}",
                f"{c} × {kind} {label} @ {each}",
            ][v]
            if line["tare_per"]:
                text += f" (tare {self._raw_amount(line['tare_per'], unit, sep)} per {kind})"
            return text
        if dim == "volume":
            each = self._raw_amount(per, unit, sep)
            return [
                f"{c} {many(kind)} of {label}, {each} each",
                f"{label}: {c} {many(kind)} × {each}",
                f"{c} × {kind} {label} @ {each}",
            ][v]
        if dim == "pallets":
            if unit == "pallet":
                return [
                    f"{c} {many('pallet')} of {label}",
                    f"{label}: {c} {many('pallet')}",
                    f"{c} × pallet {label}",
                ][v]
            return [
                f"{c} {many('case')} of {label} ({fmt(per, sep)} cases per pallet)",
                f"{label}: {c} {many('case')}, palletised {fmt(per, sep)} to a pallet",
                f"{c} × case {label} @ {fmt(per, sep)}/pallet",
            ][v]
        if kind == "loose":
            return [
                f"{c} loose {many('parcel')} for {label}",
                f"{label}: {c} loose {many('parcel')}",
                f"{c} × loose parcel {label}",
            ][v]
        return [
            f"{c} {many(kind)} for {label}, {fmt(per, sep)} parcels each",
            f"{label}: {c} {many(kind)} × {fmt(per, sep)} parcels",
            f"{c} × {kind} {label} @ {fmt(per, sep)} parcels",
        ][v]

    def _render_stress(self, world: dict[str, Any], rng: random.Random) -> tuple[Any, Format]:
        sep = world["style"]["sep"]
        dim = world["dimension"]
        rules = self._rules(world, sep)
        if sep == "period":
            rules.append(
                "Numbers use a period between thousands and a comma for decimals (1.250 means one thousand two hundred fifty)."
            )
        elif sep == "space":
            rules.append("Numbers use a space between thousands and a comma for decimals.")
        v = rng.randrange(3)
        main = [x for x in world["lines"] if not x["late"]]
        late = [x for x in world["lines"] if x["late"]]
        main_text = [self._stress_line(x, dim, sep, v) for x in main]
        late_text = [self._stress_line(x, dim, sep, v) for x in late]
        units_text: list[str] = []
        if world["resource"]:
            res = world["resource"]
            units_text.append(f"{res['name']}: capacity {self._raw_amount(res['amount'], res['unit'], sep)}")
        else:
            for c in world["candidates"]:
                units_text.append(
                    f"{c['id']}: {c['name']}, capacity {self._raw_amount(c['amount'], c['unit'], sep)}"
                )
        fmt_: Format = world["style"]["stress"]
        if fmt_ == "json":
            state: dict[str, Any] = {
                "load_ref": world["ref"],
                "carrier": world["carrier"],
                "site": world["site"],
                "rules": rules,
                "manifest": main_text,
            }
            if late_text:
                state["added_after_print"] = late_text
            if world["resource"]:
                state["assigned_unit"] = units_text[0]
            else:
                state["available_units"] = units_text
            return state, "json"
        if fmt_ == "table":
            rows = ["| # | manifest line |", "|---|---|"]
            rows += [f"| {i + 1} | {t} |" for i, t in enumerate(main_text)]
            out = [f"{world['carrier']} / {world['site']} / load {world['ref']}", "", *rules, "", *rows]
            if late_text:
                out += ["", "Added after the manifest was printed:", *[f"- {t}" for t in late_text]]
            out += ["", "Units:", *[f"- {t}" for t in units_text]]
            return "\n".join(out), "table"
        if fmt_ == "log":
            hour, minute = rng.randint(5, 20), rng.randint(0, 59)
            out = [f"# load {world['ref']} {world['carrier']} @ {world['site']}"]
            out += [f"# rule: {r}" for r in rules]
            out += [f"[unit] {t}" for t in units_text]
            for t in main_text:
                minute += rng.randint(1, 4)
                out.append(f"[{hour + minute // 60:02d}:{minute % 60:02d}] staged {t}")
            for t in late_text:
                minute += rng.randint(5, 20)
                out.append(f"[{hour + minute // 60:02d}:{minute % 60:02d}] ADDED after manifest print: {t}")
            return "\n".join(out), "log"
        greeting = rng.choice(["Hi team,", "Bonjour l'équipe,", "Morning all,", "Heads-up,"])
        body = [
            f"Subject: load {world['ref']} at {world['site']}",
            "",
            greeting,
            f"Here is the manifest for {world['carrier']} load {world['ref']}:",
            *[f"  - {t}" for t in main_text],
        ]
        if late_text:
            body += ["", "One more came in after I printed the manifest:", *[f"  - {t}" for t in late_text]]
        body += ["", "Units:" if len(units_text) > 1 else "Assigned unit:", *[f"  - {t}" for t in units_text]]
        body += ["", "House rules: " + " ".join(rules), "", f"- {world['site']} dock office"]
        return "\n".join(body), "email"


GENERATOR = CapacityGenerator()
