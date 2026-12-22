"""G18 catalog: one lookup over a large catalog of near-duplicate options.

A world is a catalog of entries (depot service areas, fastener SKUs or tariff lines). Every entry
has a few categorical attributes and, for two of the three kinds, a numeric band (a range of
postal-prefix letters or of weights). A query gives one value per attribute and one number; the
gold is the id of the only entry whose attributes all equal the query's and whose band contains the
number under the stated boundary convention. The full specification is
``specs/families/catalog.md``.

The stress rendering shows the whole catalog (60-255 options) and raw query values (a full postal
code, a pickup time, piece weights in mixed units, a free-text item request); the fair rendering
shows a shortlist of 20-50 entries of the same catalog (always holding the gold and every lure)
and the query already normalised into catalog terms, with the summed weight.

Labels are fixed first: the gold's rank in Clef's sorted option order (fair shortlist and full
catalog), the trap pattern and the kind each come from :func:`balanced_slot`. The catalog is a
subset of the attribute x band grid; every grid cell that would be a lure (same attributes in the
adjacent band at a shared endpoint, or one attribute different inside the gold's band) is either a
chosen lure for the pattern or left out, so the traps that fire are exactly the planned ones.
"""

from __future__ import annotations

import itertools
import random
from typing import Any

from s1bench.gens.base import FamilySpec, Generator, Rendered, balanced_slot
from s1bench.schema import Answer, Format, Regime

FSA_LETTERS = "ABCEGHJKLMNPRSTVWXYZ"  # letters Canada Post uses in the third FSA position
TRAPS = ("one_character_difference", "range_boundary", "similar_description")
PATTERNS = (
    "control",
    "similar",
    "control",
    "onechar",
    "boundary",
    "control",
    "similar_onechar",
    "boundary_similar",
)
NEEDS: dict[str, tuple[str, ...]] = {
    "control": (),
    "similar": ("similar",),
    "onechar": ("onechar",),
    "boundary": ("boundary",),
    "similar_onechar": ("similar", "onechar"),
    "boundary_similar": ("boundary", "similar"),
}
UNBANDED_PATTERN = {"boundary": "onechar", "boundary_similar": "similar_onechar"}
KINDS = ("station", "sku", "tariff")
ATTRS: dict[str, tuple[str, ...]] = {
    "station": ("area", "service", "window"),
    "sku": ("type", "thread", "length", "material", "pack"),
    "tariff": ("zone", "service", "commodity"),
}
UNITS = {"station": "fsa_letter_index", "tariff": "g"}

# --------------------------------------------------------------------------------------------
# Vocabulary
# --------------------------------------------------------------------------------------------

AREAS = ("G1", "G2", "G3", "G6", "G7", "G8", "H1", "H2", "H3", "H4", "H7", "H8", "H9", "J2", "J3", "J4", "J7")
STATION_SERVICES = ("parcel", "freight", "returns", "cold-chain")
WINDOWS = ("AM", "PM", "SAT")
SKU_TYPES = ("hex bolt", "carriage bolt", "socket cap screw", "flange bolt")
THREADS = ("M5", "M6", "M8", "M10", "M12")
LENGTHS = ("16 mm", "20 mm", "25 mm", "30 mm", "35 mm", "40 mm", "45 mm", "50 mm", "60 mm")
MATERIALS = ("A2 stainless", "A4 stainless", "zinc-plated steel", "hot-dip galvanized")
PACKS = ("25", "50", "100", "200")
ZONES = tuple(f"Z{n}" for n in range(1, 10))
TARIFF_SERVICES = ("Priority", "Express", "Ground", "Economy")
COMMODITIES = ("general", "fragile", "perishable", "dg-limited")
WEIGHT_POINTS = (0, 500, 1000, 1500, 2000, 3000, 5000, 7500, 10000, 15000, 20000, 25000, 30000, 40000)

DEPOTS = (
    "Saint-Léonard",
    "Anjou",
    "Lachine",
    "Pointe-aux-Trembles",
    "Laval-Ouest",
    "Boisbriand",
    "Terrebonne",
    "Longueuil-Est",
    "Brossard",
    "Lévis",
    "Charlesbourg",
    "Beauport",
    "Sainte-Foy",
    "Gatineau-Nord",
    "Saint-Jérôme",
    "Repentigny",
    "Mirabel",
    "Chambly",
    "Granby",
    "Sherbrooke-Sud",
    "Drummondville",
    "Victoriaville",
    "Saint-Hyacinthe",
    "Vaudreuil",
)
ORGS = {
    "station": ("Colis Rive-Nord", "Messageries Boréales", "Livraisons Haut-Fleuve", "Courrier Laurentide"),
    "sku": ("Quincaillerie Mauricie", "Fixations Chaudière", "Boulonnerie Saguenay", "Ancrages Côte-Sud"),
    "tariff": ("Transports Kamouraska", "Fret Matawin", "Expédition Bas-Fleuve", "Cargo Val-des-Cèdres"),
}
AGENTS = ("M. Tremblay", "L. Gagnon", "S. Roy", "É. Côté", "J. Bouchard", "A. Pelletier", "N. Lavoie")
STREETS = (
    "rue Fabre",
    "boulevard Pie-IX",
    "avenue du Mont-Royal Est",
    "rue de la Montagne",
    "chemin Sainte-Foy",
    "rue King Ouest",
    "boulevard des Laurentides",
    "rue Notre-Dame",
    "avenue Cartier",
    "rue Wellington Sud",
)
CITIES = {"G": "Québec", "H": "Montréal", "J": "Longueuil"}

SERVICE_RAW = {
    "parcel": ("a small-parcel pickup", "a few cartons, all small parcels"),
    "freight": ("a pallet pickup", "two skids of freight"),
    "returns": ("a customer return pickup", "a return-to-sender pickup"),
    "cold-chain": ("a refrigerated pickup", "temperature-controlled goods"),
}
SERVICE_RULE = {
    "parcel": "small parcels and cartons are parcel",
    "freight": "pallets and skids are freight",
    "returns": "customer returns and return-to-sender pickups are returns",
    "cold-chain": "refrigerated or temperature-controlled goods are cold-chain",
}
TRANSIT = {"Priority": "same day", "Express": "next business day", "Ground": "2 to 4", "Economy": "5 to 8"}
TRANSIT_RAW = {
    "Priority": ("delivery promised the same day",),
    "Express": ("delivery promised the next business day",),
    "Ground": ("delivery promised in 3 business days", "delivery promised in 2 business days"),
    "Economy": ("delivery promised in 6 business days", "delivery promised in 7 business days"),
}
COMMODITY_RULE = {
    "general": "general merchandise is general",
    "fragile": "anything marked FRAGILE is fragile",
    "perishable": "chilled or frozen food is perishable",
    "dg-limited": "lithium batteries shipped in limited quantity are dg-limited",
}
COMMODITY_RAW = {
    "general": ("books and housewares (general merchandise)", "office supplies, general merchandise"),
    "fragile": ("glassware, boxes marked FRAGILE", "ceramic lamps, cartons marked FRAGILE"),
    "perishable": ("chilled cheese", "frozen pastries"),
    "dg-limited": (
        "power tools with lithium batteries, limited quantity",
        "lithium battery packs, limited quantity",
    ),
}
MATERIAL_RAW = {
    "A2 stainless": "type 304 stainless",
    "A4 stainless": "type 316 stainless",
    "zinc-plated steel": "zinc-plated steel",
    "hot-dip galvanized": "hot-dip galvanized steel",
}

# --------------------------------------------------------------------------------------------
# Semantics (shared by solve, the trap readers and the tests)
# --------------------------------------------------------------------------------------------


def _in_band(band: list[int] | None, value: int | None, rule: str | None) -> bool:
    if band is None:
        return True
    assert value is not None
    lo, hi = band
    if rule == "upper_exclusive":
        return lo <= value < hi
    if rule == "lower_exclusive":
        return lo < value <= hi
    raise ValueError(rule)


def _opposite(rule: str | None) -> str | None:
    if rule is None:
        return None
    return "lower_exclusive" if rule == "upper_exclusive" else "upper_exclusive"


def _rule(world: dict[str, Any]) -> str | None:
    return world["band"]["rule"] if world["band"] else None


def _matches(world: dict[str, Any], entry: dict[str, Any], rule: str | None = None) -> bool:
    query = world["query"]
    if any(entry["attrs"][a] != query["attrs"][a] for a in world["attrs"]):
        return False
    return _in_band(entry["band"], query["value"], rule or _rule(world))


def _gold_id(world: dict[str, Any]) -> str:
    hits = [e["id"] for e in world["catalog"] if _matches(world, e)]
    if len(hits) != 1:
        raise ValueError(f"catalog: {len(hits)} entries match the query; expected exactly one")
    return hits[0]


def _one_char(a: str, b: str) -> bool:
    return len(a) == len(b) and sum(x != y for x, y in zip(a, b, strict=True)) == 1


def _lure_class(world: dict[str, Any], entry: dict[str, Any]) -> str | None:
    """``boundary``, ``onechar`` or ``similar`` when a naive reader would accept ``entry``."""
    query = world["query"]
    diff = [a for a in world["attrs"] if entry["attrs"][a] != query["attrs"][a]]
    rule = _rule(world)
    if not diff:
        if _in_band(entry["band"], query["value"], rule):
            return None  # the gold itself
        return "boundary" if _in_band(entry["band"], query["value"], _opposite(rule)) else None
    if len(diff) == 1 and _in_band(entry["band"], query["value"], rule):
        a = diff[0]
        return "onechar" if _one_char(entry["attrs"][a], query["attrs"][a]) else "similar"
    return None


TRAP_OF = {
    "onechar": "one_character_difference",
    "boundary": "range_boundary",
    "similar": "similar_description",
}


def _fired(world: dict[str, Any], ids: list[str] | None = None) -> list[str]:
    """Traps that fire over the options shown (all of the catalog when ``ids`` is None)."""
    shown = set(ids) if ids is not None else None
    found: set[str] = set()
    for entry in world["catalog"]:
        if shown is not None and entry["id"] not in shown:
            continue
        kind = _lure_class(world, entry)
        if kind:
            found.add(TRAP_OF[kind])
    return [t for t in TRAPS if t in found]


def _lures(world: dict[str, Any]) -> list[dict[str, Any]]:
    return [e for e in world["catalog"] if _lure_class(world, e)]


# --------------------------------------------------------------------------------------------
# Construction
# --------------------------------------------------------------------------------------------


class _Retry(Exception):
    """The random draw cannot satisfy the requested shape; the caller starts the world again."""


def _vocab(kind: str, rng: random.Random) -> dict[str, list[str]]:
    if kind == "station":
        return {
            "area": rng.sample(AREAS, rng.randint(5, 8)),
            "service": rng.sample(STATION_SERVICES, rng.randint(3, 4)),
            "window": rng.sample(WINDOWS, rng.randint(2, 3)),
        }
    if kind == "sku":
        return {
            "type": rng.sample(SKU_TYPES, rng.randint(3, 4)),
            "thread": rng.sample(THREADS, rng.randint(3, 5)),
            "length": rng.sample(LENGTHS, rng.randint(4, 6)),
            "material": rng.sample(MATERIALS, rng.randint(3, 4)),
            "pack": rng.sample(PACKS, rng.randint(2, 3)),
        }
    return {
        "zone": rng.sample(ZONES, rng.randint(4, 8)),
        "service": rng.sample(TARIFF_SERVICES, rng.randint(3, 4)),
        "commodity": rng.sample(COMMODITIES, rng.randint(3, 4)),
    }


def _bands(kind: str, rng: random.Random) -> list[list[int]] | None:
    if kind == "sku":
        return None
    if kind == "station":
        n = rng.randint(3, 6)
        points = [rng.randint(0, 2)]
        for _ in range(n):
            points.append(points[-1] + rng.randint(2, 5))
        while points[-1] > len(FSA_LETTERS) - 1:
            points.pop()
        if len(points) < 4:
            raise _Retry
    else:
        n = rng.randint(4, 7)
        start = rng.randint(0, len(WEIGHT_POINTS) - n - 1)
        pool = list(WEIGHT_POINTS[start:])
        points = sorted([pool[0], *rng.sample(pool[1:], n)])
    return [[a, b] for a, b in itertools.pairwise(points)]


def _station_id(rng: random.Random) -> str:
    letters = "ABCDEFGHJKLMNPQRSTUVWXYZ"
    return "".join(rng.choice(letters) for _ in range(3)) + str(rng.randint(1, 9))


def _ids(kind: str, n: int, rng: random.Random) -> list[str]:
    out: set[str] = set()
    if kind == "station":
        while len(out) < n:
            out.add(_station_id(rng))
    elif kind == "sku":
        prefix = rng.choice(["QF", "BX", "KT", "MR", "FX"])
        while len(out) < n:
            out.add(f"{prefix}-{rng.randint(10000, 99999)}")
    else:
        style = rng.randrange(2)
        while len(out) < n:
            if style == 0:
                out.add(f"TL-{rng.randint(1000, 9999)}")
            else:
                out.add(f"R{rng.randint(100, 999)}{rng.choice('ABCDEFGH')}")
    return sorted(out)


def _pieces(total: int, rng: random.Random) -> list[int]:
    """``total`` grams as 2-5 positive pieces, each a multiple of 10 g."""
    units = total // 10
    k = min(rng.randint(2, 5), units)
    if k < 2:
        return [total]
    cuts = sorted(rng.sample(range(1, units), k - 1))
    return [(b - a) * 10 for a, b in itertools.pairwise([0, *cuts, units])]


class CatalogGenerator(Generator):
    spec = FamilySpec(
        code="G18",
        name="catalog",
        version=1,
        domain="core_skills",
        title="One lookup over a large catalog of near-duplicate options",
        skills=("catalog_lookup", "attribute_matching"),
        default_count=150,
    )

    # ---- sampling -----------------------------------------------------------------------

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        name = self.spec.name
        kind = KINDS[balanced_slot(name, index, len(KINDS), salt="kind")]
        pattern = PATTERNS[balanced_slot(name, index, len(PATTERNS), salt="pattern")]
        if kind == "sku":
            pattern = UNBANDED_PATTERN.get(pattern, pattern)
        fair_decile = balanced_slot(name, index, 10, salt="fair_rank")
        stress_decile = balanced_slot(name, index, 10, salt="stress_rank")
        fair_size = rng.randint(20, 50)
        fair_rank = min(fair_size - 1, int((fair_decile + rng.random()) * fair_size / 10))
        stress_frac = (stress_decile + rng.random()) / 10
        for _ in range(200):
            try:
                return self._build(rng, kind, pattern, fair_size, fair_rank, stress_frac)
            except _Retry:
                continue
        raise RuntimeError(f"catalog: could not build world {index} ({kind}, {pattern})")

    def _build(
        self,
        rng: random.Random,
        kind: str,
        pattern: str,
        fair_size: int,
        fair_rank: int,
        stress_frac: float,
    ) -> dict[str, Any]:
        attrs = ATTRS[kind]
        vocab = _vocab(kind, rng)
        bands = _bands(kind, rng)
        needs = NEEDS[pattern]
        rule: str | None = rng.choice(["upper_exclusive", "lower_exclusive"]) if bands else None
        gold_attrs = {a: rng.choice(vocab[a]) for a in attrs}

        value: int | None = None
        gold_band: int | None = None
        if bands is not None:
            if "boundary" in needs:
                # the gold owns a shared endpoint; the neighbour band owns it under the other rule
                choices = range(1, len(bands)) if rule == "upper_exclusive" else range(len(bands) - 1)
                gold_band = rng.choice(list(choices))
                lo, hi = bands[gold_band]
                value = lo if rule == "upper_exclusive" else hi
            else:
                gold_band = rng.randrange(len(bands))
                lo, hi = bands[gold_band]
                step = 1 if kind == "station" else 10
                if hi - lo < 2 * step:
                    raise _Retry
                value = rng.randrange(lo + step, hi, step)

        world_stub: dict[str, Any] = {
            "attrs": list(attrs),
            "band": {"unit": UNITS[kind], "rule": rule} if bands else None,
            "query": {"attrs": gold_attrs, "value": value},
        }
        band_choices: list[int | None] = list(range(len(bands))) if bands else [None]
        cells: list[dict[str, Any]] = []
        gold_cell: dict[str, Any] | None = None
        for combo in itertools.product(*(vocab[a] for a in attrs)):
            for b in band_choices:
                cell = {
                    "attrs": dict(zip(attrs, combo, strict=True)),
                    "band": None if b is None or bands is None else list(bands[b]),
                    "band_index": b,
                }
                if cell["attrs"] == gold_attrs and b == gold_band:
                    gold_cell = cell
                else:
                    cells.append(cell)
        assert gold_cell is not None
        pools: dict[str, list[dict[str, Any]]] = {"boundary": [], "onechar": [], "similar": []}
        fillers: list[dict[str, Any]] = []
        for cell in cells:
            kind_of = _lure_class(world_stub, cell)
            if kind_of is None:
                fillers.append(cell)
            else:
                pools[kind_of].append(cell)
        lures: list[dict[str, Any]] = []
        for need in needs:
            pool = pools[need]
            if not pool:
                raise _Retry
            if need == "similar":
                # prefer a detail other than the area code (a two-character area swap is not subtle)
                pool = [c for c in pool if c["attrs"].get("area") == gold_attrs.get("area")] or pool
                lures += rng.sample(pool, min(len(pool), rng.choice([1, 1, 2, 3])))
            elif need == "onechar":
                lures += rng.sample(pool, min(len(pool), rng.choice([1, 1, 2])))
            else:
                lures += pool

        def distance(cell: dict[str, Any]) -> int:
            d = sum(cell["attrs"][a] != gold_attrs[a] for a in attrs)
            return d + (cell["band_index"] != gold_band)

        near = sorted(fillers, key=lambda c: distance(c) + 2.5 * rng.random())
        n_short = fair_size - 1 - len(lures)
        if n_short < 2:
            raise _Retry
        short_fill = near[:n_short]
        if pattern == "control" and sum(distance(c) == 2 for c in short_fill) < 2:
            raise _Retry
        rest = near[n_short:]
        lo_n = max(60, fair_size + 10)
        total = min(rng.randint(lo_n, 255), 1 + len(lures) + len(short_fill) + len(rest))
        if total < lo_n:
            raise _Retry
        rng.shuffle(rest)
        extra = rest[: total - fair_size]

        ids = _ids(kind, total, rng)
        stress_rank = fair_rank + int(stress_frac * (total - fair_size + 1))
        stress_rank = min(stress_rank, total - fair_size + fair_rank)
        gold_id = ids[stress_rank]
        below = rng.sample(ids[:stress_rank], fair_rank)
        above = rng.sample(ids[stress_rank + 1 :], fair_size - 1 - fair_rank)
        short_ids = below + above
        rng.shuffle(short_ids)
        chosen = set(short_ids) | {gold_id}
        other_ids = [i for i in ids if i not in chosen]
        rng.shuffle(other_ids)

        contents = lures + short_fill
        rng.shuffle(contents)
        catalog: list[dict[str, Any]] = []
        for entry_id, cell in [(gold_id, gold_cell), *zip(short_ids, contents, strict=True)]:
            catalog.append(self._entry(kind, entry_id, cell, rng))
        for entry_id, cell in zip(other_ids, extra, strict=True):
            catalog.append(self._entry(kind, entry_id, cell, rng))
        rng.shuffle(catalog)
        fair_ids = [e["id"] for e in catalog if e["id"] in chosen]

        query: dict[str, Any] = {
            "attrs": gold_attrs,
            "value": value,
            "raw": self._raw(kind, gold_attrs, value, rng),
        }
        world: dict[str, Any] = {
            "kind": kind,
            "attrs": list(attrs),
            "band": world_stub["band"],
            "query": query,
            "catalog": catalog,
            "fair_ids": fair_ids,
            "pattern": pattern,
            "surface": {"seed": rng.randrange(10**9)},
        }
        if _gold_id(world) != gold_id:
            raise RuntimeError("catalog: construction broke the unique match")
        return world

    @staticmethod
    def _entry(kind: str, entry_id: str, cell: dict[str, Any], rng: random.Random) -> dict[str, Any]:
        entry: dict[str, Any] = {"id": entry_id, "attrs": dict(cell["attrs"]), "band": cell["band"]}
        if kind == "station":
            entry["label"] = rng.choice(DEPOTS)
        elif kind == "tariff":
            entry["label"] = f"${rng.randint(600, 9900) / 100:.2f}"
        else:
            entry["label"] = f"${rng.randint(4, 260) / 100:.2f}/pc"
        return entry

    @staticmethod
    def _raw(kind: str, attrs: dict[str, str], value: int | None, rng: random.Random) -> dict[str, Any]:
        """Render-only raw forms of the query, consistent with ``attrs`` and ``value``."""
        if kind == "station":
            assert value is not None
            ldu = f"{rng.randint(0, 9)}{rng.choice(FSA_LETTERS)}{rng.randint(0, 9)}"
            if attrs["window"] == "SAT":
                day, minute = "Saturday", rng.randint(8 * 60, 16 * 60)
            else:
                day = rng.choice(["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"])
                lo, hi = (
                    (7 * 60 + 30, 11 * 60 + 50) if attrs["window"] == "AM" else (12 * 60 + 10, 17 * 60 + 30)
                )
                minute = rng.randint(lo, hi)
            return {
                "postal": f"{attrs['area']}{FSA_LETTERS[value]} {ldu}",
                "street": f"{rng.randint(100, 9899)} {rng.choice(STREETS)}",
                "day": day,
                "time": f"{minute // 60:02d}:{minute % 60:02d}",
                "service": rng.choice(SERVICE_RAW[attrs["service"]]),
            }
        if kind == "tariff":
            assert value is not None
            return {
                "pieces": _pieces(value, rng),
                "transit": rng.choice(TRANSIT_RAW[attrs["service"]]),
                "contents": rng.choice(COMMODITY_RAW[attrs["commodity"]]),
            }
        mm = int(attrs["length"].split()[0])
        return {
            "length": rng.choice([f"{mm} mm", f"{mm} mm", f"{mm / 10:g} cm"]),
            "thread": f"{attrs['thread'][1:]} mm diameter thread",
            "material": MATERIAL_RAW[attrs["material"]],
        }

    # ---- gold ---------------------------------------------------------------------------

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        return {_qid(world): _gold_id(world)}

    def explain(self, world: dict[str, Any]) -> str | None:
        gold = _gold_id(world)
        q = world["query"]
        parts = [f"{a} {q['attrs'][a]}" for a in world["attrs"]]
        entry = next(e for e in world["catalog"] if e["id"] == gold)
        band = ""
        if world["band"]:
            area = q["attrs"].get("area", "")
            value = _value_text(world, q["value"])
            span = _band_text(world, entry["band"], area)
            band = f", value {area}{value} in {span} ({world['band']['rule'].replace('_', ' ')})"
        fired = _fired(world, world["fair_ids"])
        lures = [e["id"] for e in _lures(world)]
        tail = (
            f"; traps: {', '.join(fired)} (lures {', '.join(lures)})"
            if fired
            else "; no lure in the catalog (control)"
        )
        return f"{gold} is the only entry with {', '.join(parts)}{band}{tail}."

    # ---- rendering ----------------------------------------------------------------------

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        kind = world["kind"]
        fair = regime == "fair"
        shared = random.Random(world["surface"]["seed"])  # identical across regimes
        org = shared.choice(ORGS[kind])
        desc_style = shared.randrange(3)
        q_style = shared.randrange(3)
        qid = _qid(world)
        shown = world["fair_ids"] if fair else [e["id"] for e in world["catalog"]]
        shown_set = set(shown)
        criteria = {
            e["id"]: _describe(world, e, desc_style) for e in world["catalog"] if e["id"] in shown_set
        }

        rules = _rules(world, regime, rng)
        facts = _facts(world, regime, rng)
        ticket = f"{['PU', 'REQ', 'SHP'][KINDS.index(kind)]}-{shared.randint(10000, 99999)}"
        agent = shared.choice(AGENTS)
        fmt: Format = rng.choice(
            ["prose", "json", "table", "log"] if fair else ["json", "log", "email", "table"]
        )
        state = _assemble(world, fmt, org, ticket, agent, rules, facts, fair, rng)

        instructions = {
            "station": [
                "Which depot entry serves this pickup?",
                "Under the routing guide, which depot entry should take this pickup?",
                "Which entry in the depot routing guide covers this pickup?",
            ],
            "sku": [
                "Which catalog SKU matches the requested item exactly?",
                "Which SKU should be picked for this request?",
                "Which catalog entry is the item the customer asked for?",
            ],
            "tariff": [
                "Which tariff line applies to this shipment?",
                "Under the rate guide, which tariff line prices this shipment?",
                "Which rate line should be charged for this shipment?",
            ],
        }[kind][q_style]
        question = {"type": "choice", "instructions": instructions, "criteria": criteria}

        fired = _fired(world, shown)
        control = not fired
        tags: list[str] = [f"kind:{kind}"]
        if control:
            tags.append("shape:similar_description")
            if world["band"]:
                gold = next(e for e in world["catalog"] if e["id"] == _gold_id(world))
                near = 1 if kind == "station" else 100
                value = world["query"]["value"]
                if min(value - gold["band"][0], gold["band"][1] - value) <= near:
                    tags.append("shape:range_boundary")
        difficulty = 2 + min(2, len(fired)) if fired else (1 if fair and len(shown) < 30 else 2)
        if not fair:
            difficulty += 1 + (len(shown) >= 150)
        skills = [] if fair else ["normalisation"] + (["summation"] if kind == "tariff" else [])
        return Rendered(
            request={"state": state, "questions": {qid: question}},
            format=fmt,
            difficulty=min(5, difficulty),
            traps=fired,
            skills=skills,
            control=control,
            tags=tags,
        )


# --------------------------------------------------------------------------------------------
# Rendering helpers
# --------------------------------------------------------------------------------------------


def _qid(world: dict[str, Any]) -> str:
    choices = {"station": ("depot", "station"), "sku": ("sku", "item"), "tariff": ("line", "rate")}[
        world["kind"]
    ]
    return choices[world["surface"]["seed"] % 2]


def _kg(grams: int) -> str:
    return f"{grams / 1000:.2f}".rstrip("0").rstrip(".") if grams % 100 == 0 else f"{grams / 1000:.2f}"


def _value_text(world: dict[str, Any], value: int) -> str:
    if world["kind"] == "station":
        return FSA_LETTERS[value]
    return f"{_kg(value)} kg"


def _band_text(world: dict[str, Any], band: list[int], area: str = "") -> str:
    lo, hi = band
    if world["kind"] == "station":
        return f"{area}{FSA_LETTERS[lo]}–{area}{FSA_LETTERS[hi]}"
    return f"{_kg(lo)}–{_kg(hi)} kg"


def _describe(world: dict[str, Any], entry: dict[str, Any], style: int) -> Any:
    a = entry["attrs"]
    kind = world["kind"]
    if kind == "station":
        prefixes = _band_text(world, entry["band"], a["area"])
        window = {"AM": "AM pickups", "PM": "PM pickups", "SAT": "SAT pickups"}[a["window"]]
        if style == 0:
            return f"{entry['label']} depot: FSA {prefixes}, {a['service']}, {window}"
        if style == 1:
            return {
                "depot": entry["label"],
                "prefixes": prefixes,
                "service": a["service"],
                "window": a["window"],
            }
        return f"{prefixes} | {a['service']} | {a['window']} | {entry['label']}"
    if kind == "tariff":
        band = _band_text(world, entry["band"])
        if style == 0:
            return f"{a['service']}, zone {a['zone']}, {a['commodity']}, {band}, base {entry['label']}"
        if style == 1:
            return {
                "service": a["service"],
                "zone": a["zone"],
                "commodity": a["commodity"],
                "weight": band,
                "base": entry["label"],
            }
        return f"{a['zone']} · {a['service']} · {a['commodity']} · {band} · {entry['label']}"
    if style == 0:
        return f"{a['type']}, {a['thread']} × {a['length']}, {a['material']}, box of {a['pack']}"
    if style == 1:
        return {
            "type": a["type"],
            "thread": a["thread"],
            "length": a["length"],
            "material": a["material"],
            "box": int(a["pack"]),
        }
    return f"{a['thread']} × {a['length']} {a['type']} – {a['material']} – {a['pack']}/box – {entry['label']}"


def _convention(world: dict[str, Any], rng: random.Random) -> str:
    kind, rule = world["kind"], world["band"]["rule"]
    upper = rule == "upper_exclusive"
    if kind == "station":
        area = rng.choice(sorted({e["attrs"]["area"] for e in world["catalog"]}))
        lo, hi = rng.sample(range(len(FSA_LETTERS)), 2)
        lo, hi = min(lo, hi), max(lo, hi)
        ex = f"{area}{FSA_LETTERS[lo]}–{area}{FSA_LETTERS[hi]}"
        first, last = f"{area}{FSA_LETTERS[lo]}", f"{area}{FSA_LETTERS[hi]}"
        lead = f"Prefix ranges run in alphabetical order of the FSA's third letter. A range such as {ex} "
        if upper:
            return (
                lead
                + f"includes its first prefix and excludes its last: {last} belongs to the next range, {first} to this one."
            )
        return (
            lead
            + f"excludes its first prefix and includes its last: {first} belongs to the previous range, {last} to this one."
        )
    lo, hi = sorted(rng.sample([1, 2, 3, 5, 10, 15, 20], 2))
    if upper:
        return rng.choice(
            [
                f"A weight band written {lo}–{hi} kg includes {lo} kg and excludes {hi} kg; a shipment of exactly {hi} kg takes the next band.",
                f"Bands include their lower limit and exclude their upper limit (for {lo}–{hi} kg, exactly {lo} kg is in the band and exactly {hi} kg is not).",
            ]
        )
    return rng.choice(
        [
            f"A weight band written {lo}–{hi} kg excludes {lo} kg and includes {hi} kg; a shipment of exactly {lo} kg takes the previous band.",
            f"Bands exclude their lower limit and include their upper limit (for {lo}–{hi} kg, exactly {hi} kg is in the band and exactly {lo} kg is not).",
        ]
    )


def _rules(world: dict[str, Any], regime: Regime, rng: random.Random) -> list[str]:
    kind = world["kind"]
    fair = regime == "fair"
    out: list[str] = []
    if kind == "station":
        out.append(
            rng.choice(
                [
                    "A depot entry serves a pickup only when its area (first two FSA characters), service and pickup window all equal the pickup's and the FSA's third letter falls in the entry's prefix range.",
                    "To route a pickup, find the entry whose area code, service and window are the pickup's and whose prefix range contains the FSA; all four must fit.",
                ]
            )
        )
        out.append(_convention(world, rng))
        out.append("Exactly one entry in the guide serves each pickup.")
        if not fair:
            out.append("The FSA is the first three characters of the postal code.")
            out.append(
                "Saturday pickups use the SAT window at any time; weekday pickups before 12:00 use AM and from 12:00 on use PM."
            )
            services = sorted({e["attrs"]["service"] for e in world["catalog"]})
            out.append("Service: " + "; ".join(SERVICE_RULE[s] for s in services) + ".")
    elif kind == "tariff":
        out.append(
            rng.choice(
                [
                    "A tariff line applies only when its zone, service and commodity class all equal the shipment's and the billable weight falls in its weight band.",
                    "Price a shipment on the line whose zone, service and commodity class match the shipment and whose weight band contains the billable weight.",
                ]
            )
        )
        out.append(_convention(world, rng))
        out.append("Exactly one line applies to each shipment.")
        if not fair:
            out.append("Billable weight is the sum of all piece weights (1 kg = 1,000 g).")
            out.append("Destination zone n is tariff zone Zn.")
            services = [
                s for s in TARIFF_SERVICES if any(e["attrs"]["service"] == s for e in world["catalog"])
            ]
            out.append(
                "Service by promised transit: "
                + "; ".join(
                    f"{s} = {TRANSIT[s]}" + ("" if s in ("Priority", "Express") else " business days")
                    for s in services
                )
                + "."
            )
            comms = sorted({e["attrs"]["commodity"] for e in world["catalog"]})
            out.append("Commodity class: " + "; ".join(COMMODITY_RULE[c] for c in comms) + ".")
    else:
        out.append(
            rng.choice(
                [
                    "An SKU matches only when its type, thread, length, material and box quantity all equal the request.",
                    "Pick the SKU whose type, thread size, length, material and box quantity are all exactly the ones requested.",
                ]
            )
        )
        out.append("Exactly one SKU matches each request.")
        if not fair:
            out.append(
                "Thread Mn means a nominal diameter of n mm. Catalog lengths are in millimetres (1 cm = 10 mm)."
            )
            out.append(
                "Material grades: A2 stainless is type 304, A4 stainless is type 316; zinc-plated and hot-dip galvanized steel are listed as such."
            )
    return out


def _facts(world: dict[str, Any], regime: Regime, rng: random.Random) -> list[tuple[str, str]]:
    kind = world["kind"]
    q = world["query"]
    a, raw = q["attrs"], q["raw"]
    if regime == "fair":
        if kind == "station":
            letter = FSA_LETTERS[q["value"]]
            return [
                ("FSA", f"{a['area']}{letter} (area {a['area']}, third letter {letter})"),
                ("service", a["service"]),
                ("pickup window", a["window"]),
            ]
        if kind == "tariff":
            n = len(raw["pieces"])
            return [
                ("zone", a["zone"]),
                ("service", a["service"]),
                ("commodity class", a["commodity"]),
                ("billable weight", f"{_kg(q['value'])} kg (sum of {n} pieces)"),
            ]
        return [
            ("type", a["type"]),
            ("thread", a["thread"]),
            ("length", a["length"]),
            ("material", a["material"]),
            ("box quantity", a["pack"]),
        ]
    if kind == "station":
        city = CITIES[a["area"][0]]
        postal = raw["postal"]
        postal = rng.choice([postal, postal.replace(" ", ""), postal.lower()])
        return [
            ("pickup address", f"{raw['street']}, {city} (Québec) {postal}"),
            ("pickup", f"{raw['day']} {raw['time']}"),
            ("request", raw["service"]),
        ]
    if kind == "tariff":
        pieces = []
        for g in raw["pieces"]:
            pieces.append(f"{g:,} g" if rng.random() < 0.4 else f"{g / 1000:.2f} kg")
        return [
            ("destination zone", a["zone"][1:]),
            ("transit", raw["transit"]),
            ("contents", raw["contents"]),
            ("pieces", ", ".join(pieces)),
        ]
    noun = a["type"] + ("es" if a["type"].endswith("sh") else "s")
    text = rng.choice(
        [
            f"Please send a box of {a['pack']} {noun}, {raw['thread']}, {raw['length']} long, {raw['material']}.",
            f"Need {noun} in {raw['material']}: {raw['thread']}, length {raw['length']}, {a['pack']} per box.",
            f"Looking for {raw['material']} {noun} ({raw['thread']}, {raw['length']}), boxed {a['pack']} to a box.",
        ]
    )
    return [("request", text)]


def _assemble(
    world: dict[str, Any],
    fmt: Format,
    org: str,
    ticket: str,
    agent: str,
    rules: list[str],
    facts: list[tuple[str, str]],
    fair: bool,
    rng: random.Random,
) -> str | dict[str, Any]:
    kind = world["kind"]
    doc = {"station": "Depot routing guide", "sku": "Fastener catalog", "tariff": "Freight rate guide"}[kind]
    entity = {"station": "pickup", "sku": "order line", "tariff": "shipment"}[kind]
    where = "options below" if rng.random() < 0.5 else "listed options"
    catalog_note = (
        f"The {where} are {'a shortlist from the' if fair else 'the full'} {doc.lower()}"
        f"{' (every entry the request could match is on it)' if fair else ''}."
    )
    clock = f"{rng.randint(7, 17):02d}:{rng.randint(0, 59):02d}"
    if fmt == "json":
        return {
            "guide": {"title": f"{org}: {doc}", "rules": rules, "note": catalog_note},
            entity: {"ticket": ticket, "handled_by": agent} | {k.replace(" ", "_"): v for k, v in facts},
        }
    lines: list[str]
    if fmt == "prose":
        lines = [f"{org}, {doc.lower()}. {' '.join(rules)} {catalog_note}", ""]
        lines.append(f"{agent} logged {entity} {ticket}: " + "; ".join(f"{k} {v}" for k, v in facts) + ".")
    elif fmt == "table":
        lines = [
            f"{org}: {doc}",
            "",
            *[f"- {r}" for r in rules],
            catalog_note,
            "",
            f"{entity.capitalize()} {ticket}",
        ]
        lines += ["| Field | Value |", "|---|---|", *[f"| {k} | {v} |" for k, v in facts]]
    elif fmt == "log":
        lines = [f"{org}: {doc}", *[f"RULE {i}: {r}" for i, r in enumerate(rules, start=1)], catalog_note, ""]
        lines += [f"[{clock}] {ticket} {k.replace(' ', '_')}={v}" for k, v in facts]
        lines.append(f"[{clock}] {ticket} assigned_to={agent}")
    else:  # email
        lines = [
            f"From: {agent} <dispatch@{org.split()[0].lower()}.example>",
            f"Subject: {entity} {ticket}",
            "",
            "Hi team,",
            "",
            "Can you find the right entry for this one?",
            *[f"  {k}: {v}" for k, v in facts],
            "",
            f"Reminder from the {doc.lower()} ({org}):",
            *[f"- {r}" for r in rules],
            catalog_note,
        ]
    return "\n".join(lines)


GENERATOR = CatalogGenerator()
