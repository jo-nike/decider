"""G23 `probability`: Bayes and base rates, comparing rates, percent versus points, expected value.

Each world is one of four kinds:

- ``bayes``: a screen (scanner, filter, alarm) with a base rate, a sensitivity and a false-positive
  rate. Either a noul asks whether the posterior (the chance a flagged item really has the
  condition) clears a threshold, or a choice asks at which of 2-3 sites the posterior is highest.
- ``rates``: 2-4 groups with event counts out of totals; a choice asks for the highest or lowest
  rate and/or a noul compares two groups.
- ``points``: a percentage moved from one value to another; 1-2 nouls ask whether it rose (or fell)
  by more than (or at least) a threshold in percentage points or in percent (relative).
- ``ev``: 2-3 options with probabilistic payoffs or costs; a choice asks for the best expected
  value and/or a noul compares two options.

All gold arithmetic is exact (``fractions.Fraction``). Labels are fixed first with
:func:`balanced_slot` (noul truth per question id, choice gold rank per question id), then the
scenario is drawn to match. Traps are measured, not assumed: each question runs the naive reader
its trap describes and the trap is recorded only when that reader gets the answer wrong. The full
specification is ``specs/families/probability.md``.
"""

from __future__ import annotations

import math
import random
from fractions import Fraction
from typing import Any

from s1bench.gens.base import FamilySpec, Generator, Rendered, balanced_slot
from s1bench.schema import Answer, Format, Regime

TRAPS = ("base_rate_neglect", "relative_vs_absolute", "percent_vs_points", "headline_payoff")
KIND_TRAP = {
    "bayes": "base_rate_neglect",
    "rates": "relative_vs_absolute",
    "points": "percent_vs_points",
    "ev": "headline_payoff",
}
KINDS = ("bayes", "rates", "points", "ev")
BP = 10_000  # basis points per unit probability

# --------------------------------------------------------------------------------------------
# Vocabulary (render only; solve never reads it)
# --------------------------------------------------------------------------------------------

NETWORKS = [
    "Colis Rive-Nord",
    "Réseau Fleuve Colis",
    "Messagerie Trois-Rives",
    "Colipont",
    "Fret Urbain MTL",
    "Logistique Haute-Côte",
    "Distribution Bas-Saint-Laurent",
]
SITES = [
    ("mirabel", "Mirabel"),
    ("laval", "Laval-Ouest"),
    ("brossard", "Brossard Sud"),
    ("levis", "Lévis"),
    ("gatineau", "Gatineau"),
    ("sherbrooke", "Sherbrooke"),
    ("rimouski", "Rimouski"),
    ("saguenay", "Saguenay"),
    ("drummond", "Drummondville"),
    ("joliette", "Joliette"),
    ("granby", "Granby"),
    ("victo", "Victoriaville"),
    ("terrebonne", "Terrebonne Nord"),
    ("chambly", "Chambly"),
]
CARRIERS = [
    ("boreal", "Transports Boréal"),
    ("fleurdelys", "Camionnage Fleurdelys"),
    ("lineaire", "Linéaire Express"),
    ("nordet", "Fret Nordet"),
    ("mauricie", "Groupe Routier Mauricie"),
    ("outaouais", "Messagerie Outaouais"),
    ("caprouge", "Remorquage Cap-Rouge"),
    ("gaspesie", "Fret Gaspésie"),
    ("bellechasse", "Transport Bellechasse"),
    ("kamouraska", "Camions Kamouraska"),
]
CLIENTS = [
    ("belleanse", "Fromagerie Belle-Anse"),
    ("hautrichelieu", "Meubles Haut-Richelieu"),
    ("pommeraie", "Cidrerie La Pommeraie"),
    ("erabliere", "Érablière Saint-Ours"),
    ("quincaille", "Quincaillerie Lavaltrie"),
    ("atelier", "Atelier Vélo Chicoutimi"),
    ("boulangerie", "Boulangerie Port-Joli"),
    ("pharma", "Pharmacie Val-David"),
    ("librairie", "Librairie du Plateau"),
    ("serres", "Serres Saint-Jean"),
]
LETTER_SETS = ("ABCD", "PQRS", "KLMN", "WXYZ")
PERIODS = [
    ("last quarter", "this quarter"),
    ("in March", "in April"),
    ("in 2025", "in 2026"),
    ("before the new routing software", "after the new routing software"),
    ("in the autumn peak", "in the winter season"),
    ("in week 14", "in week 22"),
]

BAYES_THEMES: list[dict[str, str]] = [
    {
        "unit": "parcel",
        "units": "parcels",
        "bad_sg": "is fraudulent",
        "bad_pl": "are fraudulent",
        "bad_noun": "fraudulent parcels",
        "good_noun": "legitimate parcels",
        "test": "the declared-value screening model",
        "good": "legitimate",
        "act": "manual review",
        "act_clause": "a flagged parcel goes to manual review",
    },
    {
        "unit": "shipment",
        "units": "shipments",
        "bad_sg": "carries undeclared lithium batteries",
        "bad_pl": "carry undeclared lithium batteries",
        "bad_noun": "shipments with undeclared batteries",
        "good_noun": "compliant shipments",
        "test": "the cross-dock X-ray scanner",
        "good": "compliant",
        "act": "hazmat inspection",
        "act_clause": "a flagged shipment goes to hazmat inspection",
    },
    {
        "unit": "reefer trailer",
        "units": "reefer trailers",
        "bad_sg": "has a failing compressor",
        "bad_pl": "have a failing compressor",
        "bad_noun": "trailers with a failing compressor",
        "good_noun": "healthy trailers",
        "test": "the temperature-drift alarm",
        "good": "healthy",
        "act": "removal from service",
        "act_clause": "a flagged trailer is pulled from service",
    },
    {
        "unit": "supplier invoice",
        "units": "supplier invoices",
        "bad_sg": "is a duplicate",
        "bad_pl": "are duplicates",
        "bad_noun": "duplicate invoices",
        "good_noun": "original invoices",
        "test": "the accounts-payable duplicate checker",
        "good": "original",
        "act": "a payment hold",
        "act_clause": "a flagged invoice is put on payment hold",
    },
    {
        "unit": "delivery address",
        "units": "delivery addresses",
        "bad_sg": "is undeliverable",
        "bad_pl": "are undeliverable",
        "bad_noun": "undeliverable addresses",
        "good_noun": "valid addresses",
        "test": "the address validator",
        "good": "valid",
        "act": "a customer call",
        "act_clause": "a flagged address triggers a customer call",
    },
    {
        "unit": "forklift battery",
        "units": "forklift batteries",
        "bad_sg": "is near end of life",
        "bad_pl": "are near end of life",
        "bad_noun": "worn-out batteries",
        "good_noun": "healthy batteries",
        "test": "the overnight battery diagnostic",
        "good": "healthy",
        "act": "replacement",
        "act_clause": "a flagged battery is replaced",
    },
    {
        "unit": "dispatch-inbox email",
        "units": "dispatch-inbox emails",
        "bad_sg": "is phishing",
        "bad_pl": "are phishing",
        "bad_noun": "phishing emails",
        "good_noun": "genuine emails",
        "test": "the mail filter",
        "good": "genuine",
        "act": "quarantine",
        "act_clause": "a flagged email is quarantined",
    },
    {
        "unit": "conveyor bearing",
        "units": "conveyor bearings",
        "bad_sg": "is about to fail",
        "bad_pl": "are about to fail",
        "bad_noun": "failing bearings",
        "good_noun": "sound bearings",
        "test": "the vibration sensor",
        "good": "sound",
        "act": "a work order",
        "act_clause": "a flagged bearing gets a maintenance work order",
    },
]

RATE_THEMES: list[dict[str, str]] = [
    {"events": "damaged parcels", "total": "parcels handled", "rate": "damage rate"},
    {"events": "late deliveries", "total": "deliveries", "rate": "late-delivery rate"},
    {"events": "mis-sorted parcels", "total": "parcels sorted", "rate": "mis-sort rate"},
    {"events": "customer complaints", "total": "orders delivered", "rate": "complaint rate"},
    {"events": "failed first attempts", "total": "delivery attempts", "rate": "first-attempt failure rate"},
    {"events": "returns", "total": "orders shipped", "rate": "return rate"},
    {"events": "lost-scan events", "total": "parcels scanned", "rate": "lost-scan rate"},
]

RATE_PERIODS = ["in September", "over the last four weeks", "in the third quarter", "during peak season"]

POINT_THEMES = [
    "on-time delivery rate",
    "first-attempt delivery rate",
    "share of parcels scanned at the door",
    "share of drivers using the new handheld app",
    "share of returns processed within 48 hours",
    "share of linehauls loaded above 90% of capacity",
    "share of customers choosing evening delivery",
    "share of pallets arriving shrink-wrapped",
]

EV_THEMES: list[dict[str, str]] = [
    {
        "frame": "cost",
        "context": "booking a linehaul to {place} for next Tuesday",
        "pool": "carriers",
        "what": "quote",
    },
    {
        "frame": "cost",
        "context": "choosing a repair contract for the {place} sorter",
        "pool": "carriers",
        "what": "contract",
    },
    {
        "frame": "cost",
        "context": "covering a holiday surge at the {place} depot",
        "pool": "carriers",
        "what": "offer",
    },
    {
        "frame": "gain",
        "context": "deciding which seasonal client to take on at the {place} depot",
        "pool": "clients",
        "what": "contract",
    },
    {
        "frame": "gain",
        "context": "choosing a holiday promotion partner for the {place} counter",
        "pool": "clients",
        "what": "deal",
    },
]

BAYES_THRESHOLDS: list[tuple[int, bool]] = [
    (5000, True),  # "more likely than not"
    (5000, True),
    (5000, True),
    (1000, False),
    (2000, False),
    (2500, False),
    (3000, True),
    (4000, False),
    (5000, False),
    (7500, False),
]
SENS = [6000, 7000, 7500, 8000, 8500, 9000, 9200, 9500, 9800, 9900, 9950, 9990]
FPRS = [10, 20, 50, 100, 150, 200, 300, 500, 800, 1000, 1500]
BASES = [
    5,
    10,
    20,
    25,
    50,
    80,
    100,
    150,
    200,
    250,
    300,
    400,
    500,
    750,
    1000,
    1500,
    2000,
    2500,
    3000,
    4000,
    5000,
]
TOTALS = [
    200,
    250,
    400,
    500,
    625,
    800,
    1000,
    1250,
    1600,
    2000,
    2500,
    3200,
    4000,
    5000,
    6250,
    8000,
    10000,
    12500,
]

# --------------------------------------------------------------------------------------------
# Exact arithmetic
# --------------------------------------------------------------------------------------------


def posterior(screen: dict[str, Any]) -> Fraction:
    b = Fraction(screen["base_bp"], BP)
    s = Fraction(screen["sens_bp"], BP)
    f = Fraction(screen["fpr_bp"], BP)
    return (b * s) / (b * s + (1 - b) * f)


def rate(group: dict[str, Any]) -> Fraction:
    return Fraction(group["events"], group["total"])


def expected(option: dict[str, Any]) -> Fraction:
    return sum((Fraction(o["p_bp"], BP) * o["value"] for o in option["outcomes"]), Fraction(0))


def point_values(world: dict[str, Any]) -> dict[str, Fraction]:
    """Signed change in hundredths: of a percentage point ("pp") and of a percent ("pct")."""
    delta = world["to_bp"] - world["from_bp"]
    return {"pp": Fraction(delta), "pct": Fraction(delta * BP, world["from_bp"])}


def _passes(value: Fraction, threshold: Fraction, inclusive: bool) -> bool:
    return value >= threshold if inclusive else value > threshold


def _pick(keys_values: list[tuple[str, Fraction]], best: str) -> str:
    """Key with the max (best="max") or min value; ties go to the key that sorts first."""
    sign = -1 if best == "max" else 1
    return min(keys_values, key=lambda kv: (sign * kv[1], kv[0]))[0]


def _point_magnitude(world: dict[str, Any], q: dict[str, Any], measure: str) -> Fraction:
    v = point_values(world)[measure]
    return v if q["direction"] == "up" else -v


# --------------------------------------------------------------------------------------------
# Gold
# --------------------------------------------------------------------------------------------


def solve_question(world: dict[str, Any], q: dict[str, Any]) -> Answer:
    kind = world["kind"]
    if kind == "bayes":
        if q["type"] == "noul":
            return _passes(posterior(world["screens"][0]), Fraction(q["threshold_bp"], BP), not q["strict"])
        return _pick([(s["key"], posterior(s)) for s in world["screens"]], "max")
    if kind == "rates":
        groups = {g["key"]: g for g in world["groups"]}
        if q["type"] == "noul":
            return rate(groups[q["a"]]) > rate(groups[q["b"]])
        return _pick(
            [(g["key"], rate(g)) for g in world["groups"]], "max" if q["goal"] == "highest" else "min"
        )
    if kind == "points":
        return _passes(
            _point_magnitude(world, q, q["measure"]), Fraction(q["threshold_x100"]), q["inclusive"]
        )
    options = {o["key"]: o for o in world["options"]}
    if q["type"] == "noul":
        ea, eb = expected(options[q["a"]]), expected(options[q["b"]])
        return ea > eb if world["frame"] == "gain" else ea < eb
    return _pick(
        [(o["key"], expected(o)) for o in world["options"]], "max" if world["frame"] == "gain" else "min"
    )


def naive_answer(world: dict[str, Any], q: dict[str, Any]) -> Answer | None:
    """The answer of the naive reader this kind's trap describes (None: no naive reading)."""
    kind = world["kind"]
    if kind == "bayes":
        if q["type"] == "noul":
            s = world["screens"][0]
            return _passes(Fraction(s["sens_bp"], BP), Fraction(q["threshold_bp"], BP), not q["strict"])
        return _unique_pick(
            [(s["key"], Fraction(s["sens_bp"]) - Fraction(s["fpr_bp"], BP)) for s in world["screens"]]
        )
    if kind == "rates":
        groups = {g["key"]: g for g in world["groups"]}
        if q["type"] == "noul":
            return groups[q["a"]]["events"] > groups[q["b"]]["events"]
        sign = 1 if q["goal"] == "highest" else -1
        return _unique_pick([(g["key"], Fraction(sign * g["events"])) for g in world["groups"]])
    if kind == "points":
        other = "pct" if q["measure"] == "pp" else "pp"
        return _passes(_point_magnitude(world, q, other), Fraction(q["threshold_x100"]), q["inclusive"])
    gain = world["frame"] == "gain"

    def headline(option: dict[str, Any]) -> Fraction:
        values = [o["value"] for o in option["outcomes"]]
        return Fraction(max(values) if gain else -min(values))

    if q["type"] == "noul":
        options = {o["key"]: o for o in world["options"]}
        ha, hb = headline(options[q["a"]]), headline(options[q["b"]])
        return None if ha == hb else ha > hb
    return _unique_pick([(o["key"], headline(o)) for o in world["options"]])


def _unique_pick(keys_values: list[tuple[str, Fraction]]) -> str | None:
    top = max(v for _, v in keys_values)
    winners = [k for k, v in keys_values if v == top]
    return winners[0] if len(winners) == 1 else None


def fired_traps(world: dict[str, Any]) -> list[str]:
    fired = False
    for q in world["questions"]:
        naive = naive_answer(world, q)
        if naive is not None and naive != solve_question(world, q):
            fired = True
    return [KIND_TRAP[world["kind"]]] if fired else []


def _close(world: dict[str, Any]) -> bool:
    """A near-miss world: the deciding comparison is within a small relative margin."""
    kind = world["kind"]
    for q in world["questions"]:
        if kind == "bayes" and q["type"] == "noul":
            p, t = posterior(world["screens"][0]), Fraction(q["threshold_bp"], BP)
            if abs(p - t) <= t / 5:
                return True
        elif kind == "points":
            v = _point_magnitude(world, q, q["measure"])
            if abs(v - q["threshold_x100"]) <= 100:
                return True
        elif q["type"] == "choice" or kind in ("rates", "ev"):
            if kind == "bayes":
                vals = sorted(posterior(s) for s in world["screens"])
            elif kind == "rates":
                vals = sorted(rate(g) for g in world["groups"])
            else:
                vals = sorted(expected(o) for o in world["options"])
            top, second = vals[-1], vals[-2]
            low, second_low = vals[0], vals[1]
            if (top and (top - second) <= top / 8) or (second_low and (second_low - low) <= second_low / 8):
                return True
    return False


# --------------------------------------------------------------------------------------------
# Formatting
# --------------------------------------------------------------------------------------------


def dec(x: Fraction | int, max_places: int = 8) -> str:
    """Exact decimal with thousands separators; terminating fractions only (else rounded)."""
    x = Fraction(x)
    sign = "-" if x < 0 else ""
    x = abs(x)
    places = 0
    while (x * 10**places).denominator != 1 and places < max_places:
        places += 1
    scaled = round(x * 10**places)
    whole, frac = divmod(scaled, 10**places)
    text = f"{whole:,}"
    if places:
        digits = f"{frac:0{places}d}".rstrip("0")
        if digits:
            text += "." + digits
    return sign + text


def pct_bp(bp: int) -> str:
    return dec(Fraction(bp, 100)) + "%"


def pct_frac(x: Fraction) -> str:
    """A probability as a percentage, exact when terminating, else to two decimals with "about"."""
    y = x * 100
    exact = dec(y)
    if Fraction(exact.replace(",", "")) == y:
        return exact + "%"
    return f"about {float(y):.2f}%"


def money(x: Fraction | int) -> str:
    x = Fraction(x)
    cents = round(x * 100)
    if x * 100 != cents:
        raise ValueError(f"not a whole number of cents: {x}")
    whole, rest = divmod(abs(cents), 100)
    return f"{'-' if cents < 0 else ''}${whole:,}.{rest:02d}"


def money_short(value: int) -> str:
    return f"${value:,}"


def x100(value: int) -> str:
    return dec(Fraction(value, 100))


# --------------------------------------------------------------------------------------------
# Generator
# --------------------------------------------------------------------------------------------


class ProbabilityGenerator(Generator):
    spec = FamilySpec(
        code="G23",
        name="probability",
        version=1,
        domain="reasoning",
        title="Bayes, base rates, percent versus points and expected value",
        skills=("probability", "arithmetic"),
        default_count=150,
    )

    # ---------------------------------------------------------------- world

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        name = self.spec.name
        kind = KINDS[balanced_slot(name, index, 4, salt="kind")]
        want_trap = balanced_slot(name, index, 5, salt="bait") < 3
        mode = balanced_slot(name, index, 6, salt=f"mode_{kind}")
        slots = {
            "truth_a": balanced_slot(name, index, 2, salt="truth_a") == 0,
            "truth_b": balanced_slot(name, index, 2, salt="truth_b") == 0,
            "pos": balanced_slot(name, index, 12, salt="pos"),
            "k": balanced_slot(name, index, 6, salt=f"k_{kind}"),
            "close": balanced_slot(name, index, 3, salt="close") == 0,
        }
        builder = {
            "bayes": self._bayes,
            "rates": self._rates,
            "points": self._points,
            "ev": self._ev,
        }[kind]
        world = builder(rng, mode, slots, want_trap)
        world["network"] = rng.choice(NETWORKS)
        world["q_style"] = rng.randrange(3)
        return world

    # bayes ------------------------------------------------------------------------------------

    def _bayes(self, rng: random.Random, mode: int, slots: dict[str, Any], want: bool) -> dict[str, Any]:
        theme = rng.randrange(len(BAYES_THEMES))
        if mode < 4:  # threshold noul
            truth = slots["truth_a"]
            screen, threshold, strict = self._bayes_threshold(rng, truth, slots["close"], want)
            site = rng.choice(SITES)
            screen.update({"key": site[0], "name": site[1]})
            return {
                "kind": "bayes",
                "theme": theme,
                "population": _population(screen["base_bp"], rng),
                "screens": [screen],
                "questions": [{"id": "odds", "type": "noul", "threshold_bp": threshold, "strict": strict}],
            }
        k = 2 + slots["k"] % 2
        rank = slots["pos"] % k
        screens: list[dict[str, Any]] = []
        for _attempt in range(300):
            screens = [
                {"base_bp": rng.choice(BASES[:16]), "sens_bp": rng.choice(SENS), "fpr_bp": rng.choice(FPRS)}
                for _ in range(k)
            ]
            posts = [posterior(s) for s in screens]
            naive_scores = [Fraction(s["sens_bp"]) - Fraction(s["fpr_bp"], BP) for s in screens]
            if len(set(posts)) < k or len(set(naive_scores)) < k:
                continue
            gold_i = posts.index(max(posts))
            trap = naive_scores.index(max(naive_scores)) != gold_i
            if trap == want:
                break
        posts = [posterior(s) for s in screens]
        gold_i = posts.index(max(posts))
        pairs = _assign(rng, _key_pool(rng, SITES), k, gold_i, rank)
        for s, (key, label) in zip(screens, pairs, strict=True):
            s.update({"key": key, "name": label})
        population = max(_population(s["base_bp"], rng) for s in screens)
        return {
            "kind": "bayes",
            "theme": theme,
            "population": population,
            "screens": screens,
            "questions": [{"id": "site", "type": "choice"}],
        }

    def _bayes_threshold(
        self, rng: random.Random, truth: bool, close: bool, want: bool
    ) -> tuple[dict[str, Any], int, bool]:
        best: tuple[dict[str, Any], int, bool] | None = None
        for _attempt in range(400):
            threshold, strict = rng.choice(BAYES_THRESHOLDS)
            t = Fraction(threshold, BP)
            naive_target = (not truth) if want else truth  # the naive reader compares sensitivity
            sens_pool = [s for s in SENS if _passes(Fraction(s, BP), t, not strict) == naive_target]
            if not sens_pool:
                continue
            sens = rng.choice(sens_pool)
            fpr = rng.choice(FPRS)
            candidates = []
            for b in BASES:
                screen = {"base_bp": b, "sens_bp": sens, "fpr_bp": fpr}
                if _passes(posterior(screen), t, not strict) == truth:
                    candidates.append(b)
            if not candidates:
                continue
            s, f = Fraction(sens, BP), Fraction(fpr, BP)
            b_star = t * f / (s * (1 - t) + t * f)
            candidates.sort(key=lambda b: abs(math.log(Fraction(b, BP) / b_star)))
            b = candidates[0] if close else rng.choice(candidates[:5])
            screen = {"base_bp": b, "sens_bp": sens, "fpr_bp": fpr}
            result = (screen, threshold, strict)
            naive = _passes(Fraction(sens, BP), t, not strict)
            if (naive != truth) == want:
                return result
            best = best or result
        assert best is not None
        return best

    # rates ------------------------------------------------------------------------------------

    def _rates(self, rng: random.Random, mode: int, slots: dict[str, Any], want: bool) -> dict[str, Any]:
        theme = rng.randrange(len(RATE_THEMES))
        ask_choice = mode != 0  # modes 1-5 ask the choice; 0 the noul only
        ask_noul = mode in (0, 2, 4)
        k = (2 + slots["k"] % 3) if ask_choice else 2 + slots["k"] % 2
        goal = rng.choice(["highest", "lowest"])
        sign = 1 if goal == "highest" else -1
        groups: list[dict[str, Any]] = []
        for _attempt in range(400):
            groups = []
            for _ in range(k):
                total = rng.choice(TOTALS)
                r = rng.uniform(0.002, 0.12)
                groups.append({"events": max(1, round(total * r)), "total": total})
            rates = [rate(g) for g in groups]
            counts = [g["events"] for g in groups]
            if len(set(rates)) < k or len(set(counts)) < k:
                continue
            gold_i = rates.index(max(rates) if sign > 0 else min(rates))
            naive_i = counts.index(max(counts) if sign > 0 else min(counts))
            if (gold_i != naive_i) == want:
                break
        rates = [rate(g) for g in groups]
        gold_i = rates.index(max(rates) if sign > 0 else min(rates))
        rank = slots["pos"] % k
        group_kind = rng.choice(["depot", "carrier"])
        pool = _key_pool(rng, SITES if group_kind == "depot" else CARRIERS)
        for g, (key, label) in zip(groups, _assign(rng, pool, k, gold_i, rank), strict=True):
            g.update({"key": key, "name": label})
        questions: list[dict[str, Any]] = []
        if ask_choice:
            questions.append({"id": "rate", "type": "choice", "goal": goal})
        if ask_noul:
            truth = slots["truth_a"]
            pairs = [(a, b) for a in groups for b in groups if a is not b and (rate(a) > rate(b)) == truth]
            preferred = [p for p in pairs if ((p[0]["events"] > p[1]["events"]) != truth) == want]
            a, b = rng.choice(preferred or pairs)
            questions.append({"id": "compare", "type": "noul", "a": a["key"], "b": b["key"]})
        rng.shuffle(questions)
        return {
            "kind": "rates",
            "theme": theme,
            "group_kind": group_kind,
            "period": rng.randrange(len(RATE_PERIODS)),
            "groups": groups,
            "questions": questions,
        }

    # points -----------------------------------------------------------------------------------

    def _points(self, rng: random.Random, mode: int, slots: dict[str, Any], want: bool) -> dict[str, Any]:
        n_q = 2 if mode < 3 else 1
        measures = ["pp", "pct"]
        rng.shuffle(measures)
        measures = measures[:n_q]
        truths = [slots["truth_a"], slots["truth_b"]][:n_q]
        boundary = slots["close"] and rng.random() < 0.5
        for _attempt in range(400):
            from_bp = rng.randrange(4, 91) * 100 + (50 if rng.random() < 0.25 else 0)
            delta = rng.randrange(1, 51) * 50 * rng.choice([1, -1])
            to_bp = from_bp + delta
            if not 100 <= to_bp <= 9900 or (delta * BP) % from_bp:
                continue
            world = {"kind": "points", "from_bp": from_bp, "to_bp": to_bp}
            questions = []
            ok = True
            for i, (measure, truth) in enumerate(zip(measures, truths, strict=True)):
                q = self._point_threshold(
                    rng, world, measure, truth, want and i == 0, slots["close"], boundary and i == 0
                )
                if q is None:
                    ok = False
                    break
                q["id"] = ("shift", "growth")[i]
                questions.append(q)
            if ok:
                world["questions"] = questions
                world["metric"] = rng.randrange(len(POINT_THEMES))
                world["periods"] = rng.randrange(len(PERIODS))
                world["site"] = rng.choice(SITES)[1]
                return world
        raise AssertionError("points: no world found")

    def _point_threshold(
        self,
        rng: random.Random,
        world: dict[str, Any],
        measure: str,
        truth: bool,
        want: bool,
        close: bool,
        boundary: bool,
    ) -> dict[str, Any] | None:
        direction = "up" if world["to_bp"] > world["from_bp"] else "down"
        value = abs(point_values(world)[measure])
        q: dict[str, Any] = {"type": "noul", "measure": measure, "direction": direction}
        if boundary and value.denominator == 1:
            q.update({"threshold_x100": int(value), "inclusive": truth})
            return q
        inclusive = rng.random() < 0.35
        candidates = []
        for thr in range(50, 20001, 50):
            if thr % 100 and rng.random() < 0.5:
                continue
            if thr == value:
                continue
            q2 = dict(q, threshold_x100=thr, inclusive=inclusive)
            if solve_question(world, q2) != truth:
                continue
            trap = naive_answer(world, q2) != truth
            candidates.append((trap == want, abs(thr - value), thr))
        if not candidates:
            return None
        matching = [c for c in candidates if c[0]] or candidates
        matching.sort(key=lambda c: c[1])
        _, _, thr = matching[0] if close else rng.choice(matching[:4])
        q.update({"threshold_x100": thr, "inclusive": inclusive})
        return q

    # ev ---------------------------------------------------------------------------------------

    def _ev(self, rng: random.Random, mode: int, slots: dict[str, Any], want: bool) -> dict[str, Any]:
        theme = rng.randrange(len(EV_THEMES))
        frame = EV_THEMES[theme]["frame"]
        ask_choice = mode != 0
        ask_noul = mode in (0, 2, 4)
        k = 2 + slots["k"] % 2
        options: list[dict[str, Any]] = []
        for _attempt in range(400):
            options = [self._ev_option(rng, frame, i == 0) for i in range(k)]
            evs = [expected(o) for o in options]
            if len(set(evs)) < k:
                continue
            gold_i = evs.index(max(evs) if frame == "gain" else min(evs))
            heads = [
                max(x["value"] for x in o["outcomes"])
                if frame == "gain"
                else -min(x["value"] for x in o["outcomes"])
                for o in options
            ]
            if heads.count(max(heads)) > 1:
                continue
            if (heads.index(max(heads)) != gold_i) == want:
                break
        evs = [expected(o) for o in options]
        gold_i = evs.index(max(evs) if frame == "gain" else min(evs))
        rank = slots["pos"] % k
        pool = _key_pool(rng, CARRIERS if EV_THEMES[theme]["pool"] == "carriers" else CLIENTS)
        for o, (key, label) in zip(options, _assign(rng, pool, k, gold_i, rank), strict=True):
            o.update({"key": key, "name": label})
        questions: list[dict[str, Any]] = []
        if ask_choice:
            questions.append({"id": "pick", "type": "choice"})
        if ask_noul:
            truth = slots["truth_a"]

            def better(a: dict[str, Any], b: dict[str, Any]) -> bool:
                return expected(a) > expected(b) if frame == "gain" else expected(a) < expected(b)

            pairs = [(a, b) for a in options for b in options if a is not b and better(a, b) == truth]
            preferred = []
            for a, b in pairs:
                naive = naive_answer(
                    {"kind": "ev", "frame": frame, "options": options},
                    {"type": "noul", "a": a["key"], "b": b["key"]},
                )
                if (naive is not None and naive != truth) == want:
                    preferred.append((a, b))
            a, b = rng.choice(preferred or pairs)
            questions.append({"id": "edge", "type": "noul", "a": a["key"], "b": b["key"]})
        rng.shuffle(questions)
        return {
            "kind": "ev",
            "theme": theme,
            "place": rng.choice(SITES)[1],
            "frame": frame,
            "options": options,
            "questions": questions,
        }

    @staticmethod
    def _ev_option(rng: random.Random, frame: str, certain_ok: bool) -> dict[str, Any]:
        lo, hi = (400, 4000) if frame == "cost" else (1500, 20000)
        n_out = rng.choice([1, 2, 2, 3]) if certain_ok else rng.choice([2, 2, 3])
        if n_out == 1:
            return {"outcomes": [{"p_bp": BP, "value": rng.randrange(lo, hi, 10)}]}
        cuts = sorted(rng.sample(range(1, 20), n_out - 1))
        probs = [b - a for a, b in zip([0, *cuts], [*cuts, 20], strict=True)]
        values = sorted(rng.sample(range(lo // 10, hi // 10), n_out))
        if frame == "gain" and rng.random() < 0.3:
            values[0] = 0  # the deal can fall through
        return {
            "outcomes": [
                {"p_bp": p * 500, "value": v * 10 if v else 0} for p, v in zip(probs, values, strict=True)
            ]
        }

    # ---------------------------------------------------------------- gold

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        return {q["id"]: solve_question(world, q) for q in world["questions"]}

    def explain(self, world: dict[str, Any]) -> str | None:
        kind = world["kind"]
        gold = self.solve(world)
        parts: list[str] = []
        if kind == "bayes":
            for s in world["screens"]:
                parts.append(f"{s['key']} posterior {float(posterior(s)):.4f}")
            q = world["questions"][0]
            if q["type"] == "noul":
                parts.append(f"threshold {'>' if q['strict'] else '>='} {pct_bp(q['threshold_bp'])}")
        elif kind == "rates":
            parts += [
                f"{g['key']} {g['events']}/{g['total']}={float(rate(g)) * 100:.3f}%" for g in world["groups"]
            ]
        elif kind == "points":
            v = point_values(world)
            parts.append(
                f"{pct_bp(world['from_bp'])}->{pct_bp(world['to_bp'])}: {x100(int(v['pp']))} pp, {dec(v['pct'] / 100)}%"
            )
            for q in world["questions"]:
                parts.append(
                    f"{q['id']} {q['measure']} {'>=' if q['inclusive'] else '>'} {x100(q['threshold_x100'])}"
                )
        else:
            parts += [f"{o['key']} EV {money(expected(o))}" for o in world["options"]]
        traps = fired_traps(world)
        tail = f"trap {traps[0]}" if traps else "control"
        return f"{kind}: {'; '.join(parts)}; gold {gold}; {tail}"

    # ---------------------------------------------------------------- rendering

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        kind = world["kind"]
        state, fmt = {
            "bayes": self._render_bayes,
            "rates": self._render_rates,
            "points": self._render_points,
            "ev": self._render_ev,
        }[kind](world, regime, rng)
        traps = fired_traps(world)
        difficulty = 1 + (regime == "stress") + _close(world) + min(2, 2 * len(traps))
        return Rendered(
            request={"state": state, "questions": self._questions(world)},
            format=fmt,
            difficulty=min(5, difficulty),
            traps=traps,
            control=not traps,
            tags=[] if traps else [f"shape:{KIND_TRAP[kind]}"],
            skills=[
                {
                    "bayes": "bayes_rule",
                    "rates": "rate_comparison",
                    "points": "percent_vs_points",
                    "ev": "expected_value",
                }[kind]
            ],
        )

    # questions ---------------------------------------------------------------------------------

    def _questions(self, world: dict[str, Any]) -> dict[str, Any]:
        kind = world["kind"]
        style = world["q_style"]
        out: dict[str, Any] = {}
        for q in world["questions"]:
            if kind == "bayes":
                out[q["id"]] = self._q_bayes(world, q, style)
            elif kind == "rates":
                out[q["id"]] = self._q_rates(world, q, style)
            elif kind == "points":
                out[q["id"]] = self._q_points(world, q, style)
            else:
                out[q["id"]] = self._q_ev(world, q, style)
        return out

    def _q_bayes(self, world: dict[str, Any], q: dict[str, Any], style: int) -> dict[str, Any]:
        th = BAYES_THEMES[world["theme"]]
        if q["type"] == "noul":
            if q["threshold_bp"] == 5000 and q["strict"]:
                text = [
                    f"Is it more likely than not that a flagged {th['unit']} {th['bad_sg']}?",
                    f"Given that a {th['unit']} is flagged, is it more likely than not that it {th['bad_sg']}?",
                    f"For a {th['unit']} that {th['test']} flags, is the chance it {th['bad_sg']} above 50%?",
                ][style]
            else:
                text = [
                    f"Does a flagged {th['unit']} meet the threshold for {th['act']} set in the policy?",
                    f"Under the stated policy, does a flagged {th['unit']} qualify for {th['act']}?",
                    f"Is the chance that a flagged {th['unit']} {th['bad_sg']} high enough for {th['act']} under the policy?",
                ][style]
            return {"type": "noul", "instructions": text}
        text = [
            f"At which site is the chance that a flagged {th['unit']} {th['bad_sg']} highest?",
            f"At which site does a flag from {th['test']} most likely mean the {th['unit']} {th['bad_sg']}?",
            f"Which site's flags are most often right that the {th['unit']} {th['bad_sg']}?",
        ][style]
        return {
            "type": "choice",
            "instructions": text,
            "criteria": {
                s["key"]: f"The {s['name']} site" for s in sorted(world["screens"], key=lambda s: s["key"])
            },
        }

    def _q_rates(self, world: dict[str, Any], q: dict[str, Any], style: int) -> dict[str, Any]:
        th = RATE_THEMES[world["theme"]]
        unit = world["group_kind"]
        names = {g["key"]: g["name"] for g in world["groups"]}
        if q["type"] == "noul":
            a, b = names[q["a"]], names[q["b"]]
            text = [
                f"Was the {th['rate']} at {a} higher than at {b}?",
                f"Did {a} have a higher {th['rate']} than {b}?",
                f"Is {a}'s {th['rate']} above {b}'s?",
            ][style]
            return {"type": "noul", "instructions": text}
        word = q["goal"]
        text = [
            f"Which {unit} had the {word} {th['rate']}?",
            f"Which {unit} shows the {word} {th['rate']} over the period?",
            f"Pick the {unit} with the {word} {th['rate']}.",
        ][style]
        return {
            "type": "choice",
            "instructions": text,
            "criteria": {g["key"]: g["name"] for g in sorted(world["groups"], key=lambda g: g["key"])},
        }

    def _q_points(self, world: dict[str, Any], q: dict[str, Any], style: int) -> dict[str, Any]:
        metric = POINT_THEMES[world["metric"]]
        verb = "rise" if q["direction"] == "up" else "fall"
        bound = "at least" if q["inclusive"] else "more than"
        amount = (
            f"{x100(q['threshold_x100'])} percentage points"
            if q["measure"] == "pp"
            else f"{x100(q['threshold_x100'])}%"
        )
        text = [
            f"Did the {metric} {verb} by {bound} {amount}?",
            f"Was the {verb} in the {metric} {bound} {amount}?",
            f"Between the two periods, did the {metric} {verb} by {bound} {amount}?",
        ][style]
        return {"type": "noul", "instructions": text}

    def _q_ev(self, world: dict[str, Any], q: dict[str, Any], style: int) -> dict[str, Any]:
        th = EV_THEMES[world["theme"]]
        gain = world["frame"] == "gain"
        measure = "expected value" if gain else "expected cost"
        names = {o["key"]: o["name"] for o in world["options"]}
        if q["type"] == "noul":
            a, b = names[q["a"]], names[q["b"]]
            cmp = "higher" if gain else "lower"
            text = [
                f"Is the {measure} of the {a} {th['what']} {cmp} than that of the {b} {th['what']}?",
                f"Does the {a} {th['what']} have a {cmp} {measure} than the {b} {th['what']}?",
                f"Comparing {a} with {b}, is {a}'s {measure} {cmp}?",
            ][style]
            return {"type": "noul", "instructions": text}
        best = "highest" if gain else "lowest"
        text = [
            f"Which {th['what']} has the {best} {measure}?",
            f"Which {th['what']} should be chosen to get the {best} {measure}?",
            f"Pick the {th['what']} with the {best} {measure}.",
        ][style]
        return {
            "type": "choice",
            "instructions": text,
            "criteria": {
                o["key"]: f"The {o['name']} {th['what']}"
                for o in sorted(world["options"], key=lambda o: o["key"])
            },
        }

    # bayes rendering ---------------------------------------------------------------------------

    def _bayes_rules(self, world: dict[str, Any]) -> list[str]:
        th = BAYES_THEMES[world["theme"]]
        rules = [
            f"Assume the stated rates hold exactly. The chance that a flagged {th['unit']} {th['bad_sg']} "
            f"is the share of all flagged {th['units']} that {th['bad_pl']}."
        ]
        q = world["questions"][0]
        if q["type"] == "noul":
            if q["threshold_bp"] == 5000 and q["strict"]:
                rules.append("'More likely than not' means a probability above 50%; exactly 50% is not.")
            else:
                cmp = "at least" if not q["strict"] else "above"
                tail = "" if not q["strict"] else f" (exactly {pct_bp(q['threshold_bp'])} does not qualify)"
                rules.append(
                    f"Policy: {th['act_clause']} when the chance that it {th['bad_sg']} "
                    f"is {cmp} {pct_bp(q['threshold_bp'])}{tail}."
                )
        return rules

    def _bayes_fair_lines(self, world: dict[str, Any], screen: dict[str, Any]) -> list[str]:
        th = BAYES_THEMES[world["theme"]]
        n = world["population"]
        bad = Fraction(n * screen["base_bp"], BP)
        good = n - bad
        tp = bad * Fraction(screen["sens_bp"], BP)
        fp = good * Fraction(screen["fpr_bp"], BP)
        return [
            f"Of every {dec(n)} {th['units']}, {dec(bad)} {th['bad_pl']} and the other {dec(good)} are {th['good']}.",
            f"{th['test'][0].upper() + th['test'][1:]} flags {pct_bp(screen['sens_bp'])} of {th['bad_noun']} "
            f"({dec(tp)} of the {dec(bad)}) and {pct_bp(screen['fpr_bp'])} of {th['good_noun']} "
            f"({dec(fp)} of the {dec(good)}).",
            f"So per {dec(n)} {th['units']}, {dec(tp + fp)} are flagged: {dec(tp)} of them {th['bad_pl']} "
            f"and {dec(fp)} are {th['good']}.",
        ]

    def _bayes_raw(self, screen: dict[str, Any], rng: random.Random) -> dict[str, str]:
        b, s, f = screen["base_bp"], screen["sens_bp"], screen["fpr_bp"]
        base = f"1 in {dec(BP // b)}" if BP % b == 0 and rng.random() < 0.5 else pct_bp(b)
        sens = pct_bp(s) if rng.random() < 0.7 else f"misses {pct_bp(BP - s)} of cases"
        fpr = f"false-positive rate {pct_bp(f)}" if rng.random() < 0.5 else f"specificity {pct_bp(BP - f)}"
        base_of = base if base.startswith("1 in") else f"{base} of"
        return {"base": base, "base_of": base_of, "sens": sens, "fpr": fpr}

    def _render_bayes(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> tuple[Any, Format]:
        th = BAYES_THEMES[world["theme"]]
        rules = self._bayes_rules(world)
        compare = world["questions"][0]["type"] == "choice"
        fmt: Format
        if regime == "fair":
            fmt = rng.choice(["prose", "json", "table"])
            blocks = {s["key"]: self._bayes_fair_lines(world, s) for s in world["screens"]}
            if fmt == "json":
                state: dict[str, Any] = {
                    "network": world["network"],
                    "rules": " ".join(rules),
                    "screening": {
                        s["name"]: {
                            "screen": th["test"],
                            "natural_frequencies": blocks[s["key"]],
                        }
                        for s in world["screens"]
                    },
                }
                if not compare:
                    state["context"] = (
                        f"{th['test']} runs on {th['units']} at the {world['screens'][0]['name']} site."
                    )
                return state, fmt
            if fmt == "table":
                lines = [
                    f"{world['network']}: {th['test']}, natural frequencies per {dec(world['population'])} {th['units']}",
                    "",
                    f"| site | {th['units']} that {th['bad_pl']} | flagged among them | other {th['units']} | flagged among them | total flagged |",
                    "|---|---|---|---|---|---|",
                ]
                n = world["population"]
                for s in world["screens"]:
                    bad = Fraction(n * s["base_bp"], BP)
                    tp = bad * Fraction(s["sens_bp"], BP)
                    fp = (n - bad) * Fraction(s["fpr_bp"], BP)
                    lines.append(
                        f"| {s['name']} | {dec(bad)} | {dec(tp)} ({pct_bp(s['sens_bp'])}) | {dec(n - bad)} | "
                        f"{dec(fp)} ({pct_bp(s['fpr_bp'])}) | {dec(tp + fp)} |"
                    )
                lines += ["", *rules]
                return "\n".join(lines), fmt
            opener = rng.choice(
                [
                    f"{world['network']} screening note.",
                    f"Briefing from the {world['network']} quality desk.",
                    f"Summary for the {world['network']} operations meeting.",
                ]
            )
            parts = [opener]
            for s in world["screens"]:
                prefix = f"At the {s['name']} site: " if compare else f"At the {s['name']} site, "
                body = " ".join(blocks[s["key"]])
                parts.append(prefix + (body if compare else body[0].lower() + body[1:]))
            parts += rules
            return " ".join(parts), "prose"

        fmt = rng.choice(["prose", "json", "log", "email"])
        raws = {s["key"]: self._bayes_raw(s, rng) for s in world["screens"]}
        if fmt == "json":
            state = {
                "network": world["network"],
                "rules": " ".join(rules),
                "sites": [
                    {
                        "site": s["name"],
                        "screen": th["test"],
                        f"share of {th['units']} that {th['bad_pl']}": raws[s["key"]]["base"],
                        "detection": raws[s["key"]]["sens"],
                        "false alarms": raws[s["key"]]["fpr"],
                    }
                    for s in world["screens"]
                ],
            }
            return state, fmt
        if fmt == "log":
            lines = [f"# {world['network']} screening metrics", *[f"# {r}" for r in rules]]
            for s in world["screens"]:
                r = raws[s["key"]]
                lines.append(f"[{s['key']}] prevalence: {r['base_of']} {th['units']} {th['bad_pl']}")
                lines.append(f"[{s['key']}] {th['test']}: detection {r['sens']}; {r['fpr']}")
                lines.append(f"[{s['key']}] site={s['name']} status=active")
            return "\n".join(lines), "log"
        if fmt == "email":
            greet = rng.choice(["Hi all,", "Bonjour,", "Team,"])
            body = [f"Subject: {th['test']} numbers", "", greet]
            for s in world["screens"]:
                r = raws[s["key"]]
                body.append(
                    f"At {s['name']}, {r['base_of']} {th['units']} {th['bad_pl']}. {th['test'][0].upper() + th['test'][1:]} "
                    f"has detection {r['sens']}, {r['fpr']}."
                )
            body += ["", *rules, "", f"- {world['network']} quality desk"]
            return "\n".join(body), "email"
        parts = []
        for s in world["screens"]:
            r = raws[s["key"]]
            parts.append(
                f"At the {s['name']} site, {r['base_of']} {th['units']} {th['bad_pl']}; {th['test']} "
                f"is used there with detection {r['sens']} and {r['fpr']}."
            )
        parts += rules
        return " ".join(parts), "prose"

    # rates rendering ---------------------------------------------------------------------------

    def _render_rates(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> tuple[Any, Format]:
        th = RATE_THEMES[world["theme"]]
        unit = world["group_kind"]
        rule = f"The {th['rate']} of a {unit} is its {th['events']} divided by its {th['total']}."
        period = rng.choice(
            ["in September", "over the last four weeks", "in the third quarter", "during peak season"]
        )
        groups = list(world["groups"])
        rng.shuffle(groups)
        fmt: Format
        if regime == "fair":
            fmt = rng.choice(["prose", "json", "table"])
            if fmt == "json":
                state: dict[str, Any] = {
                    "network": world["network"],
                    "period": period,
                    "rule": rule,
                    unit + "s": {
                        g["name"]: {
                            th["events"]: g["events"],
                            th["total"]: g["total"],
                            th["rate"]: pct_frac(rate(g)),
                        }
                        for g in groups
                    },
                }
                return state, fmt
            if fmt == "table":
                lines = [
                    f"{world['network']} {th['rate']} report, {period}",
                    rule,
                    "",
                    f"| {unit} | {th['events']} | {th['total']} | {th['rate']} |",
                    "|---|---|---|---|",
                ]
                lines += [
                    f"| {g['name']} | {g['events']:,} | {g['total']:,} | {pct_frac(rate(g))} |"
                    for g in groups
                ]
                return "\n".join(lines), fmt
            parts = [f"{world['network']}, {period}.", rule]
            for g in groups:
                parts.append(
                    f"{g['name']}: {g['events']:,} {th['events']} out of {g['total']:,} {th['total']}, "
                    f"a {th['rate']} of {pct_frac(rate(g))}."
                )
            return " ".join(parts), "prose"

        fmt = rng.choice(["prose", "json", "log", "email", "table"])
        split = {
            g["key"]: rng.random() < 0.4 for g in groups
        }  # report events and the rest instead of a total

        def counts(g: dict[str, Any]) -> str:
            if split[g["key"]]:
                return f"{g['events']:,} {th['events']} and {g['total'] - g['events']:,} without incident"
            return f"{g['events']:,} {th['events']} out of {g['total']:,} {th['total']}"

        if fmt == "json":
            state = {"network": world["network"], "period": period, "rule": rule, "rows": []}
            for g in groups:
                row: dict[str, Any] = {unit: g["name"], th["events"]: g["events"]}
                if split[g["key"]]:
                    row["without incident"] = g["total"] - g["events"]
                else:
                    row[th["total"]] = g["total"]
                state["rows"].append(row)
            return state, fmt
        if fmt == "table":
            lines = [
                f"{world['network']}, {period}",
                rule,
                "",
                f"| {unit} | {th['events']} | {th['total']} |",
                "|---|---|---|",
            ]
            for g in groups:
                lines.append(f"| {g['name']} | {g['events']:,} | {g['total']:,} |")
            return "\n".join(lines), fmt
        if fmt == "log":
            lines = [f"# {world['network']} weekly export ({period})", f"# {rule}"]
            for g in groups:
                lines.append(f'{unit}={g["key"]} name="{g["name"]}" {counts(g)}')
            return "\n".join(lines), "log"
        if fmt == "email":
            body = [
                f"Subject: {th['rate']} {period}",
                "",
                rng.choice(["Hi team,", "Bonjour à tous,", "All,"]),
            ]
            body += [f"- {g['name']}: {counts(g)}" for g in groups]
            body += ["", rule, "", f"- {world['network']} analytics"]
            return "\n".join(body), "email"
        parts = [f"{world['network']} figures {period}."]
        parts += [f"{g['name']} logged {counts(g)}." for g in groups]
        parts.append(rule)
        return " ".join(parts), "prose"

    # points rendering --------------------------------------------------------------------------

    def _points_rule(self) -> str:
        return (
            "Conventions: a change 'by N percentage points' is the new percentage minus the old one; "
            "a change 'by N%' is relative, the difference divided by the old percentage. "
            "'More than' excludes the boundary value; 'at least' includes it."
        )

    def _render_points(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> tuple[Any, Format]:
        metric = POINT_THEMES[world["metric"]]
        before, after = PERIODS[world["periods"]]
        site = world["site"]
        f, t = pct_bp(world["from_bp"]), pct_bp(world["to_bp"])
        v = point_values(world)
        word = "up" if v["pp"] > 0 else "down"
        pp_text = f"{word} {x100(int(abs(v['pp'])))} percentage points"
        pct_text = f"a relative {'increase' if v['pp'] > 0 else 'decrease'} of {dec(abs(v['pct']) / 100)}%"
        rule = self._points_rule()
        fmt: Format
        if regime == "fair":
            fmt = rng.choice(["prose", "json", "table"])
            if fmt == "json":
                state: dict[str, Any] = {
                    "network": world["network"],
                    "site": site,
                    "metric": metric,
                    "before": {"period": before, "value": f},
                    "after": {"period": after, "value": t},
                    "change_in_points": pp_text,
                    "relative_change": pct_text,
                    "conventions": rule,
                }
                return state, fmt
            if fmt == "table":
                lines = [
                    f"{world['network']} scorecard, {site}",
                    "",
                    "| metric | " + before + " | " + after + " | change (points) | change (relative) |",
                    "|---|---|---|---|---|",
                    f"| {metric} | {f} | {t} | {pp_text} | {pct_text} |",
                    "",
                    rule,
                ]
                return "\n".join(lines), fmt
            text = (
                f"At {site} ({world['network']}), the {metric} was {f} {before} and {t} {after}: "
                f"{pp_text}, which is {pct_text}. {rule}"
            )
            return text, "prose"
        fmt = rng.choice(["prose", "json", "log", "email"])
        if fmt == "json":
            state = {
                "network": world["network"],
                "site": site,
                "metric": metric,
                "series": [{"period": before, "value": f}, {"period": after, "value": t}],
                "conventions": rule,
            }
            return state, fmt
        if fmt == "log":
            lines = [
                f"# {world['network']} KPI feed, site {site}",
                f"# {rule}",
                f'kpi="{metric}" period="{before}" value={f}',
                f'kpi="{metric}" period="{after}" value={t}',
            ]
            return "\n".join(lines), "log"
        if fmt == "email":
            body = [
                f"Subject: {metric} at {site}",
                "",
                rng.choice(["Hi all,", "Bonjour,", "Quick update,"]),
                f"The {metric} at {site} was {f} {before}. It came in at {t} {after}.",
                "",
                rule,
                "",
                f"- {world['network']} performance team",
            ]
            return "\n".join(body), "email"
        return (
            f"{world['network']}, {site}: the {metric} stood at {f} {before} and at {t} {after}. {rule}",
            "prose",
        )

    # ev rendering -------------------------------------------------------------------------------

    def _render_ev(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> tuple[Any, Format]:
        th = EV_THEMES[world["theme"]]
        gain = world["frame"] == "gain"
        context = th["context"].format(place=world["place"])
        what = th["what"]
        measure = "expected value" if gain else "expected cost"
        rule = (
            f"Compare options by {measure} only: the sum over outcomes of probability times amount "
            "(ignore risk preference; the listed outcomes of each option cover 100%)."
        )
        opts = list(world["options"])
        rng.shuffle(opts)
        amount_word = "revenue" if gain else "cost"

        def outcomes_text(o: dict[str, Any]) -> str:
            outs = o["outcomes"]
            if len(outs) == 1:
                return f"{money_short(outs[0]['value'])} {amount_word}, guaranteed"
            return ", ".join(f"{pct_bp(x['p_bp'])} chance of {money_short(x['value'])}" for x in outs)

        def breakdown(o: dict[str, Any]) -> str:
            terms = " + ".join(
                f"{pct_bp(x['p_bp'])} x {money_short(x['value'])} = {money(Fraction(x['p_bp'], BP) * x['value'])}"
                if len(o["outcomes"]) > 1
                else f"100% x {money_short(x['value'])}"
                for x in o["outcomes"]
            )
            return f"{terms}; {measure} {money(expected(o))}"

        fmt: Format
        if regime == "fair":
            fmt = rng.choice(["prose", "json", "table"])
            if fmt == "json":
                state: dict[str, Any] = {
                    "network": world["network"],
                    "decision": context,
                    "rule": rule,
                    "options": {
                        f"{o['name']} {what}": {"outcomes": outcomes_text(o), measure: money(expected(o))}
                        for o in opts
                    },
                }
                return state, fmt
            if fmt == "table":
                lines = [
                    f"{world['network']}: {context}",
                    rule,
                    "",
                    f"| {what} | outcomes | {measure} |",
                    "|---|---|---|",
                ]
                lines += [f"| {o['name']} | {outcomes_text(o)} | {money(expected(o))} |" for o in opts]
                return "\n".join(lines), fmt
            parts = [f"{world['network']} is {context}.", rule]
            parts += [f"The {o['name']} {what}: {outcomes_text(o)} ({breakdown(o)})." for o in opts]
            return " ".join(parts), "prose"
        fmt = rng.choice(["prose", "json", "email", "table"])
        if fmt == "json":
            state = {
                "network": world["network"],
                "decision": context,
                "rule": rule,
                "options": [
                    {
                        what: o["name"],
                        "outcomes": [
                            {"probability": pct_bp(x["p_bp"]), amount_word: x["value"]} for x in o["outcomes"]
                        ],
                    }
                    for o in opts
                ],
            }
            return state, fmt
        if fmt == "table":
            lines = [
                f"{world['network']}: {context}",
                rule,
                "",
                f"| {what} | probability | {amount_word} |",
                "|---|---|---|",
            ]
            for o in opts:
                for x in o["outcomes"]:
                    lines.append(f"| {o['name']} | {pct_bp(x['p_bp'])} | {money_short(x['value'])} |")
            return "\n".join(lines), fmt
        if fmt == "email":
            body = [f"Subject: {context}", "", rng.choice(["Hi,", "Bonjour,", "Team,"])]
            body += [f"- {o['name']}: {outcomes_text(o)}" for o in opts]
            body += ["", rule, "", f"- {world['network']} planning"]
            return "\n".join(body), "email"
        parts = [f"{world['network']} is {context}."]
        parts += [f"The {o['name']} {what} comes to {outcomes_text(o)}." for o in opts]
        parts.append(rule)
        return " ".join(parts), "prose"


# --------------------------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------------------------


def _population(base_bp: int, rng: random.Random) -> int:
    """Natural-frequency base: the smallest of 1,000 .. 1,000,000 giving at least 10 whole cases."""
    for n in (1000, 10_000, 100_000, 1_000_000):
        if (n * base_bp) % BP == 0 and n * base_bp // BP >= 10:
            if n < 100_000 and rng.random() < 0.3:
                return n * 10
            return n
    return 1_000_000


def _key_pool(rng: random.Random, named: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Option (id, label) pairs: the named pool, or opaque letters for about a third of worlds."""
    if rng.random() < 0.33:
        letters = rng.choice(LETTER_SETS)
        labels = rng.sample(named, len(letters))
        return [(c, f"{label} ({c})") for c, (_, label) in zip(letters, labels, strict=True)]
    return list(named)


def _assign(
    rng: random.Random, pool: list[tuple[str, str]], k: int, gold_i: int, rank: int
) -> list[tuple[str, str]]:
    """Pick k (id, label) pairs and give entity ``gold_i`` the id at sorted position ``rank``."""
    chosen = sorted(rng.sample(pool, k), key=lambda p: p[0])
    gold_pair = chosen.pop(rank)
    rng.shuffle(chosen)
    chosen.insert(gold_i, gold_pair)
    return chosen


GENERATOR = ProbabilityGenerator()
