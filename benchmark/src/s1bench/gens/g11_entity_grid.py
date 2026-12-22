"""G11 `entity_grid`: per-entity yes/no decisions over a table with lookalike ids.

A world is a rule (2-3 conditions over numbers, categories and dates, combined with "all" or
"any"), a table of 5-20 entities whose ids look alike (C-14, C-41, C-114), optional correction
rows that replace an earlier row for the same id, and one noul question per asked entity: does
that entity satisfy the rule? The full specification is ``specs/families/entity_grid.md``.

Labels are fixed first: the asked entities' truths are exactly half true (an odd count's extra
label comes from :func:`balanced_slot`), then values are drawn to produce them. Scenario patterns
(control, one trap, two traps) come from a balanced slot too; the build retries only the values,
never the labels. Traps are computed by naive readers, not assumed: a trap is recorded only when
its reader gets an asked answer wrong, and a control is a world where every reader is right.
"""

from __future__ import annotations

import datetime as dt
import random
from itertools import permutations
from typing import Any

from s1bench.gens.base import FamilySpec, Generator, Rendered, balanced_slot
from s1bench.schema import Answer, Format, Regime

TRAPS = ("lookalike_ids", "duplicate_row_correction", "strict_vs_nonstrict", "column_order")
PATTERNS = ("control", "lookalike", "duplicate", "control", "strict", "column", "combo", "control")
WANTED = {
    "lookalike": "lookalike_ids",
    "duplicate": "duplicate_row_correction",
    "strict": "strict_vs_nonstrict",
    "column": "column_order",
}
QIDS = (
    "oak",
    "elm",
    "ash",
    "fir",
    "yew",
    "pine",
    "birch",
    "cedar",
    "maple",
    "larch",
    "alder",
    "aspen",
    "beech",
    "hazel",
    "rowan",
    "spruce",
    "willow",
    "poplar",
    "holly",
    "linden",
    "cherry",
    "walnut",
)
NICE_DAYS = (14, 21, 30, 45, 60, 90, 120, 180, 270, 365)
OPS = (">=", ">", "<=", "<")
INCLUSIVE = {">=": True, "<=": True, ">": False, "<": False}
FLIP = {">=": ">", ">": ">=", "<=": "<", "<": "<="}

# --------------------------------------------------------------------------------------------
# Themes: vocabulary and value ranges; solve never reads a theme.
# --------------------------------------------------------------------------------------------

THEMES: dict[str, dict[str, Any]] = {
    "rebate": {
        "orgs": [
            "Coopérative des Bois-Francs",
            "Coop agricole du Haut-Saint-François",
            "Coopérative Rive-Sud",
        ],
        "doc": "Year-end rebate review",
        "entity": "account",
        "prefixes": ["C", "AC", "K"],
        "decision": "qualify for the year-end rebate",
        "numbers": {
            "purchases": {
                "label": "purchases this year",
                "unit": "$",
                "lo": 300,
                "hi": 9800,
                "parts": "monthly statements",
            },
            "credits": {
                "label": "credits this year",
                "unit": "$",
                "lo": 300,
                "hi": 9800,
                "parts": "credit notes",
            },
            "visits": {"label": "store visits", "unit": "", "lo": 2, "hi": 80, "parts": "visits per quarter"},
        },
        "pair": ["purchases", "credits"],
        "categories": {
            "region": {
                "label": "region",
                "values": ["Estrie", "Mauricie", "Outaouais", "Laurentides", "Gaspésie", "Abitibi"],
            },
            "tier": {"label": "tier", "values": ["bronze", "silver", "gold", "platinum"]},
        },
        "dates": {"joined": "join date", "last_order": "last order date"},
    },
    "drivers": {
        "orgs": ["Transports Boréal", "Camionnage Fleurdelys", "Groupe Routier Mauricie"],
        "doc": "Safety bonus eligibility",
        "entity": "driver",
        "prefixes": ["D", "DR", "T"],
        "decision": "qualify for the safety bonus",
        "numbers": {
            "km_logged": {
                "label": "km logged",
                "unit": "km",
                "lo": 2000,
                "hi": 48000,
                "parts": "weekly logs",
            },
            "km_planned": {
                "label": "km planned",
                "unit": "km",
                "lo": 2000,
                "hi": 48000,
                "parts": "planned legs",
            },
            "incidents": {
                "label": "minor incidents",
                "unit": "",
                "lo": 0,
                "hi": 12,
                "parts": "incidents per quarter",
            },
        },
        "pair": ["km_logged", "km_planned"],
        "categories": {
            "terminal": {
                "label": "terminal",
                "values": ["Lévis", "Drummondville", "Rimouski", "Sherbrooke", "Joliette"],
            },
            "licence": {"label": "licence class", "values": ["class 1", "class 3", "class 5"]},
        },
        "dates": {"hired": "hire date", "course": "last safety course date"},
    },
    "shipments": {
        "orgs": ["Entrepôt Portneuf", "Douane-Express Beauport", "Transit Lac-Mégantic"],
        "doc": "Release-without-inspection screen",
        "entity": "shipment",
        "prefixes": ["S", "SH", "P"],
        "decision": "qualify for release without inspection",
        "numbers": {
            "declared": {
                "label": "declared value",
                "unit": "$",
                "lo": 500,
                "hi": 24000,
                "parts": "line items",
            },
            "insured": {
                "label": "insured value",
                "unit": "$",
                "lo": 500,
                "hi": 24000,
                "parts": "policy lines",
            },
            "weight": {"label": "gross weight", "unit": "kg", "lo": 40, "hi": 2600, "parts": "pallets"},
        },
        "pair": ["declared", "insured"],
        "categories": {
            "origin": {
                "label": "origin port",
                "values": ["Port-Cartier", "Baie-Comeau", "Sept-Îles", "Gaspé", "Matane"],
            },
            "commodity": {
                "label": "commodity",
                "values": ["textiles", "machinery", "food", "paper", "chemicals"],
            },
        },
        "dates": {"arrived": "arrival date", "manifest": "manifest filing date"},
    },
    "suppliers": {
        "orgs": [
            "Ville de Saint-Aubin-des-Rapides",
            "Municipalité de Lac-aux-Hérons",
            "Centre de services Val-des-Cèdres",
        ],
        "doc": "Supplier audit selection",
        "entity": "supplier",
        "prefixes": ["V", "F", "SUP"],
        "decision": "get selected for the audit",
        "numbers": {
            "invoiced": {
                "label": "amount invoiced",
                "unit": "$",
                "lo": 1000,
                "hi": 60000,
                "parts": "invoices",
            },
            "paid": {"label": "amount paid", "unit": "$", "lo": 1000, "hi": 60000, "parts": "payments"},
            "defects": {
                "label": "defect reports",
                "unit": "",
                "lo": 0,
                "hi": 25,
                "parts": "reports per quarter",
            },
        },
        "pair": ["invoiced", "paid"],
        "categories": {
            "sector": {
                "label": "sector",
                "values": ["paving", "snow removal", "lighting", "landscaping", "plumbing"],
            },
            "status": {"label": "status", "values": ["preferred", "standard", "probation"]},
        },
        "dates": {"audit": "last audit date", "contract": "contract start date"},
    },
    "units": {
        "orgs": ["Habitations Rivière-du-Nord", "Gestion Immobilière Bellechasse", "OMH Vallée-Bleue"],
        "doc": "Unit visit planning",
        "entity": "unit",
        "prefixes": ["U", "APT", "L"],
        "decision": "need a site visit",
        "numbers": {
            "arrears": {
                "label": "rent arrears",
                "unit": "$",
                "lo": 100,
                "hi": 6400,
                "parts": "missed payments",
            },
            "deposit": {
                "label": "deposit held",
                "unit": "$",
                "lo": 100,
                "hi": 6400,
                "parts": "deposit instalments",
            },
            "work_orders": {
                "label": "open work orders",
                "unit": "",
                "lo": 0,
                "hi": 18,
                "parts": "orders per building wing",
            },
        },
        "pair": ["arrears", "deposit"],
        "categories": {
            "building": {
                "label": "building",
                "values": ["Les Pins", "Le Belvédère", "Domaine Huron", "Place Marquette", "Les Saules"],
            },
            "layout": {"label": "layout", "values": ["studio", "3½", "4½", "5½"]},
        },
        "dates": {"lease": "lease start date", "inspection": "last inspection date"},
    },
}

MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
LONG_MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)

# --------------------------------------------------------------------------------------------
# Semantics (shared by solve and the naive readers)
# --------------------------------------------------------------------------------------------


def _compare(value: int, op: str, threshold: int) -> bool:
    if op == ">=":
        return value >= threshold
    if op == ">":
        return value > threshold
    if op == "<=":
        return value <= threshold
    if op == "<":
        return value < threshold
    raise ValueError(op)


def _days(world: dict[str, Any], iso: str) -> int:
    return (dt.date.fromisoformat(world["as_of"]) - dt.date.fromisoformat(iso)).days


def _effective(world: dict[str, Any], entity_id: str, first: bool = False) -> dict[str, Any]:
    rows = [r for r in world["rows"] if r["id"] == entity_id]
    return rows[0] if first else rows[-1]


def _cond(
    world: dict[str, Any],
    cond: dict[str, Any],
    row: dict[str, Any],
    flip: bool = False,
    sibling: bool = False,
) -> bool:
    kind = cond["kind"]
    if kind == "category":
        inside = row["categories"][cond["field"]] in cond["values"]
        return inside if cond["op"] == "in" else not inside
    op = FLIP[cond["op"]] if flip else cond["op"]
    if kind == "number":
        field = cond["field"]
        if sibling and world["sibling"]["of"] == field:
            field = world["sibling"]["field"]
        return _compare(row["numbers"][field]["total"], op, cond["value"])
    if kind == "days":
        return _compare(_days(world, row["dates"][cond["field"]]), op, cond["value"])
    raise ValueError(kind)


def _qualifies(world: dict[str, Any], row: dict[str, Any], flip: bool = False, sibling: bool = False) -> bool:
    results = [_cond(world, c, row, flip, sibling) for c in world["rule"]["conditions"]]
    return all(results) if world["rule"]["combine"] == "all" else any(results)


def _digits_split(entity_id: str) -> tuple[str, str]:
    prefix, _, digits = entity_id.rpartition("-")
    return prefix, digits


def _lookalike(a: str, b: str) -> bool:
    """Same prefix and digit strings that are permutations, or one digit inserted or removed."""
    pa, da = _digits_split(a)
    pb, db = _digits_split(b)
    if pa != pb or da == db:
        return False
    if sorted(da) == sorted(db):
        return True
    long, short = (da, db) if len(da) > len(db) else (db, da)
    return len(long) == len(short) + 1 and any(long[:i] + long[i + 1 :] == short for i in range(len(long)))


def _ids(world: dict[str, Any]) -> list[str]:
    return list(dict.fromkeys(r["id"] for r in world["rows"]))


def _fired(world: dict[str, Any]) -> list[str]:
    """Traps whose naive reader gets at least one asked answer wrong."""
    gold = {a["id"]: _qualifies(world, _effective(world, a["id"])) for a in world["asks"]}
    ids = _ids(world)
    fired: list[str] = []
    for a in world["asks"]:
        e = a["id"]
        if any(
            _qualifies(world, _effective(world, other)) != gold[e] for other in ids if _lookalike(e, other)
        ):
            fired.append("lookalike_ids")
            break
    if any(_qualifies(world, _effective(world, e, first=True)) != g for e, g in gold.items()):
        fired.append("duplicate_row_correction")
    if any(_qualifies(world, _effective(world, e), flip=True) != g for e, g in gold.items()):
        fired.append("strict_vs_nonstrict")
    if any(_qualifies(world, _effective(world, e), sibling=True) != g for e, g in gold.items()):
        fired.append("column_order")
    return fired


def _shapes(world: dict[str, Any]) -> list[str]:
    """Trap shapes present in the world (whether or not the trap fires)."""
    asked = [a["id"] for a in world["asks"]]
    ids = _ids(world)
    out = []
    if any(_lookalike(e, o) for e in asked for o in ids):
        out.append("lookalike_ids")
    if any(r["correction"] for r in world["rows"]):
        out.append("duplicate_row_correction")
    for e in asked:
        row = _effective(world, e)
        for c in world["rule"]["conditions"]:
            if c["kind"] == "number" and row["numbers"][c["field"]]["total"] == c["value"]:
                out.append("strict_vs_nonstrict")
                break
            if c["kind"] == "days" and _days(world, row["dates"][c["field"]]) == c["value"]:
                out.append("strict_vs_nonstrict")
                break
        if "strict_vs_nonstrict" in out:
            break
    out.append("column_order")  # the sibling column always sits beside the rule column
    return out


# --------------------------------------------------------------------------------------------
# Construction helpers
# --------------------------------------------------------------------------------------------


class _Retry(Exception):
    """The draw cannot satisfy the requested shape; the caller redraws the values."""


def _outcome(combine: str, vec: list[bool]) -> bool:
    return all(vec) if combine == "all" else any(vec)


def _vector(rng: random.Random, combine: str, n: int, truth: bool) -> list[bool]:
    if combine == "all" and truth:
        return [True] * n
    if combine == "any" and not truth:
        return [False] * n
    odd = combine == "all"  # the value that must appear at least once (False for all, True for any)
    target = not odd
    k = 1 if rng.random() < 0.6 else rng.randint(1, n)
    picks = set(rng.sample(range(n), k))
    return [target if i in picks else not target for i in range(n)]


def _decisive_vector(combine: str, n: int, truth: bool, i: int, others_extra: bool = False) -> list[bool]:
    """A vector with outcome ``truth`` where flipping condition ``i`` flips the outcome or, with
    ``others_extra``, where it does not (a second condition repeats condition i's value)."""
    if combine == "all":
        vec = [True] * n if truth else [k != i for k in range(n)]
    else:
        vec = [k == i for k in range(n)] if truth else [False] * n
    if others_extra:
        j = next(j for j in range(n) if j != i)
        vec[j] = vec[i]
    return vec


def _split(total: int, rng: random.Random) -> list[int]:
    """``total`` as 2-5 positive parts (a single part when the total is below 2)."""
    if total < 2:
        return [total]
    k = min(rng.randint(2, 5), total)
    cuts = sorted(rng.sample(range(1, total), k - 1))
    return [b - a for a, b in zip([0, *cuts], [*cuts, total], strict=True)]


def _side_value(rng: random.Random, lo: int, hi: int, threshold: int, above: bool) -> int:
    """A value strictly above (or below) ``threshold`` within [lo, hi], often near it."""
    a, b = (threshold + 1, hi) if above else (lo, threshold - 1)
    if a > b:
        raise _Retry
    if rng.random() < 0.5:
        reach = max(1, (hi - lo) // 15)
        a, b = (a, min(b, a + reach)) if above else (max(a, b - reach), b)
    return rng.randint(a, b)


def _nice(value: int, lo: int, hi: int) -> int:
    span = hi - lo
    step = 500 if span >= 20000 else 100 if span >= 4000 else 50 if span >= 1000 else 10 if span >= 200 else 1
    return max(lo + 1, round(value / step) * step)


def _new_ids(rng: random.Random, prefix: str, n: int) -> list[str]:
    """``n`` distinct ids built in lookalike clusters (permutations and doubled digits)."""
    ids: list[str] = []
    seen_digits: set[str] = set()
    for _ in range(200):
        if len(ids) >= n:
            break
        length = rng.choice([2, 2, 3])
        base = "".join(rng.sample("123456789", 1) + rng.sample("0123456789", length - 1))
        if len(set(base)) != len(base):
            continue
        variants = {"".join(p) for p in permutations(base) if p[0] != "0"}
        for pos in range(len(base)):
            doubled = base[:pos] + base[pos] + base[pos:]
            variants.add(doubled)
        variants.discard(base)
        size = min(n - len(ids), rng.choice([1, 2, 2, 3, 3, 4]))
        cluster = [base, *rng.sample(sorted(variants), min(size - 1, len(variants)))]
        for digits in cluster:
            if digits not in seen_digits:
                seen_digits.add(digits)
                ids.append(f"{prefix}-{digits}")
    if len(ids) < n:
        raise _Retry
    return ids[:n]


def _components(ids: list[str]) -> list[list[str]]:
    """Connected components of the lookalike relation, in first-seen order."""
    left = list(ids)
    out: list[list[str]] = []
    while left:
        comp = [left.pop(0)]
        grew = True
        while grew:
            grew = False
            for x in list(left):
                if any(_lookalike(x, y) for y in comp):
                    comp.append(x)
                    left.remove(x)
                    grew = True
        out.append(comp)
    return out


# --------------------------------------------------------------------------------------------
# Rendering helpers
# --------------------------------------------------------------------------------------------


def _money(value: int, unit: str) -> str:
    if unit == "$":
        return f"${value:,}"
    return f"{value:,} {unit}" if unit else f"{value:,}"


def _fmt_date(iso: str, style: str) -> str:
    d = dt.date.fromisoformat(iso)
    if style == "long":
        return f"{LONG_MONTHS[d.month - 1]} {d.day}, {d.year}"
    if style == "dmy":
        return f"{d.day} {MONTHS[d.month - 1]} {d.year}"
    if style == "slash":
        return f"{d.year}/{d.month:02d}/{d.day:02d}"
    return iso


def _join(values: list[str], word: str) -> str:
    return values[0] if len(values) == 1 else ", ".join(values[:-1]) + f" {word} " + values[-1]


def _cond_text(theme: dict[str, Any], cond: dict[str, Any], as_of_text: str, rng: random.Random) -> str:
    kind, op = cond["kind"], cond["op"]
    if kind == "category":
        label = theme["categories"][cond["field"]]["label"]
        if op == "in":
            return f"{label} is {_join(cond['values'], 'or')}"
        if len(cond["values"]) == 1:
            return f"{label} is not {cond['values'][0]}"
        return f"{label} is neither {_join(cond['values'], 'nor')}"
    if kind == "number":
        spec = theme["numbers"][cond["field"]]
        v = _money(cond["value"], spec["unit"])
        words = {
            ">=": [f"at least {v}", f"{v} or more"],
            ">": [f"more than {v}", f"above {v}"],
            "<=": [f"at most {v}", f"{v} or less"],
            "<": [f"less than {v}", f"below {v}"],
        }[op]
        return f"{spec['label']} of {rng.choice(words)}"
    label = theme["dates"][cond["field"]]
    n = cond["value"]
    words = {">=": "at least", ">": "more than", "<=": "at most", "<": "fewer than"}[op]
    return f"{label} {words} {n} days before {as_of_text}"


class EntityGridGenerator(Generator):
    spec = FamilySpec(
        code="G11",
        name="entity_grid",
        version=1,
        domain="core_skills",
        title="Per-entity rule decisions over a table with lookalike ids",
        skills=("entity_binding", "condition_matching"),
        default_count=150,
    )

    # ---- sampling -----------------------------------------------------------------------

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        name = self.spec.name
        pattern = PATTERNS[balanced_slot(name, index, len(PATTERNS), salt="pattern")]
        big = balanced_slot(name, index, 5, salt="size") == 0
        extra_true = balanced_slot(name, index, 2, salt="extra") == 0
        n_ask = rng.randint(11, 16) if big else rng.randint(5, 10)
        n_true = n_ask // 2 + (n_ask % 2 if extra_true else 0)
        labels = [True] * n_true + [False] * (n_ask - n_true)
        rng.shuffle(labels)
        combo = rng.sample(sorted(WANTED), 2) if pattern == "combo" else []
        for _ in range(2000):
            try:
                world = self._build(rng, pattern, combo, labels, big)
            except _Retry:
                continue
            if world is not None:
                return world
        raise RuntimeError(f"entity_grid: could not build world {index} ({pattern})")

    def _build(
        self, rng: random.Random, pattern: str, combo: list[str], labels: list[bool], big: bool
    ) -> dict[str, Any] | None:
        steps = combo if pattern == "combo" else ([] if pattern == "control" else [pattern])
        control = pattern == "control"
        theme_key = rng.choice(sorted(THEMES))
        theme = THEMES[theme_key]
        as_of = dt.date(2026, 1, 12) + dt.timedelta(days=rng.randint(0, 330))
        n_ask = len(labels)

        # rule
        rule_num = rng.choice(theme["pair"])
        sib = next(f for f in theme["pair"] if f != rule_num)
        extra_pool = [("category", f) for f in theme["categories"]] + [("days", f) for f in theme["dates"]]
        third = next(f for f in theme["numbers"] if f not in theme["pair"])
        extra_pool.append(("number", third))
        extras = rng.sample(extra_pool, rng.choice([1, 2, 2]))
        fields = [("number", rule_num), *extras]
        rng.shuffle(fields)
        conditions = [self._condition(rng, theme, kind, field) for kind, field in fields]
        combine = "all" if rng.random() < 0.65 else "any"
        n_cond = len(conditions)

        # ids and truths
        n_ids = min(20, n_ask + rng.randint(0 if big else 1, 6))
        n_ids = max(n_ids, 5)
        ids = _new_ids(rng, rng.choice(theme["prefixes"]), n_ids)
        truth: dict[str, bool] = {}
        asked: list[str] = []
        if control:
            asked, truth = self._control_truths(rng, ids, labels)
        else:
            asked = rng.sample(ids, n_ask)
            truth = dict(zip(asked, labels, strict=True))
            for e in ids:
                truth.setdefault(e, rng.random() < 0.5)
            if "lookalike" in steps and not any(
                truth[o] != truth[e] for e in asked for o in ids if _lookalike(e, o)
            ):
                mates = [(e, o) for e in asked for o in ids if _lookalike(e, o) and o not in asked]
                if not mates:
                    raise _Retry
                e, o = rng.choice(mates)
                truth[o] = not truth[e]

        vectors = {e: _vector(rng, combine, n_cond, truth[e]) for e in ids}
        boundary: dict[str, int] = {}  # entity -> condition index set exactly on the threshold
        threshold_conds = [i for i, c in enumerate(conditions) if c["kind"] in ("number", "days")]
        if "strict" in steps:
            i = rng.choice(threshold_conds)
            want = INCLUSIVE[conditions[i]["op"]]
            cands = [e for e in asked if truth[e] == want]
            e = rng.choice(cands)
            vectors[e] = _decisive_vector(combine, n_cond, truth[e], i)
            boundary[e] = i
        elif rng.random() < (0.5 if control else 0.2):
            # shape only: a value on the threshold where the other conditions settle the answer
            i = rng.choice(threshold_conds)
            inclusive = INCLUSIVE[conditions[i]["op"]]
            need = combine != "all"  # the outcome where a repeat leaves it settled
            if inclusive == need:
                cands = [e for e in asked if truth[e] == need]
                if cands:
                    e = rng.choice(cands)
                    vectors[e] = _decisive_vector(combine, n_cond, truth[e], i, others_extra=True)
                    boundary[e] = i
        sib_index = next(
            i for i, c in enumerate(conditions) if c["kind"] == "number" and c["field"] == rule_num
        )
        column_target: str | None = None
        if "column" in steps:
            column_target = rng.choice([e for e in asked if e not in boundary])
            vectors[column_target] = _decisive_vector(combine, n_cond, truth[column_target], sib_index)

        rows: dict[str, dict[str, Any]] = {}
        for e in ids:
            rows[e] = self._row(rng, theme, conditions, as_of, e, vectors[e], boundary.get(e))
        # sibling column values
        for e in ids:
            self._sibling(
                rng,
                theme,
                conditions[sib_index],
                rows[e],
                rule_num,
                sib,
                flip=e == column_target,
                keep=e in asked,
            )

        # corrections
        originals: dict[str, dict[str, Any]] = {}
        if "duplicate" in steps:
            e = rng.choice([x for x in asked if x not in boundary and x != column_target])
            vec = _vector(rng, combine, n_cond, not truth[e])
            originals[e] = self._row(rng, theme, conditions, as_of, e, vec, None)
        n_shape = rng.choice([0, 1, 1, 2]) if control else rng.choice([0, 0, 1])
        for e in rng.sample(ids, min(n_shape, len(ids))):
            if e in originals or e in boundary or e == column_target:
                continue
            vec = _vector(rng, combine, n_cond, truth[e])
            originals[e] = self._row(rng, theme, conditions, as_of, e, vec, None)
        for e, row in originals.items():
            self._sibling(rng, theme, conditions[sib_index], row, rule_num, sib, flip=False, keep=False)
            rows[e]["correction"] = True

        order = sorted(ids) if rng.random() < 0.4 else rng.sample(ids, len(ids))
        listing = [originals[e] if e in originals else rows[e] for e in order]
        for e in originals:
            pos = order.index(e)
            at = rng.randint(pos + 1, len(listing)) if rng.random() < 0.5 else len(listing)
            listing.insert(at, rows[e])
        if len(listing) > 23:
            return None

        qids = rng.sample(QIDS, n_ask)
        asks = [{"qid": q, "id": e} for q, e in zip(qids, asked, strict=True)]
        world: dict[str, Any] = {
            "theme": theme_key,
            "as_of": as_of.isoformat(),
            "rule": {"combine": combine, "conditions": conditions},
            "sibling": {"of": rule_num, "field": sib},
            "rows": listing,
            "asks": asks,
            "pattern": pattern,
            "big": big,
            "surface": {"seed": rng.randrange(10**9)},
        }
        gold = self.solve(world)
        if [gold[a["qid"]] for a in asks] != labels:
            return None
        fired = _fired(world)
        if control and fired:
            return None
        if any(WANTED[s] not in fired for s in steps):
            return None
        return world

    @staticmethod
    def _control_truths(
        rng: random.Random, ids: list[str], labels: list[bool]
    ) -> tuple[list[str], dict[str, bool]]:
        """Asked entities with their fixed labels, every lookalike component homogeneous."""
        need = {True: labels.count(True), False: labels.count(False)}
        comps = _components(ids)
        rng.shuffle(comps)
        truth: dict[str, bool] = {}
        picked: dict[bool, list[str]] = {True: [], False: []}
        remaining_ids = len(ids)
        for comp in comps:
            remaining_ids -= len(comp)
            open_labels = [lab for lab in (True, False) if need[lab] > 0]
            if not open_labels:
                lab = rng.random() < 0.5
                truth.update(dict.fromkeys(comp, lab))
                continue
            lab = max(open_labels, key=lambda x: (need[x], rng.random()))
            t_min = max(1, need[True] + need[False] - remaining_ids)
            t_max = min(need[lab], len(comp))
            if t_min > t_max:
                raise _Retry
            take = t_max if rng.random() < 0.6 else rng.randint(t_min, t_max)
            members = rng.sample(comp, take)
            picked[lab].extend(members)
            need[lab] -= take
            truth.update(dict.fromkeys(comp, lab))
        if need[True] or need[False]:
            raise _Retry
        pools = {lab: list(v) for lab, v in picked.items()}
        asked = [pools[lab].pop() for lab in labels]
        return asked, truth

    @staticmethod
    def _condition(rng: random.Random, theme: dict[str, Any], kind: str, field: str) -> dict[str, Any]:
        if kind == "category":
            values = theme["categories"][field]["values"]
            op = "in" if rng.random() < 0.65 else "not_in"
            k = rng.randint(1, min(3, len(values) - 1)) if op == "in" else rng.randint(1, 2)
            chosen = sorted(rng.sample(values, k), key=values.index)
            return {"kind": "category", "field": field, "op": op, "values": chosen}
        op = rng.choice(OPS)
        if kind == "days":
            return {"kind": "days", "field": field, "op": op, "value": rng.choice(NICE_DAYS)}
        spec = theme["numbers"][field]
        lo, hi = spec["lo"], spec["hi"]
        quarter = max(1, (hi - lo) // 4)
        t = _nice(rng.randint(lo + quarter, hi - quarter), lo, hi)
        return {"kind": "number", "field": field, "op": op, "value": t}

    @staticmethod
    def _row(
        rng: random.Random,
        theme: dict[str, Any],
        conditions: list[dict[str, Any]],
        as_of: dt.date,
        entity_id: str,
        vec: list[bool],
        boundary: int | None,
    ) -> dict[str, Any]:
        numbers: dict[str, dict[str, Any]] = {}
        cats: dict[str, str] = {}
        dates: dict[str, str] = {}
        ruled = {c["field"]: (i, c) for i, c in enumerate(conditions)}
        for field, spec in theme["numbers"].items():
            lo, hi = spec["lo"], spec["hi"]
            if field in ruled:
                i, c = ruled[field]
                if boundary == i:
                    total = c["value"]
                else:
                    above = (c["op"] in (">=", ">")) == vec[i]
                    total = _side_value(rng, lo, hi, c["value"], above)
            else:
                total = rng.randint(lo, hi)
            numbers[field] = {"total": total, "parts": _split(total, rng)}
        for field, spec in theme["categories"].items():
            values = spec["values"]
            if field in ruled:
                i, c = ruled[field]
                inside = (c["op"] == "in") == vec[i]
                pool = [v for v in values if (v in c["values"]) == inside]
                cats[field] = rng.choice(pool)
            else:
                cats[field] = rng.choice(values)
        for field in theme["dates"]:
            if field in ruled:
                i, c = ruled[field]
                if boundary == i:
                    days = c["value"]
                else:
                    above = (c["op"] in (">=", ">")) == vec[i]
                    days = _side_value(rng, 0, 730, c["value"], above)
            else:
                days = rng.randint(0, 730)
            dates[field] = (as_of - dt.timedelta(days=days)).isoformat()
        return {"id": entity_id, "correction": False, "numbers": numbers, "categories": cats, "dates": dates}

    @staticmethod
    def _sibling(
        rng: random.Random,
        theme: dict[str, Any],
        cond: dict[str, Any],
        row: dict[str, Any],
        rule_num: str,
        sib: str,
        *,
        flip: bool,
        keep: bool,
    ) -> None:
        """Set the sibling column: on the rule column's side of the threshold (``keep``), on the
        other side (``flip``), or anywhere off the threshold."""
        spec = theme["numbers"][sib]
        real = row["numbers"][rule_num]["total"]
        t = cond["value"]
        if flip or keep:
            real_above = real > t if real != t else (cond["op"] in (">=", "<"))
            above = real_above != flip
            total = _side_value(rng, spec["lo"], spec["hi"], t, above)
        else:
            total = rng.randint(spec["lo"], spec["hi"])
            if total == t:
                total += 1
        row["numbers"][sib] = {"total": total, "parts": _split(total, rng)}

    # ---- gold ---------------------------------------------------------------------------

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        return {a["qid"]: _qualifies(world, _effective(world, a["id"])) for a in world["asks"]}

    def regimes_for(self, world: dict[str, Any]) -> tuple[Regime, ...]:
        return ("stress",) if len(world["asks"]) > 10 else self.spec.regimes

    def explain(self, world: dict[str, Any]) -> str | None:
        gold = self.solve(world)
        yes = [a["id"] for a in world["asks"] if gold[a["qid"]]]
        no = [a["id"] for a in world["asks"] if not gold[a["qid"]]]
        fired = _fired(world)
        corrected = sorted({r["id"] for r in world["rows"] if r["correction"]})
        rule = f"{world['rule']['combine']} of {len(world['rule']['conditions'])} conditions"
        head = f"Rule needs {rule}; qualify: {', '.join(yes) or 'none'}; not: {', '.join(no) or 'none'}"
        if corrected:
            head += f"; correction rows used for {', '.join(corrected)}"
        tail = f"traps: {', '.join(fired)}" if fired else "control (every naive reading agrees)"
        return f"{head}; {tail}."

    # ---- rendering ----------------------------------------------------------------------

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        theme = THEMES[world["theme"]]
        shared = random.Random(world["surface"]["seed"])  # identical across regimes
        org = shared.choice(theme["orgs"])
        q_style = shared.randrange(3)
        entity = theme["entity"]
        fair = regime == "fair"
        fmt: Format = rng.choice(["table", "json", "log", "prose", "table"])
        date_style = "iso" if fair else rng.choice(["iso", "long", "dmy", "slash"])
        as_of_text = _fmt_date(world["as_of"], date_style)
        conditions = world["rule"]["conditions"]
        any_correction = any(r["correction"] for r in world["rows"])

        lead = rng.choice(
            [
                f"A{'n' if entity[0] in 'aeiou' else ''} {entity} must meet",
                f"To {theme['decision']}, a{'n' if entity[0] in 'aeiou' else ''} {entity} must meet",
                f"Rule for this review: a{'n' if entity[0] in 'aeiou' else ''} {entity} must meet",
            ]
        )
        joiner = (
            "every condition below" if world["rule"]["combine"] == "all" else "at least one condition below"
        )
        cond_lines = [f"({i}) {_cond_text(theme, c, as_of_text, rng)}" for i, c in enumerate(conditions, 1)]
        notes = [
            "'At least' and 'or more' include the threshold; 'more than' and 'above' do not. "
            "'At most' and 'or less' include it; 'less than', 'fewer than' and 'below' do not."
        ]
        if any(c["kind"] == "days" for c in conditions):
            notes.append(
                f"Days before {as_of_text} are calendar days from the date to {as_of_text} "
                "(a date on that day counts 0)."
            )
        notes.append(
            "A row marked CORRECTION replaces every earlier row with the same id; only the latest row for an id counts."
        )
        if not fair:
            ruled_numbers = sorted(
                {theme["numbers"][c["field"]]["label"] for c in conditions if c["kind"] == "number"}
            )
            for label in ruled_numbers:
                notes.append(f"The {label} figure is the sum of the amounts listed in its column.")
        rule_text = f"{lead} {joiner}: " + "; ".join(cond_lines) + "."
        title = f"{org}: {theme['doc']} as of {as_of_text}"

        columns = self._columns(world, theme, fair)
        table_rows = [self._cells(world, theme, row, columns, fair, date_style) for row in world["rows"]]
        header = ["id", *(["note"] if any_correction else []), *(label for _, label in columns)]

        state: str | dict[str, Any]
        if fmt == "json":
            state = {
                "review": {"title": title, "rule": rule_text, "notes": notes},
                "rows": [
                    {h: c for h, c in zip(header, cells, strict=True) if c != ""} for cells in table_rows
                ],
            }
        else:
            lines = [title, "", rule_text, *notes, ""]
            if fmt == "table":
                lines += ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
                lines += ["| " + " | ".join(str(c) for c in cells) + " |" for cells in table_rows]
            elif fmt == "log":
                clock = rng.randint(7, 16)
                for n, cells in enumerate(table_rows):
                    pairs = " ".join(
                        f"{h.replace(' ', '_')}={str(c).replace(' ', '_')}"
                        for h, c in zip(header, cells, strict=True)
                        if c != ""
                    )
                    lines.append(
                        f"{world['as_of'] if fair else as_of_text} {clock:02d}:{(n * 3) % 60:02d} row {pairs}"
                    )
            else:
                skip = 2 if any_correction else 1
                for cells in table_rows:
                    parts = [f"{h} {c}" for h, c in zip(header[skip:], cells[skip:], strict=True)]
                    mark = " (CORRECTION)" if any_correction and cells[1] else ""
                    lines.append(f"- {entity.capitalize()} {cells[0]}{mark}: " + "; ".join(parts) + ".")
            state = "\n".join(lines)

        questions: dict[str, Any] = {}
        for a in world["asks"]:
            text = [
                f"Does {entity} {a['id']} {theme['decision']}?",
                f"Under the stated rule, does {entity} {a['id']} {theme['decision']}?",
                f"Based on the table, does {entity} {a['id']} {theme['decision']}?",
            ][q_style]
            questions[a["qid"]] = {"type": "noul", "instructions": text}

        fired = _fired(world)
        big = len(world["asks"]) > 10
        if fired:
            difficulty = 2 + min(2, len(fired))
        else:
            shapes = [s for s in _shapes(world) if s in ("duplicate_row_correction", "strict_vs_nonstrict")]
            difficulty = 2 if shapes or len(world["rows"]) > 10 else 1
        if not fair:
            difficulty += 1
        difficulty = min(5, difficulty + (1 if big and difficulty < 5 else 0))
        tags = [] if fired else [f"shape:{s}" for s in _shapes(world)]
        if any_correction:
            tags.append("corrections")
        if big:
            tags.append("many_questions")
        skills = [] if fair else ["summation", "date_arithmetic"]
        return Rendered(
            request={"state": state, "questions": questions},
            format=fmt,
            difficulty=difficulty,
            traps=fired,
            skills=skills,
            control=not fired,
            tags=tags,
        )

    @staticmethod
    def _columns(
        world: dict[str, Any], theme: dict[str, Any], fair: bool
    ) -> list[tuple[tuple[str, str], str]]:
        """Columns after id/note as ((kind, field), header label). The sibling column is placed
        immediately before the rule's number column."""
        ruled = {c["field"] for c in world["rule"]["conditions"]}
        sib, of = world["sibling"]["field"], world["sibling"]["of"]
        out: list[tuple[tuple[str, str], str]] = []
        for field in theme["numbers"]:
            if field == sib:
                continue
            for f in [sib, field] if field == of else [field]:
                s = theme["numbers"][f]
                label = s["label"]
                out.append((("number", f), f"{label} ({s['parts']})" if not fair and f in ruled else label))
        for field, spec in theme["categories"].items():
            out.append((("category", field), spec["label"]))
        for field, label in theme["dates"].items():
            out.append((("days", field), f"days since {label}" if fair else label))
        return out

    @staticmethod
    def _cells(
        world: dict[str, Any],
        theme: dict[str, Any],
        row: dict[str, Any],
        columns: list[tuple[tuple[str, str], str]],
        fair: bool,
        date_style: str,
    ) -> list[Any]:
        ruled = {c["field"] for c in world["rule"]["conditions"]}
        cells: list[Any] = [row["id"]]
        if any(r["correction"] for r in world["rows"]):
            cells.append("CORRECTION" if row["correction"] else "")
        for (kind, field), _ in columns:
            if kind == "number":
                num = row["numbers"][field]
                unit = theme["numbers"][field]["unit"]
                if not fair and field in ruled:
                    cells.append(" + ".join(_money(p, unit) for p in num["parts"]))
                else:
                    cells.append(_money(num["total"], unit))
            elif kind == "category":
                cells.append(row["categories"][field])
            else:
                iso = row["dates"][field]
                cells.append(_days(world, iso) if fair else _fmt_date(iso, date_style))
        return cells


GENERATOR = EntityGridGenerator()
