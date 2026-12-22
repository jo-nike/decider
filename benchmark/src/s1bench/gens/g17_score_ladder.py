"""G17 `score_ladder`: one magnitude scored on a thresholded rubric, in ladders of five worlds.

A world holds one magnitude, given through raw readings (minutes a load spent out of its
temperature range, dollars over a budget, percent of parcels delayed, days an invoice is overdue)
and a rubric of 3, 5 or 10 thresholded levels, sometimes reversed (level 0 is the worst). The one
question asks for the rubric level. The full specification is ``specs/families/score_ladder.md``.

**Ladders.** Five consecutive world indices (``index // 5``) form a ladder: they share the kind,
rubric, boundary convention, direction, names and layout and differ only in the magnitude.
:meth:`ScoreLadderGenerator.world_rng` seeds the shared part per ladder, so every world of a ladder
draws the same ladder (all five magnitudes) and keeps its own rung. ``rung`` is the world's rank by
magnitude inside its ladder (0 smallest), assigned to indices with :func:`balanced_slot` so it never
follows ``index % 5``. Worlds record ``ladder:<id>`` and ``rung:<n>`` tags.

**Balance.** The levels a ladder covers are fixed before any magnitude is drawn: a 5-level ladder
covers each level once, a 10-level ladder five distinct levels, a 3-level ladder every level (one of
them twice); magnitudes are then drawn inside the chosen bands. Traps are measured, not intended:
each rendering runs one naive reader per trap and lists the trap only when that reader gets the
level wrong.
"""

from __future__ import annotations

import random
from datetime import date, timedelta
from fractions import Fraction
from typing import Any

from s1bench.gens.base import FamilySpec, Generator, Rendered, balanced_slot
from s1bench.schema import Answer, Format, Regime

TRAPS = ("threshold_boundary", "reversed_rubric", "unit_conversion")
KINDS = ("minutes_out", "over_budget", "pct_delayed", "days_overdue")
LEVEL_COUNTS = (3, 5, 10)
QIDS = ("rating", "grade", "band", "tier")
RUNGS = 5

# Threshold geometry per kind, in base units (minutes, dollars, days, tenths of a percent).
# Increments are step * mult with mult drawn from MULTS and sorted, so bands widen upward.
STEPS: dict[str, tuple[int, ...]] = {
    "minutes_out": (5, 10, 15, 20, 30),
    "over_budget": (50, 100, 250, 500, 1000),
    "pct_delayed": (10, 20, 25, 30, 50),
    "days_overdue": (4, 5, 7, 10),
}
MULTS = (1, 1, 2, 2, 3)

# --------------------------------------------------------------------------------------------
# Vocabulary (fictional companies; real Québec place names)
# --------------------------------------------------------------------------------------------

QC_PLACES = [
    "Rimouski",
    "Lévis",
    "Drummondville",
    "Saint-Hyacinthe",
    "Granby",
    "Victoriaville",
    "Joliette",
    "Shawinigan",
    "Rivière-du-Loup",
    "Magog",
    "Sorel-Tracy",
    "Alma",
    "Baie-Comeau",
    "Val-d'Or",
    "Thetford Mines",
    "Saint-Georges",
    "Matane",
    "Rouyn-Noranda",
    "Montmagny",
    "La Tuque",
    "Mont-Laurier",
    "Cowansville",
    "Gaspé",
    "Roberval",
    "Sept-Îles",
]
COMPANIES = [
    "Transports Boréal",
    "Camionnage Fleurdelys",
    "Linéaire Express",
    "Trans-Laurentides Fret",
    "Groupe Routier Mauricie",
    "Messagerie Outaouais",
    "Fret Nordet",
    "Colis Rive-Nord",
    "Réseau Fleuve Colis",
    "Messagerie Trois-Rives",
]
COLD_UNITS = [
    ("reefer trailer", "R"),
    ("pharmacy cold room", "CR"),
    ("vaccine fridge", "VF"),
    ("produce cooler", "PC"),
    ("dairy reefer", "DR"),
]
COLD_RANGES = ["2-8 °C", "0-4 °C", "1-5 °C", "-25 to -15 °C"]
BUDGETS = [
    "fleet maintenance budget",
    "depot renovation budget",
    "peak-season staffing budget",
    "yard snow-removal budget",
    "dock equipment budget",
]
LINE_LABELS = [
    "parts",
    "labour",
    "towing",
    "tires",
    "rentals",
    "overtime",
    "contractors",
    "permits",
    "fuel surcharge",
    "freight-in",
    "equipment hire",
    "disposal fees",
]
INVOICE_ITEMS = [
    "linehaul services",
    "dock rental",
    "pallet repairs",
    "cross-dock handling",
    "trailer storage",
    "detention charges",
]

KIND_TEXT: dict[str, dict[str, str]] = {
    "minutes_out": {"suffix": "out of range", "unit": "minutes"},
    "over_budget": {"suffix": "over budget", "unit": "dollars"},
    "pct_delayed": {"suffix": "of parcels delayed", "unit": "percent"},
    "days_overdue": {"suffix": "overdue", "unit": "days"},
}

# --------------------------------------------------------------------------------------------
# Exact arithmetic
# --------------------------------------------------------------------------------------------


def _exact(value: float | int) -> Fraction:
    """A JSON number as an exact fraction (decimals read as written, not as binary floats)."""
    return Fraction(str(value))


def _magnitude(world: dict[str, Any], ignore_units: bool = False) -> Fraction:
    """The magnitude in rubric units. ``ignore_units`` is the unit_conversion naive reader."""
    kind, r = world["kind"], world["readings"]
    if kind == "minutes_out":
        factor = {"min": Fraction(1), "s": Fraction(1, 60), "h": Fraction(60)}
        return sum(
            (
                _exact(e["value"]) * (Fraction(1) if ignore_units else factor[e["unit"]])
                for e in r["excursions"]
            ),
            Fraction(0),
        )
    if kind == "over_budget":
        total = sum(
            (
                _exact(line["value"]) * (1 if ignore_units or line["unit"] == "$" else 1000)
                for line in r["lines"]
            ),
            Fraction(0),
        )
        return total - _exact(r["budget"])
    if kind == "pct_delayed":
        shipped = sum(d["shipped"] for d in r["depots"])
        delayed = sum(d["delayed"] for d in r["depots"])
        return Fraction(100 * delayed, shipped)
    terms = r["terms"] * (7 if r["terms_unit"] == "weeks" and not ignore_units else 1)
    due = date.fromisoformat(r["issued"]) + timedelta(days=terms)
    return Fraction((date.fromisoformat(r["closed"]) - due).days)


def _severity(m: Fraction, thresholds: list[float], boundary: str) -> int:
    """Number of thresholds the magnitude has passed under the boundary convention."""
    ts = [_exact(t) for t in thresholds]
    if boundary == "upper":  # a value on a threshold stays in the lower band
        return sum(m > t for t in ts)
    return sum(m >= t for t in ts)  # "lower": a value on a threshold moves to the higher band


def _level(severity: int, levels: int, reversed_: bool) -> int:
    return levels - 1 - severity if reversed_ else severity


def _gold_level(world: dict[str, Any]) -> int:
    s = _severity(_magnitude(world), world["thresholds"], world["boundary"])
    return _level(s, world["levels"], world["reversed"])


def _fired(world: dict[str, Any], regime: str) -> list[str]:
    """Traps whose naive reader gets the level wrong in this rendering."""
    gold = _gold_level(world)
    m = _magnitude(world)
    levels, rev, ths = world["levels"], world["reversed"], world["thresholds"]
    s = _severity(m, ths, world["boundary"])
    fired: list[str] = []
    other = "lower" if world["boundary"] == "upper" else "upper"
    if _level(_severity(m, ths, other), levels, rev) != gold:
        fired.append("threshold_boundary")
    if s != gold:  # reads the severity rank as the level, assuming level 0 is the best
        fired.append("reversed_rubric")
    if regime == "stress":
        naive = _severity(_magnitude(world, ignore_units=True), ths, world["boundary"])
        if _level(naive, levels, rev) != gold:
            fired.append("unit_conversion")
    return fired


def _has_units(world: dict[str, Any]) -> bool:
    """The readings carry a unit other than the rubric's (the unit_conversion shape)."""
    kind, r = world["kind"], world["readings"]
    if kind == "minutes_out":
        return any(e["unit"] != "min" for e in r["excursions"])
    if kind == "over_budget":
        return any(line["unit"] != "$" for line in r["lines"])
    if kind == "days_overdue":
        return r["terms_unit"] == "weeks"
    return False


def _shapes(world: dict[str, Any], regime: str) -> list[str]:
    """Trap shapes a control carries without the trap firing."""
    m = _magnitude(world)
    unit = Fraction(1, 10) if world["kind"] == "pct_delayed" else Fraction(1)
    out = []
    if any(abs(m - _exact(t)) <= unit for t in world["thresholds"]):
        out.append("threshold_boundary")
    if world["reversed"]:
        out.append("reversed_rubric")
    if regime == "stress" and _has_units(world):
        out.append("unit_conversion")
    return out


# --------------------------------------------------------------------------------------------
# Formatting
# --------------------------------------------------------------------------------------------


def _num(value: Fraction | float | int) -> str:
    """Exact decimal text with no trailing zeros (every generated value terminates)."""
    f = value if isinstance(value, Fraction) else _exact(value)
    if f.denominator == 1:
        return str(f.numerator)
    for places in range(1, 7):
        scaled = f * 10**places
        if scaled.denominator == 1:
            sign = "-" if scaled < 0 else ""
            digits = str(abs(scaled.numerator)).rjust(places + 1, "0")
            return f"{sign}{digits[:-places]}.{digits[-places:]}"
    return f"{float(f):.4f}"


def _money(value: Fraction | float | int) -> str:
    f = value if isinstance(value, Fraction) else _exact(value)
    sign = "-" if f < 0 else ""
    f = abs(f)
    whole = f.numerator // f.denominator
    cents = f - whole
    text = f"{whole:,}"
    if cents:
        text += f"{float(cents):.2f}"[1:]
    return f"{sign}${text}"


def _quantity(kind: str, value: Fraction | float | int) -> str:
    if kind == "over_budget":
        return _money(value)
    if kind == "pct_delayed":
        return f"{_num(value)}%"
    unit = "minutes" if kind == "minutes_out" else "days"
    text = _num(value)
    return f"{text} {unit[:-1] if text == '1' else unit}"


def _band_descriptions(world: dict[str, Any]) -> list[str]:
    """Band text by severity (0 least severe), each stating its own inclusive/exclusive ends."""
    kind, ths = world["kind"], world["thresholds"]
    suffix = KIND_TEXT[kind]["suffix"]

    def q(value: float | int) -> str:
        return _quantity(kind, value)

    def bare(value: float | int) -> str:
        """The lower end of a range: minutes and days carry their unit only on the upper end."""
        return _num(value) if kind in ("minutes_out", "days_overdue") else _quantity(kind, value)

    n = len(ths)
    out = []
    for s in range(n + 1):
        if world["boundary"] == "upper":
            if s == 0:
                text = f"{bare(0)} to {q(ths[0])} {suffix}"
            elif s == n:
                text = f"more than {q(ths[-1])} {suffix}"
            else:
                text = f"more than {bare(ths[s - 1])} up to {q(ths[s])} {suffix}"
        else:
            if s == 0:
                text = f"under {q(ths[0])} {suffix}"
            elif s == n:
                text = f"{q(ths[-1])} or more {suffix}"
            else:
                text = f"{bare(ths[s - 1])} to under {q(ths[s])} {suffix}"
        out.append(text)
    return out


def _criteria(world: dict[str, Any]) -> list[str]:
    bands = _band_descriptions(world)
    return bands[::-1] if world["reversed"] else bands


def _boundary_rule(world: dict[str, Any]) -> str:
    if world["boundary"] == "upper":
        return "Each band includes its upper limit: a value exactly equal to a threshold belongs to the lower band."
    return (
        "Each band includes its lower limit: a value exactly equal to a threshold belongs to the higher band."
    )


def _direction_rule(world: dict[str, Any]) -> str:
    if world["reversed"]:
        return "The rubric lists levels from most severe (level 0) to least severe."
    return "The rubric lists levels from least severe (level 0) to most severe."


def _rubric_name(world: dict[str, Any]) -> str:
    return world["context"]["rubric"]


def _fact_text(world: dict[str, Any]) -> str:
    """The fair regime's one precomputed number, as a sentence."""
    m = _magnitude(world)
    kind = world["kind"]
    ctx = world["context"]
    if kind == "minutes_out":
        return f"Precomputed: total time outside {ctx['range']} is {_quantity(kind, m)}."
    if kind == "over_budget":
        return f"Precomputed: spending is {_money(m)} over the {ctx['budget_name']}."
    if kind == "pct_delayed":
        return f"Precomputed: {_num(m)}% of parcels shipped were delayed."
    if m == 0:
        return "Precomputed: the invoice was paid on its due date (0 days overdue)."
    return f"Precomputed: the invoice was paid {_quantity(kind, m)} after its due date."


def _measure_rule(world: dict[str, Any]) -> str:
    """How the magnitude is defined (both regimes)."""
    kind = world["kind"]
    ctx = world["context"]
    if kind == "minutes_out":
        return f"The score uses the total time outside {ctx['range']}, summed over every excursion listed."
    if kind == "over_budget":
        return "The score uses the amount by which the sum of all spending lines exceeds the budget."
    if kind == "pct_delayed":
        return (
            "The score uses delayed parcels as a percentage of parcels shipped, summed over every depot "
            "listed, not rounded."
        )
    return (
        "The score uses calendar days from the due date (invoice date plus payment terms) to the payment "
        "date; paid on the due date is 0 days overdue."
    )


# --------------------------------------------------------------------------------------------
# Generator
# --------------------------------------------------------------------------------------------


class ScoreLadderGenerator(Generator):
    spec = FamilySpec(
        code="G17",
        name="score_ladder",
        version=1,
        domain="core_skills",
        title="Monotonic magnitude ladders on thresholded rubrics",
        skills=("rubric_scoring", "threshold_comparison", "magnitude"),
        default_count=150,
    )

    def world_rng(self, seed: int, index: int) -> random.Random:
        """One seed per ladder (five consecutive indices), so its worlds share everything but the
        magnitude."""
        return random.Random(f"{self.spec.name}:{seed}:ladder:{index // RUNGS}")

    # ---------------------------------------------------------------- world

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        name = self.spec.name
        ladder_no = index // RUNGS
        rung = balanced_slot(name, index, RUNGS, salt="rung")
        kind = KINDS[balanced_slot(name, ladder_no, len(KINDS), salt="kind")]
        levels = LEVEL_COUNTS[balanced_slot(name, ladder_no, len(LEVEL_COUNTS), salt="levels")]
        reversed_ = balanced_slot(name, ladder_no, 5, salt="reversed") < 2
        boundary = ("upper", "lower")[balanced_slot(name, ladder_no, 2, salt="boundary")]
        mixed = kind != "pct_delayed" and balanced_slot(name, ladder_no, 2, salt="units") == 0

        ladder_id = f"{rng.getrandbits(32):08x}"
        thresholds_u, top_span = self._thresholds(rng, kind, levels)

        # 1. the severities the ladder covers, fixed before any magnitude
        if levels == 5:
            severities = list(range(5))
        elif levels == 10:
            severities = sorted(rng.sample(range(10), RUNGS))
        else:
            twice = rng.randrange(3)
            severities = sorted([0, 1, 2, *[s for s in range(3) if s != twice]])

        # 2. magnitudes (base units) inside each chosen band; some exactly on a threshold
        mags_u = self._magnitudes(rng, severities, thresholds_u, top_span, boundary, kind)

        # 3. shared names and layout, then every rung's raw readings
        context, shape = self._context(rng, kind, levels)
        all_readings = [self._readings(rng, kind, m, shape, mixed) for m in mags_u]

        thresholds: list[float | int] = (
            [_as_number(Fraction(t, 10)) for t in thresholds_u]
            if kind == "pct_delayed"
            else list(thresholds_u)
        )
        return {
            "ladder": ladder_id,
            "rung": rung,
            "kind": kind,
            "levels": levels,
            "thresholds": thresholds,
            "boundary": boundary,
            "reversed": reversed_,
            "readings": all_readings[rung],
            "qid": rng.choice(QIDS),
            "context": context,
            "style": {
                "fair": rng.choice(["prose", "json", "table"]),
                "stress": rng.choice(["json", "log", "table", "email"]),
                "template": rng.randrange(3),
            },
        }

    @staticmethod
    def _thresholds(rng: random.Random, kind: str, levels: int) -> tuple[list[int], int]:
        steps = STEPS[kind]
        if levels == 10:
            steps = steps[:3]
        step = rng.choice(steps)
        mults = sorted(rng.choice(MULTS) for _ in range(levels - 1))
        incs = [step * mult for mult in mults]
        start = step * rng.choice((1, 1, 2))
        out = [start]
        for inc in incs[1:]:
            out.append(out[-1] + inc)
        top_span = max(incs[-1], 4) * 2
        if kind == "pct_delayed":
            top_span = min(top_span, 1000 - out[-1])
        return out, top_span

    @staticmethod
    def _magnitudes(
        rng: random.Random,
        severities: list[int],
        ths: list[int],
        top_span: int,
        boundary: str,
        kind: str,
    ) -> list[int]:
        n = len(ths)
        out: list[int] = []
        for s in sorted(set(severities)):
            count = severities.count(s)
            lo = 0 if s == 0 else ths[s - 1]
            hi = ths[s] if s < n else ths[-1] + top_span
            interior = list(range(lo if s == 0 else lo + 1, hi))
            if s == n:
                interior = list(range(lo + 1, hi + 1))
            # the threshold a value of this band can sit on
            edge = None
            if boundary == "upper" and s < n:
                edge = ths[s]
            elif boundary == "lower" and s > 0:
                edge = ths[s - 1]
            picks: list[int] = []
            if edge is not None and rng.random() < 0.35:
                picks.append(edge)
            if s == 0 and kind != "pct_delayed" and len(picks) < count and rng.random() < 0.08:
                picks.append(0)  # nothing out of range, exactly on budget, paid on the due date
            near_edge = [v for v in interior if edge is not None and abs(v - edge) <= max(1, (hi - lo) // 6)]
            pool = interior[:]
            while len(picks) < count:
                if near_edge and rng.random() < 0.4:
                    v = rng.choice(near_edge)
                else:
                    v = rng.choice(pool) if pool else interior[0]
                if v not in picks:
                    picks.append(v)
                elif len(set(interior) - set(picks)) == 0:
                    raise AssertionError("band too narrow")
            out.extend(picks)
        out.sort()
        assert len(set(out)) == len(out) == RUNGS
        return out

    @staticmethod
    def _context(rng: random.Random, kind: str, levels: int) -> tuple[dict[str, Any], dict[str, Any]]:
        place = rng.choice(QC_PLACES)
        company = rng.choice(COMPANIES)
        if kind == "minutes_out":
            unit, prefix = rng.choice(COLD_UNITS)
            ctx = {
                "company": company,
                "place": place,
                "asset": f"{unit} {prefix}-{rng.randint(100, 989)}",
                "range": rng.choice(COLD_RANGES),
                "date": f"2026-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}",
                "rubric": "cold-chain excursion rubric",
            }
            shape = {"parts": rng.randint(2, 5)}
        elif kind == "over_budget":
            budget_name = rng.choice(BUDGETS)
            ctx = {
                "company": company,
                "place": place,
                "budget_name": budget_name,
                "period": rng.choice(["Q1", "Q2", "Q3", "Q4", "the spring season", "the fall season"]),
                "rubric": "budget overrun rubric",
            }
            shape = {
                "budget": rng.randrange(8000, 90001, 500),
                "labels": rng.sample(LINE_LABELS, rng.randint(3, 7)),
            }
        elif kind == "pct_delayed":
            depots = rng.sample(QC_PLACES, rng.randint(2, 6))
            ctx = {
                "company": company,
                "date": f"2026-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}",
                "rubric": "on-time service rubric",
            }
            shape = {"depots": depots}
        else:
            client = rng.choice([c for c in COMPANIES if c != company])
            ctx = {
                "vendor": company,
                "client": client,
                "invoice": f"INV-{rng.randint(10000, 99999)}",
                "item": rng.choice(INVOICE_ITEMS),
                "rubric": "accounts receivable aging rubric",
            }
            shape = {
                "issued": (date(2026, 1, 5) + timedelta(days=rng.randrange(0, 300))).isoformat(),
                "terms_days": rng.choice([10, 15, 21, 30, 45, 60]),
                "terms_weeks": rng.choice([2, 3, 4, 6, 8]),
            }
        ctx["levels_word"] = {3: "three", 5: "five", 10: "ten"}[levels]
        return ctx, shape

    @staticmethod
    def _split(rng: random.Random, total: int, k: int) -> list[int]:
        """``total`` as ``k`` positive integers (``k`` <= ``total``)."""
        if k <= 1:
            return [total]
        cuts = sorted(rng.sample(range(1, total), k - 1))
        return [b - a for a, b in zip([0, *cuts], [*cuts, total], strict=True)]

    def _readings(
        self, rng: random.Random, kind: str, m: int, shape: dict[str, Any], mixed: bool
    ) -> dict[str, Any]:
        if kind == "minutes_out":
            k = min(shape["parts"], m)
            parts = self._split(rng, m, k) if m else []
            special = rng.randrange(len(parts)) if parts and mixed else -1
            hour = rng.randint(0, 20)
            minute = rng.randint(0, 59)
            excursions = []
            for i, p in enumerate(parts):
                unit, value = "min", _as_number(Fraction(p))
                if i == special or (mixed and rng.random() < 0.25):
                    if p % 15 == 0 and rng.random() < 0.6:
                        unit, value = "h", _as_number(Fraction(p, 60))
                    else:
                        unit, value = "s", p * 60
                minute += rng.randint(20, 160)
                hour, minute = (hour + minute // 60) % 24, minute % 60
                excursions.append({"start": f"{hour:02d}:{minute:02d}", "value": value, "unit": unit})
                minute += p
            return {"excursions": excursions}
        if kind == "over_budget":
            budget = shape["budget"]
            total = budget + m
            labels = shape["labels"]
            k = len(labels)
            # proportions, with the first k-1 lines rounded to hundreds so they can be shown in k$
            weights = [rng.uniform(0.5, 2.0) for _ in range(k)]
            raw = [total * w / sum(weights) for w in weights]
            values = [max(100, round(v / 100) * 100) for v in raw[:-1]]
            values.append(total - sum(values))
            if values[-1] <= 0:
                values = self._split(rng, total, k)
            k_lines = set()
            if mixed:
                eligible = [i for i, v in enumerate(values) if v % 100 == 0]
                if eligible:
                    k_lines = set(rng.sample(eligible, max(1, len(eligible) // 2)))
            lines = []
            for i, (label, v) in enumerate(zip(labels, values, strict=True)):
                if i in k_lines:
                    lines.append({"label": label, "value": _as_number(Fraction(v, 1000)), "unit": "k$"})
                else:
                    lines.append({"label": label, "value": v, "unit": "$"})
            return {"budget": budget, "lines": lines}
        if kind == "pct_delayed":
            depots = shape["depots"]
            m10 = m  # tenths of a percent
            step = 1000 // _gcd(m10, 1000) if m10 else 1
            candidates = [t for t in range(step, 8001, step) if t >= 300 and t >= 40 * len(depots)]
            total = rng.choice(candidates)
            delayed = m10 * total // 1000
            shipped = self._split(rng, total, len(depots))
            # delayed parcels spread in proportion to shipments (never above a depot's shipments)
            late = [delayed * s // total for s in shipped]
            while sum(late) < delayed:
                late[rng.choice([i for i in range(len(depots)) if late[i] < shipped[i]])] += 1
            return {
                "depots": [
                    {"name": d, "shipped": s, "delayed": x}
                    for d, s, x in zip(depots, shipped, late, strict=True)
                ]
            }
        issued = date.fromisoformat(shape["issued"])
        if mixed:
            terms, unit, days = shape["terms_weeks"], "weeks", shape["terms_weeks"] * 7
        else:
            terms, unit, days = shape["terms_days"], "days", shape["terms_days"]
        closed = issued + timedelta(days=days + m)
        return {
            "issued": issued.isoformat(),
            "terms": terms,
            "terms_unit": unit,
            "closed": closed.isoformat(),
        }

    # ---------------------------------------------------------------- gold

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        return {world["qid"]: _gold_level(world)}

    def explain(self, world: dict[str, Any]) -> str | None:
        m = _magnitude(world)
        s = _severity(m, world["thresholds"], world["boundary"])
        gold = _level(s, world["levels"], world["reversed"])
        fired = _fired(world, "stress")
        return (
            f"{world['kind']} magnitude {_num(m)} {KIND_TEXT[world['kind']]['unit']} vs thresholds "
            f"{world['thresholds']} ({world['boundary']} limit inclusive): severity {s} of "
            f"{world['levels'] - 1}{', reversed rubric' if world['reversed'] else ''} -> level {gold}"
            + (f"; stress traps: {', '.join(fired)}" if fired else "; control")
        )

    # ---------------------------------------------------------------- rendering

    def _questions(self, world: dict[str, Any]) -> dict[str, Any]:
        ctx = world["context"]
        kind = world["kind"]
        t = world["style"]["template"]
        if kind == "minutes_out":
            subject = f"the {ctx['asset']} excursion on {ctx['date']}"
        elif kind == "over_budget":
            subject = f"the {ctx['budget_name']} for {ctx['period']}"
        elif kind == "pct_delayed":
            subject = f"the {ctx['company']} network on {ctx['date']}"
        else:
            subject = f"invoice {ctx['invoice']}"
        instructions = [
            f"Using the {_rubric_name(world)}, which level applies to {subject}?",
            f"Score {subject} on the {_rubric_name(world)}.",
            f"Which {_rubric_name(world)} level does {subject} fall in?",
        ][t]
        return {world["qid"]: {"type": "score", "instructions": instructions, "criteria": _criteria(world)}}

    def _policy(self, world: dict[str, Any]) -> list[str]:
        return [_measure_rule(world), _boundary_rule(world), _direction_rule(world)]

    def _rubric_lines(self, world: dict[str, Any]) -> list[str]:
        return [f"level {i}: {text}" for i, text in enumerate(_criteria(world))]

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        if regime == "fair":
            state, fmt = self._render_fair(world)
        else:
            state, fmt = self._render_stress(world)
        traps = _fired(world, regime)
        control = not traps
        tags = [f"ladder:{world['ladder']}", f"rung:{world['rung']}"]
        if control:
            tags += [f"shape:{t}" for t in _shapes(world, regime)]
        difficulty = 1 + (regime == "stress") + (world["levels"] == 10) + min(2, len(traps))
        return Rendered(
            request={"state": state, "questions": self._questions(world)},
            format=fmt,
            difficulty=min(5, difficulty),
            traps=traps,
            control=control,
            tags=tags,
        )

    # fair -----------------------------------------------------------------------------------

    def _header(self, world: dict[str, Any]) -> str:
        ctx = world["context"]
        kind = world["kind"]
        t = world["style"]["template"]
        if kind == "minutes_out":
            return [
                f"{ctx['company']} cold-chain report for the {ctx['asset']} at {ctx['place']}, {ctx['date']}.",
                f"Temperature log review: {ctx['asset']} ({ctx['company']}, {ctx['place']}), {ctx['date']}.",
                f"Quality desk, {ctx['place']}: {ctx['asset']} excursion check for {ctx['date']}.",
            ][t]
        if kind == "over_budget":
            return [
                f"{ctx['company']}, {ctx['place']}: {ctx['budget_name']} review for {ctx['period']}.",
                f"Finance note on the {ctx['place']} {ctx['budget_name']} ({ctx['company']}), {ctx['period']}.",
                f"Budget close-out for {ctx['period']}: {ctx['budget_name']}, {ctx['company']} {ctx['place']}.",
            ][t]
        if kind == "pct_delayed":
            return [
                f"{ctx['company']} service report for {ctx['date']}.",
                f"Daily on-time review, {ctx['company']} network, {ctx['date']}.",
                f"Network performance summary ({ctx['company']}), {ctx['date']}.",
            ][t]
        return [
            f"{ctx['vendor']} receivables: invoice {ctx['invoice']} to {ctx['client']} for {ctx['item']}.",
            f"Collections review of invoice {ctx['invoice']} ({ctx['item']}) billed by {ctx['vendor']} to {ctx['client']}.",
            f"Aging check: {ctx['client']} owes {ctx['vendor']} on invoice {ctx['invoice']} ({ctx['item']}).",
        ][t]

    def _render_fair(self, world: dict[str, Any]) -> tuple[Any, Format]:
        fmt: Format = world["style"]["fair"]
        header = self._header(world)
        fact = _fact_text(world)
        policy = self._policy(world)
        rubric = self._rubric_lines(world)
        if fmt == "json":
            state: dict[str, Any] = {
                "report": header,
                "summary": fact,
                "scoring": {"rules": policy, "rubric": rubric},
            }
            return state, fmt
        if fmt == "table":
            lines = [header, fact, "", *policy, "", "| level | band |", "|---|---|"]
            lines += [f"| {i} | {text} |" for i, text in enumerate(_criteria(world))]
            return "\n".join(lines), fmt
        rubric_text = "; ".join(rubric)
        return " ".join([header, fact, *policy, f"Rubric: {rubric_text}."]), "prose"

    # stress ---------------------------------------------------------------------------------

    def _raw_rows(self, world: dict[str, Any]) -> tuple[list[str], dict[str, Any]]:
        """Raw readings as text lines and as a JSON block (no derived total)."""
        kind, r, ctx = world["kind"], world["readings"], world["context"]
        if kind == "minutes_out":
            unit_word = {"min": "min", "s": "s", "h": "h"}
            lines = [
                f"excursion {i + 1} started {e['start']}, duration {_num(e['value'])} {unit_word[e['unit']]}"
                for i, e in enumerate(r["excursions"])
            ] or ["no excursions logged"]
            block = {
                "allowed_range": ctx["range"],
                "excursions": [
                    {"start": e["start"], f"duration_{e['unit']}": e["value"]} for e in r["excursions"]
                ],
            }
            return lines, block
        if kind == "over_budget":

            def amount(line: dict[str, Any]) -> str:
                if line["unit"] == "k$":
                    return f"${_num(line['value'])}k"
                return _money(line["value"])

            lines = [f"budget: {_money(r['budget'])}"]
            lines += [f"spend, {line['label']}: {amount(line)}" for line in r["lines"]]
            block = {
                "budget_usd": r["budget"],
                "spend": [
                    {
                        "line": line["label"],
                        ("amount_kusd" if line["unit"] == "k$" else "amount_usd"): line["value"],
                    }
                    for line in r["lines"]
                ],
            }
            return lines, block
        if kind == "pct_delayed":
            lines = [
                f"depot {d['name']}: {d['shipped']:,} parcels shipped, {d['delayed']:,} delayed"
                for d in r["depots"]
            ]
            block = {"depots": [dict(d) for d in r["depots"]]}
            return lines, block
        terms = f"{r['terms']} {r['terms_unit']}"
        lines = [
            f"invoice date: {r['issued']}",
            f"payment terms: due {terms} after the invoice date",
            f"payment received: {r['closed']}",
        ]
        block = {
            "invoice_date": r["issued"],
            f"terms_{r['terms_unit']}": r["terms"],
            "paid_on": r["closed"],
        }
        return lines, block

    def _render_stress(self, world: dict[str, Any]) -> tuple[Any, Format]:
        fmt: Format = world["style"]["stress"]
        header = self._header(world)
        policy = self._policy(world)
        rubric = self._rubric_lines(world)
        lines, block = self._raw_rows(world)
        if fmt == "json":
            state: dict[str, Any] = {
                "report": header,
                "readings": block,
                "scoring": {"rules": policy, "rubric": rubric},
            }
            return state, fmt
        if fmt == "log":
            out = [f"# {header}", *(f"# {p}" for p in policy)]
            out += [f"[data] {line}" for line in lines]
            out += [f"# rubric {line}" for line in rubric]
            return "\n".join(out), fmt
        if fmt == "table":
            out = [header, *policy, "", "| reading |", "|---|"]
            out += [f"| {line} |" for line in lines]
            out += ["", "| level | band |", "|---|---|"]
            out += [f"| {i} | {text} |" for i, text in enumerate(_criteria(world))]
            return "\n".join(out), fmt
        greeting = ["Hi team,", "Bonjour,", "Hello all,"][world["style"]["template"]]
        body = [
            f"Subject: {header}",
            "",
            greeting,
            "Raw figures below:",
            *(f"- {line}" for line in lines),
            "",
            "Scoring rules: " + " ".join(policy),
            "Rubric: " + "; ".join(rubric) + ".",
        ]
        return "\n".join(body), "email"


def _gcd(a: int, b: int) -> int:
    while b:
        a, b = b, a % b
    return a


def _as_number(f: Fraction) -> float | int:
    """An exact fraction with a terminating decimal as a JSON number (int when whole)."""
    return f.numerator if f.denominator == 1 else float(_num(f))


GENERATOR = ScoreLadderGenerator()
