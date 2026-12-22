"""G25 `gsm_isomorph`: fresh grade-school maths word problems as 4- and 10-choice questions.

Each world is one multi-step problem in the GSM8K style from a template family (rate, discount,
ages, work, mixture, savings) with fresh numbers and surface text, plus its options built with the
Decision Index distractor recipe (gold plus or minus 1, 2, 5 and 10, times 2, times 10, divided by
2). Problems take 2-8 arithmetic steps (most 3-5) with carried intermediate quantities, rates,
fractions and percentages, unit conversions and, in some trap worlds, a distractor number about
another entity. The gold is the option whose value equals the problem's exact integer answer.
Even indices ask a 4-choice question (ids A-D), odd indices a 10-choice question (ids A-J). The
family renders once, in the stress regime (raw values only), for the Decision Index contamination
gap. The full specification is ``specs/families/gsm_isomorph.md``.

Balance is fixed before the scenario: the gold letter with ``balanced_slot`` per parity, the
problem kind and the control share (one world in three) with their own salts. Traps are not
asserted by construction: every rendering runs one naive reader per trap and records the trap
only when that reader's value differs from the gold.
"""

from __future__ import annotations

import math
import random
from fractions import Fraction
from typing import Any

from s1bench.gens.base import FamilySpec, Generator, Rendered, balanced_slot
from s1bench.schema import Answer, Format, Regime

TRAPS = ("multi_step", "unit_rate", "percent_of_percent", "irrelevant_detail")
KINDS = ("rate", "discount", "ages", "work", "mixture", "savings")
SHAPE = {
    "rate": "unit_rate",
    "discount": "percent_of_percent",
    "ages": "multi_step",
    "work": "unit_rate",
    "mixture": "percent_of_percent",
    "savings": "multi_step",
}
LETTERS = "ABCDEFGHIJ"
INSTRUCTIONS = "Choose the numeric answer to the problem in state. Do not provide reasoning."
QID = "answer"

# --------------------------------------------------------------------------------------------
# Vocabulary (fictional people and shops; real Québec place names)
# --------------------------------------------------------------------------------------------

NAMES = [
    "Mathilde",
    "Étienne",
    "Rosalie",
    "Félix",
    "Maëlle",
    "Olivier",
    "Laurence",
    "Samuel",
    "Justine",
    "Antoine",
    "Camille",
    "Gabriel",
    "Noémie",
    "Xavier",
    "Florence",
    "Zacharie",
    "Léa",
    "Thomas",
    "Béatrice",
    "Jérémie",
    "Annabelle",
    "Mathis",
    "Clémence",
    "Raphaël",
]
PLACES = [
    "Rimouski",
    "Sherbrooke",
    "Trois-Rivières",
    "Saguenay",
    "Gaspé",
    "Magog",
    "Baie-Saint-Paul",
    "Victoriaville",
    "Drummondville",
    "Rouyn-Noranda",
    "Val-d'Or",
    "Matane",
    "Joliette",
    "Granby",
    "Saint-Hyacinthe",
    "Kamouraska",
]
SHOPS = [
    "Quincaillerie Beauchemin",
    "Boutique Plein Nord",
    "Magasin Général Lavoie",
    "Comptoir du Coteau",
    "Sports Rive-Sud",
    "Chez Gendron Plein Air",
    "La Coop du Lac",
    "Entrepôt Boréal",
]

# rate themes: (subject, unit plural, verb 3rd person, base verb, set-aside clause, kept clause)
RATE_THEMES = [
    (
        "the bottling line at a cider mill in {place}",
        "bottles",
        "fills",
        "fill",
        "are pulled for quality testing",
        "are left to ship",
    ),
    (
        "the big copier at the {place} library",
        "pages",
        "prints",
        "print",
        "come out smudged and go straight to recycling",
        "come out clean",
    ),
    (
        "the tourtière line at a bakery in {place}",
        "tourtières",
        "bakes",
        "bake",
        "go to the staff freezer",
        "are left for the shop counter",
    ),
    (
        "a can-labelling machine at a maple syrup plant near {place}",
        "cans",
        "labels",
        "label",
        "are kept back as samples",
        "are left to sell",
    ),
    (
        "the T-shirt press at a print shop in {place}",
        "shirts",
        "prints",
        "print",
        "are misprinted and thrown out",
        "are good enough to sell",
    ),
    (
        "a planer at a sawmill outside {place}",
        "boards",
        "finishes",
        "finish",
        "show knots and are sold off as seconds",
        "are first-grade boards",
    ),
]
FRACS = [(1, 2), (1, 3), (2, 3), (1, 4), (3, 4), (1, 5), (2, 5), (3, 5), (1, 6), (1, 8), (1, 10), (3, 10)]
FRAC_WORDS = {
    (1, 2): "half",
    (1, 3): "a third",
    (2, 3): "two thirds",
    (1, 4): "a quarter",
    (3, 4): "three quarters",
    (1, 5): "one fifth",
    (2, 5): "two fifths",
    (3, 5): "three fifths",
    (1, 6): "one sixth",
    (1, 8): "one eighth",
    (1, 10): "one tenth",
    (3, 10): "three tenths",
}
BREAKS = (10, 15, 20, 30, 40, 45)

# discount goods: (singular, plural, lowest price, highest price)
SHOP_ITEMS = [
    ("pair of wool socks", "pairs of wool socks", 6, 18),
    ("toque", "toques", 12, 35),
    ("hockey stick", "hockey sticks", 30, 120),
    ("pair of mitts", "pairs of mitts", 15, 45),
    ("water bottle", "water bottles", 8, 25),
    ("headlamp", "headlamps", 20, 60),
    ("pair of snowshoes", "pairs of snowshoes", 90, 250),
    ("thermos", "thermoses", 18, 45),
    ("backpack", "backpacks", 40, 140),
    ("rain jacket", "rain jackets", 60, 220),
    ("camping mug", "camping mugs", 5, 16),
    ("sleeping bag", "sleeping bags", 70, 260),
]
BILLS = (20, 50, 100)
D1S = (10, 15, 20, 25, 30, 40, 50)
D2S = (5, 10, 15, 20, 25, 50)
# stacked pairs whose combined factor needs the subtotal to be a multiple of at most 25 dollars
DISCOUNT_PAIRS = [
    (d1, d2) for d1 in D1S for d2 in D2S if 10_000 // math.gcd(10_000, (100 - d1) * (100 - d2)) <= 25
]

# work themes: (worker plural, worker singular, task plural, base verb, setting)
WORK_THEMES = [
    ("volunteers", "volunteer", "food baskets", "pack", "at the {place} food bank"),
    ("planters", "planter", "saplings", "plant", "on a reforestation lot near {place}"),
    ("cooks", "cook", "tourtières", "make", "in a church-hall kitchen in {place}"),
    ("students", "student", "posters", "paint", "for the {place} winter carnival"),
    ("carpenters", "carpenter", "picnic tables", "build", "for the campground at {place}"),
    ("pickers", "picker", "baskets of blueberries", "fill", "on a farm outside {place}"),
]

# mixture themes
MIX_THEMES: list[dict[str, str]] = [
    {
        "rows": "a school in {place} has {rows} classes of {per_row} students",
        "flat": "a school in {place} has {v} students",
        "noun": "students",
        "where": "at the school",
        "part": "take the bus",
        "part_noun": "students who take the bus",
        "sub": "ride route 7",
        "sub_noun": "route 7 riders",
        "other": "The high school across the street has {other} students.",
    },
    {
        "rows": "an orchard near {place} has {rows} rows of {per_row} trees",
        "flat": "an orchard near {place} has {v} trees",
        "noun": "trees",
        "where": "in the orchard",
        "part": "are apple trees",
        "part_noun": "apple trees",
        "sub": "are Cortlands",
        "sub_noun": "Cortland apple trees",
        "other": "The neighbouring orchard, run by a cousin, has {other} trees.",
    },
    {
        "rows": "the {place} library has {rows} shelves holding {per_row} books each",
        "flat": "the {place} library has {v} books",
        "noun": "books",
        "where": "in the library",
        "part": "are novels",
        "part_noun": "novels",
        "sub": "are written in French",
        "sub_noun": "French-language novels",
        "other": "The library in the next town over has {other} books.",
    },
    {
        "rows": "the lot at the {place} arena has {rows} rows of {per_row} spaces, and every space is taken",
        "flat": "{v} cars are parked at the {place} arena",
        "noun": "cars",
        "where": "at the arena",
        "part": "are electric",
        "part_noun": "electric cars",
        "sub": "are plugged into a charger",
        "sub_noun": "electric cars plugged into a charger",
        "other": "The mall lot across the highway has {other} cars in it.",
    },
    {
        "rows": "a sugar bush near {place} has {rows} rows of {per_row} maple trees",
        "flat": "a sugar bush near {place} has {v} maple trees",
        "noun": "trees",
        "where": "in the sugar bush",
        "part": "are tapped this spring",
        "part_noun": "tapped trees",
        "sub": "are hooked up to the new tubing",
        "sub_noun": "tapped trees on the new tubing",
        "other": "Across the road, a smaller sugar bush has {other} maple trees.",
    },
]
PCTS = (10, 20, 25, 30, 40, 50, 60, 75, 80)

# savings: hourly jobs, weekly jobs and goods
HOURLY_JOBS = [
    "works at an ice-cream stand in {place}",
    "tutors maths after school in {place}",
    "washes dishes at a casse-croûte in {place}",
    "coaches junior skating at the {place} arena",
]
WEEKLY_JOBS = [
    "delivers flyers around {place}",
    "walks a neighbour's dog in {place}",
    "helps out at the {place} farmers' market",
]
# goods by price band (render only): under $100, $100-$399, $400 and up
GOODS = (
    ["a concert ticket", "a bike helmet", "a pair of ski goggles", "a board game", "a hoodie"],
    ["a pair of skates", "a tent", "a guitar", "a camera", "a pair of snowshoes"],
    ["a used road bike", "a tablet", "a laptop", "a pair of cross-country skis", "a used canoe"],
)
KEEPS = (100, 100, 90, 80, 75, 60, 50, 40, 25)

FLAVOUR = [
    "It is the first cold weekend of the fall.",
    "Everyone is in a good mood that day.",
    "The radio is playing old Beau Dommage songs the whole time.",
    "It has been snowing since breakfast.",
    "Nobody wants to be late for supper.",
    "The forecast calls for freezing rain later.",
]


def _cap(text: str) -> str:
    return text[0].upper() + text[1:]


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _payment(who: str, paid: int, rng: random.Random) -> str:
    if paid in BILLS:
        return rng.choice([f"{who} pays with a single ${paid} bill.", f"{who} hands over a ${paid} bill."])
    return rng.choice([f"{who} pays with ${paid} in cash.", f"{who} hands the cashier ${paid} in cash."])


def _frac_text(num: int, den: int, rng: random.Random) -> str:
    if rng.random() < 0.3:
        return f"{num}/{den}"
    return FRAC_WORDS[(num, den)]


def _pct_text(pct: int, rng: random.Random) -> str:
    words = {50: "half", 25: "a quarter", 75: "three quarters"}
    if pct in words and rng.random() < 0.4:
        return words[pct]
    return f"{pct}%"


# --------------------------------------------------------------------------------------------
# Gold and naive readers
# --------------------------------------------------------------------------------------------


def _minutes(p: dict[str, Any]) -> int:
    return 60 * p["hours"] - p["brk"]


def _rate_left(p: dict[str, Any], amount: int, per: int) -> Fraction:
    num, den = p["share"]
    made = Fraction(amount * _minutes(p), per)
    return made * (den - num) / den


def _discount_due(p: dict[str, Any], subtotal: Fraction, total_off: Fraction | None = None) -> Fraction:
    if total_off is None:
        after = subtotal * (100 - p["d1"]) * (100 - p["d2"]) / 10_000
    else:
        after = subtotal * (100 - total_off) / 100
    return p["paid"] - after if p["paid"] else after


def _ages(p: dict[str, Any], a: int, years: int) -> Fraction:
    b = a * p["mult"]
    c = b + p["gap"]
    if p["ask"] == "sum":
        return Fraction(b + c + 2 * years)
    return Fraction(c + years)


def _mix(p: dict[str, Any], whole: int, sub: Fraction) -> Fraction:
    return whole - sub if p["ask"] == "rest" else sub


def _weekly(p: dict[str, Any]) -> Fraction:
    return Fraction(p["wage"] * p["hours"] * p["keep"], 100)


def value(world: dict[str, Any]) -> Fraction:
    """The problem's exact answer (a positive integer for every generated world)."""
    p = world["params"]
    kind = world["kind"]
    if kind == "rate":
        return _rate_left(p, p["amount"], p["per"])
    if kind == "discount":
        return _discount_due(p, Fraction(sum(q * u for q, u in p["items"])))
    if kind == "ages":
        return _ages(p, p["a"], p["years"])
    if kind == "work":
        per_worker = Fraction(p["tasks"], p["crew"] * p["hours"])
        return (p["target"] - p["done"]) / (p["new_crew"] * per_worker)
    if kind == "mixture":
        whole = p["rows"] * p["per_row"]
        return _mix(p, whole, Fraction(whole * p["pct"] * p["sub_pct"], 10_000))
    if kind == "savings":
        return (sum(p["prices"]) - p["saved"]) / _weekly(p)
    raise ValueError(f"unknown kind {kind!r}")


def naive(world: dict[str, Any]) -> dict[str, Fraction | None]:
    """The value each trap's naive reader answers; None when the trap does not apply."""
    p = world["params"]
    kind = world["kind"]
    out: dict[str, Fraction | None] = dict.fromkeys(TRAPS)
    other = p["other"]
    if kind == "rate":
        if p["per"] > 1:
            out["unit_rate"] = _rate_left(p, p["amount"], 1)
        if p["share"][0] > 0:
            out["multi_step"] = Fraction(p["amount"] * _minutes(p), p["per"])
        if other:
            out["irrelevant_detail"] = _rate_left(p, other, p["per"])
    elif kind == "discount":
        subtotal = Fraction(sum(q * u for q, u in p["items"]))
        if p["d2"] > 0:
            out["percent_of_percent"] = _discount_due(p, subtotal, Fraction(p["d1"] + p["d2"]))
        if p["paid"]:
            out["multi_step"] = subtotal * (100 - p["d1"]) * (100 - p["d2"]) / 10_000
        if other:
            out["irrelevant_detail"] = _discount_due(p, subtotal + other)
    elif kind == "ages":
        if p["years"] != 0:
            out["multi_step"] = _ages(p, p["a"], 0)
        if other:
            out["irrelevant_detail"] = _ages(p, other, p["years"])
    elif kind == "work":
        rest = p["target"] - p["done"]
        per_worker = Fraction(p["tasks"], p["crew"] * p["hours"])
        if p["crew"] > 1:
            out["unit_rate"] = rest / (p["new_crew"] * Fraction(p["tasks"], p["hours"]))
        if p["done"] > 0:
            out["multi_step"] = p["target"] / (p["new_crew"] * per_worker)
        if other:
            out["irrelevant_detail"] = (rest - other) / (p["new_crew"] * per_worker)
    elif kind == "mixture":
        whole = p["rows"] * p["per_row"]
        sub = Fraction(whole * p["pct"] * p["sub_pct"], 10_000)
        if p["sub_pct"] < 100:
            out["percent_of_percent"] = _mix(p, whole, Fraction(whole * p["sub_pct"], 100))
        if p["ask"] == "rest":
            out["multi_step"] = sub
        elif p["sub_pct"] < 100:
            out["multi_step"] = Fraction(whole * p["pct"], 100)
        if other:
            out["irrelevant_detail"] = _mix(p, other, Fraction(other * p["pct"] * p["sub_pct"], 10_000))
    elif kind == "savings":
        weekly = _weekly(p)
        cost = sum(p["prices"])
        if p["saved"] > 0:
            out["multi_step"] = cost / weekly
        if p["hours"] > 1:
            out["unit_rate"] = (cost - p["saved"]) / Fraction(p["wage"] * p["keep"], 100)
        if other:
            out["irrelevant_detail"] = (cost - p["saved"] - other) / weekly
    return out


def fired_traps(world: dict[str, Any]) -> list[str]:
    gold = value(world)
    readers = naive(world)
    return [t for t in TRAPS if readers[t] is not None and readers[t] != gold]


def steps(world: dict[str, Any]) -> int:
    """Arithmetic operations in the intended solution (used for difficulty)."""
    p = world["params"]
    kind = world["kind"]
    if kind == "rate":
        return 1 + (p["brk"] > 0) + 1 + (p["per"] > 1) + 2 * (p["share"][0] > 0)
    if kind == "discount":
        items = p["items"]
        return sum(q > 1 for q, _ in items) + len(items) - 1 + 1 + (p["d2"] > 0) + (p["paid"] > 0)
    if kind == "ages":
        two = p["ask"] == "sum"
        return (p["anchor"] > 0) + (p["mult"] > 1) + 1 + two + (p["years"] != 0) * (1 + two)
    if kind == "work":
        return 1 + (p["crew"] > 1) + (p["done"] > 0) + 2
    if kind == "mixture":
        return (p["rows"] > 1) + 1 + (p["sub_pct"] < 100) + (p["ask"] == "rest")
    return len(p["prices"]) - 1 + (p["hours"] > 1) + (p["keep"] < 100) + (p["saved"] > 0) + 1


def distractors(gold: int, need: int, rng: random.Random) -> list[int]:
    """``need`` distinct positive distractors from the Decision Index recipe, padded when short."""
    recipe = [
        gold + 1,
        gold - 1,
        gold + 2,
        gold - 2,
        gold + 5,
        gold - 5,
        gold + 10,
        gold - 10,
        2 * gold,
        10 * gold,
    ]
    if gold % 2 == 0:
        recipe.append(gold // 2)
    pool: list[int] = []
    for x in recipe:
        if x > 0 and x != gold and x not in pool:
            pool.append(x)
    if len(pool) >= need:
        return rng.sample(pool, need)
    d = 3
    while len(pool) < need:
        for x in (gold + d, gold - d):
            if len(pool) < need and x > 0 and x != gold and x not in pool:
                pool.append(x)
        d += 1
    rng.shuffle(pool)
    return pool


# --------------------------------------------------------------------------------------------
# Generator
# --------------------------------------------------------------------------------------------


class GsmIsomorphGenerator(Generator):
    spec = FamilySpec(
        code="G25",
        name="gsm_isomorph",
        version=2,
        domain="reasoning",
        title="Fresh GSM-style word problems as 4- and 10-choice questions",
        skills=("arithmetic_word_problems", "multi_step_arithmetic"),
        regimes=("stress",),
        default_count=150,
    )

    # ---------------------------------------------------------------- world

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        name = self.spec.name
        k = 4 if index % 2 == 0 else 10
        slot = balanced_slot(name, index // 2, k, salt=f"gold{k}")
        kind = KINDS[balanced_slot(name, index, len(KINDS), salt="kind")]
        control = balanced_slot(name, index, 3, salt="control") == 0
        draw = getattr(self, f"_draw_{kind}")
        for _ in range(200):
            params, theme = draw(rng, control)
            world: dict[str, Any] = {"kind": kind, "params": params}
            gold = value(world)
            ok = gold.denominator == 1 and gold >= 1 and 2 <= steps(world) <= 8
            if ok and (not fired_traps(world)) == control:
                break
        else:  # pragma: no cover - the draws below always succeed well within the budget
            raise RuntimeError(f"{name}: no valid {kind} world at index {index}")
        world = {
            "kind": kind,
            "params": params,
            "surface": {
                "theme": theme,
                "names": rng.sample(NAMES, 5),
                "place": rng.choice(PLACES),
                "shop": rng.choice(SHOPS),
            },
            "n_options": k,
            "options": {},
        }
        others = distractors(int(gold), k - 1, rng)
        options: dict[str, int] = {}
        for i, letter in enumerate(LETTERS[:k]):
            options[letter] = int(gold) if i == slot else others.pop()
        world["options"] = options
        return world

    @staticmethod
    def _draw_rate(rng: random.Random, control: bool) -> tuple[dict[str, Any], int]:
        theme = rng.randrange(len(RATE_THEMES))
        while True:
            hours = rng.randint(2 if control else 1, 7)
            brk = rng.choice(BREAKS) if hours >= 2 and (control or rng.random() < 0.6) else 0
            if control:
                per, amount, share, other = 1, rng.randint(2, 30), (0, 1), 0
            else:
                per = rng.randint(2, 12)
                amount = rng.randint(5, 90)
                share = rng.choice(FRACS) if rng.random() < 0.7 else (0, 1)
                other = rng.randint(5, 90) if rng.random() < 0.35 else 0
                if other == amount:
                    continue
            made = Fraction(amount * (60 * hours - brk), per)
            left = made * (share[1] - share[0]) / share[1]
            if made.denominator == 1 and left.denominator == 1 and left >= 1 and made <= 6000:
                params = {
                    "amount": amount,
                    "per": per,
                    "hours": hours,
                    "brk": brk,
                    "share": list(share),
                    "other": other,
                }
                return params, theme

    @staticmethod
    def _draw_discount(rng: random.Random, control: bool) -> tuple[dict[str, Any], int]:
        while True:
            n_items = rng.randint(2, 3) if control else rng.randint(1, 3)
            chosen = rng.sample(range(len(SHOP_ITEMS)), n_items + 1)
            goods, spare = chosen[:-1], chosen[-1]
            if control:
                (d1, d2), with_paid, with_other = (rng.choice(D1S), 0), False, False
            else:
                d1, d2 = rng.choice(DISCOUNT_PAIRS) if rng.random() < 0.6 else (rng.choice(D1S), 0)
                with_paid = rng.random() < 0.5
                with_other = rng.random() < 0.35
            for _ in range(100):
                items = []
                for g in goods:
                    _, _, lo, hi = SHOP_ITEMS[g]
                    items.append([rng.randint(1, 4 if hi <= 60 else 2), rng.randint(lo, hi)])
                subtotal = sum(q * u for q, u in items)
                if subtotal * (100 - d1) * (100 - d2) % 10_000 == 0:
                    break
            else:
                continue
            break
        after = subtotal * (100 - d1) * (100 - d2) // 10_000
        paid = 0
        if with_paid:
            bills = [b for b in BILLS if b > after] + [(after // 100 + 1) * 100, (after // 100 + 2) * 100]
            bills = sorted({b for b in bills if b != 2 * after and b > after})
            paid = rng.choice(bills[:2])
        other = 0
        if with_other:
            _, _, lo, hi = SHOP_ITEMS[spare]
            other = rng.randint(lo, hi)
        params = {"items": items, "d1": d1, "d2": d2, "paid": paid, "other": other, "item_ids": goods}
        return params, spare

    @staticmethod
    def _draw_ages(rng: random.Random, control: bool) -> tuple[dict[str, Any], int]:
        while True:
            a = rng.randint(4, 16)
            mult = rng.randint(2, 4) if control or rng.random() < 0.8 else 1
            gap = rng.choice([g for g in range(-9, 15) if g != 0])
            ask = "sum" if mult > 1 and rng.random() < 0.45 else "c"
            anchor = a + rng.randint(22, 38) if rng.random() < 0.4 else 0
            if control:
                years, other = 0, 0
            else:
                years = rng.choice([y for y in range(-8, 13) if abs(y) >= 2]) if rng.random() < 0.8 else 0
                other = rng.randint(3, 60) if rng.random() < 0.35 else 0
                if other == a:
                    continue
            b, c = a * mult, a * mult + gap
            if min(a, b, c) + years >= 1 and c >= 1:
                params = {
                    "a": a,
                    "mult": mult,
                    "gap": gap,
                    "years": years,
                    "ask": ask,
                    "anchor": anchor,
                    "other": other,
                }
                return params, 0

    @staticmethod
    def _draw_work(rng: random.Random, control: bool) -> tuple[dict[str, Any], int]:
        theme = rng.randrange(len(WORK_THEMES))
        while True:
            crew = 1 if control else rng.choice([1, 2, 3, 4, 5, 6, 2, 3, 4])
            hours = rng.randint(2, 6)
            r2 = rng.randint(2, 16)  # per-worker hourly rate in halves
            new_crew = rng.choice([x for x in range(2, 10) if x != crew])
            gold = rng.randint(2, 12)
            if (crew * hours * r2) % 2 or (gold * new_crew * r2) % 2:
                continue
            rest = gold * new_crew * r2 // 2
            done = 0 if control or rng.random() < 0.4 else rng.randint(max(2, rest // 6), rest + rest // 2)
            other = 0 if control or rng.random() < 0.65 else rng.randint(5, max(6, rest - 1))
            if other and other in (done, rest):
                continue
            params = {
                "crew": crew,
                "hours": hours,
                "tasks": crew * hours * r2 // 2,
                "new_crew": new_crew,
                "target": rest + done,
                "done": done,
                "other": other,
            }
            return params, theme

    @staticmethod
    def _draw_mixture(rng: random.Random, control: bool) -> tuple[dict[str, Any], int]:
        theme = rng.randrange(len(MIX_THEMES))
        while True:
            if rng.random() < (0.85 if control else 0.6):
                rows, per_row = rng.randint(3, 30), rng.randint(8, 60)
            else:
                rows, per_row = 1, rng.randint(40, 3000)
            whole = rows * per_row
            pct = rng.choice(PCTS)
            if control:
                sub, ask, other = 100, "sub", 0
            else:
                sub = rng.choice(PCTS) if rng.random() < 0.75 else 100
                ask = "rest" if rng.random() < 0.4 else "sub"
                other = rng.randint(40, 3000) if rng.random() < 0.3 else 0
            if not 40 <= whole <= 3000 or whole * pct * sub % 10_000 or other == whole:
                continue
            params = {
                "rows": rows,
                "per_row": per_row,
                "pct": pct,
                "sub_pct": sub,
                "ask": ask,
                "other": other,
            }
            return params, theme

    @staticmethod
    def _draw_savings(rng: random.Random, control: bool) -> tuple[dict[str, Any], int]:
        while True:
            if control or rng.random() < 0.3:
                hours, wage = 1, rng.randint(20, 150)
            else:
                hours, wage = rng.randint(3, 25), rng.randint(12, 25)
            keep = rng.choice(KEEPS)
            weekly = Fraction(wage * hours * keep, 100)
            if weekly.denominator != 1 or not 10 <= weekly <= 400:
                continue
            gold = rng.randint(3, 20)
            saved = 0 if control or rng.random() < 0.4 else rng.randint(10, 300)
            other = 0 if control or rng.random() < 0.65 else rng.randint(10, 200)
            if other and other == saved:
                continue
            cost = gold * int(weekly) + saved
            n_goods = rng.randint(1, 3)
            if cost < 15 * n_goods:
                continue
            cuts = sorted(rng.sample(range(5, cost - 4), n_goods - 1)) if n_goods > 1 else []
            prices = [b - a for a, b in zip([0, *cuts], [*cuts, cost], strict=True)]
            if min(prices) < 5:
                continue
            params = {
                "wage": wage,
                "hours": hours,
                "keep": keep,
                "prices": prices,
                "saved": saved,
                "other": other,
            }
            return params, rng.randrange(len(HOURLY_JOBS) if hours > 1 else len(WEEKLY_JOBS))

    # ---------------------------------------------------------------- gold

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        gold = value(world)
        matches = [letter for letter, v in world["options"].items() if v == gold]
        if len(matches) != 1:
            raise ValueError(f"gold {gold} matches options {matches}")
        return {QID: matches[0]}

    def explain(self, world: dict[str, Any]) -> str | None:
        gold = value(world)
        letter = self.solve(world)[QID]
        p = world["params"]
        kind = world["kind"]
        if kind == "rate":
            num, den = p["share"]
            work = f"{p['amount']}/{p['per']} x (60x{p['hours']} - {p['brk']}) x {den - num}/{den}"
        elif kind == "discount":
            items = " + ".join(f"{q}x{u}" for q, u in p["items"])
            work = f"({items}) x {100 - p['d1']}% x {100 - p['d2']}%"
            if p["paid"]:
                work = f"{p['paid']} - {work}"
        elif kind == "ages":
            people = "B + C" if p["ask"] == "sum" else "C"
            work = f"a={p['a']}, B=a x {p['mult']}, C=B {p['gap']:+d}; {people} at {p['years']:+d} years"
        elif kind == "work":
            work = (
                f"({p['target']} - {p['done']}) / ({p['new_crew']} x {p['tasks']}/({p['crew']}x{p['hours']}))"
            )
        elif kind == "mixture":
            work = f"{p['rows']}x{p['per_row']} x {p['pct']}% x {p['sub_pct']}% ({p['ask']})"
        else:
            work = f"({' + '.join(map(str, p['prices']))} - {p['saved']}) / ({p['wage']}x{p['hours']} x {p['keep']}%)"
        fired = fired_traps(world)
        readers = naive(world)
        trap_text = "; ".join(f"{t} gives {readers[t]}" for t in fired) if fired else "control"
        return f"{kind}: {work} = {gold} (option {letter}); {trap_text}"

    # ---------------------------------------------------------------- rendering

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        facts, question = getattr(self, f"_text_{world['kind']}")(world, rng)
        state, fmt = self._wrap(world, facts, question, rng)
        traps = fired_traps(world)
        k = world["n_options"]
        difficulty = min(5, 1 + len(traps) + (steps(world) >= 4) + (k == 10))
        tags = ["isomorph:gsm8k", f"kind:{world['kind']}"]
        if not traps:
            tags.append(f"shape:{SHAPE[world['kind']]}")
        criteria = {letter: str(world["options"][letter]) for letter in LETTERS[:k]}
        return Rendered(
            request={
                "state": state,
                "questions": {QID: {"type": "choice", "instructions": INSTRUCTIONS, "criteria": criteria}},
            },
            format=fmt,
            difficulty=difficulty,
            traps=traps,
            control=not traps,
            tags=tags,
        )

    def _wrap(
        self, world: dict[str, Any], facts: list[str], question: str, rng: random.Random
    ) -> tuple[Any, Format]:
        s = world["surface"]
        if rng.random() < 0.3:
            facts = [rng.choice(FLAVOUR), *facts]
        text = " ".join([*facts, question])
        if world["kind"] == "discount" and len(world["params"]["items"]) > 1 and rng.random() < 0.35:
            return self._discount_receipt(world, rng), "table"
        roll = rng.random()
        if roll < 0.45:
            return text, "prose"
        if roll < 0.65:
            return {
                "worksheet": rng.choice(["Math practice", "Problem set", "Homework review", "Word problems"])
                + f", {s['place']} school board",
                "item": rng.randint(1, 30),
                "problem": text,
            }, "json"
        if roll < 0.82:
            sender = s["names"][4]
            subject = rng.choice(
                ["Homework question", "Stuck on number 4", "Can you check this?", "Math help"]
            )
            body = rng.choice(["Hi,", "Hello,", "Bonjour,"])
            outro = rng.choice(["Thanks!", "Thank you,", "Merci,"])
            return f"From: {sender}\nSubject: {subject}\n\n{body}\n\n{text}\n\n{outro}\n{sender}", "email"
        opener = rng.choice(
            ["Can you check this one?", "I'm stuck on this:", "Next one:", "Ok here's the problem"]
        )
        if rng.random() < 0.5:
            return [
                {"role": "student", "text": opener},
                {"role": "student", "text": " ".join(facts)},
                {"role": "student", "text": question},
            ], "messages"
        return [{"role": "student", "text": opener}, {"role": "student", "text": text}], "messages"

    # problem texts: each returns (fact sentences, question) -----------------------------------

    def _text_rate(self, world: dict[str, Any], rng: random.Random) -> tuple[list[str], str]:
        p, s = world["params"], world["surface"]
        subject, unit, verb, base, aside, kept = RATE_THEMES[s["theme"]]
        subject = subject.format(place=s["place"])
        amount, per, hours, brk = p["amount"], p["per"], p["hours"], p["brk"]
        if per == 1:
            rate = rng.choice(
                [
                    f"{_cap(subject)} {verb} {amount} {unit} per minute.",
                    f"Every minute, {subject} {verb} {amount} {unit}.",
                    f"Running flat out, {subject} {verb} {amount} {unit} a minute.",
                ]
            )
        else:
            rate = rng.choice(
                [
                    f"{_cap(subject)} {verb} {amount} {unit} every {per} minutes.",
                    f"Every {per} minutes, {subject} {verb} {amount} {unit}.",
                    f"It takes {subject} {per} minutes to {base} {amount} {unit}.",
                ]
            )
        steady = rng.choice(
            [
                "It keeps that same steady pace whenever it is running.",
                "Its pace never changes while it runs.",
                "It works at a constant rate.",
            ]
        )
        start = rng.randint(6, 11)
        day = rng.choice(["On Saturday", "On the day of the order", "On Tuesday", "Today"])
        if brk:
            window = rng.choice(
                [
                    f"{day} it runs from {start}:00 to {start + hours}:00, except for a {brk}-minute "
                    "cleaning stop when it is switched off.",
                    f"{day} it is switched on for {_plural(hours, 'hour', 'hours')}, but it sits idle for "
                    f"{brk} minutes of that time while a jam is cleared.",
                    f"{day} the shift is {_plural(hours, 'hour', 'hours')} long, and it is stopped "
                    f"for a {brk}-minute break during the shift.",
                ]
            )
        else:
            window = rng.choice(
                [
                    f"{day} it runs without a stop from {start}:00 to {start + hours}:00.",
                    f"{day} it runs for {_plural(hours, 'hour', 'hours')} straight.",
                ]
            )
        facts = [rate, steady, window]
        if p["other"]:
            per_text = "per minute" if per == 1 else f"every {per} minutes"
            facts.insert(
                0,
                rng.choice(
                    [
                        f"An older machine at the same site, which can {base} {p['other']} {unit} {per_text}, "
                        "has been out of service all week.",
                        f"Across the street, a rival business has a machine that {verb} {p['other']} {unit} "
                        f"{per_text}.",
                    ]
                ),
            )
        num, den = p["share"]
        if num:
            facts.append(f"{_cap(_frac_text(num, den, rng))} of the {unit} it produces that day {aside}.")
            question = rng.choice(
                [f"How many of that day's {unit} {kept}?", f"How many {unit} from that day {kept}?"]
            )
        else:
            question = rng.choice(
                [
                    f"How many {unit} does it {base} that day?",
                    f"How many {unit} does it {base} in total that day?",
                ]
            )
        return facts, question

    def _text_discount(self, world: dict[str, Any], rng: random.Random) -> tuple[list[str], str]:
        p, s = world["params"], world["surface"]
        who = s["names"][0]
        bits = []
        for (q, u), i in zip(p["items"], p["item_ids"], strict=True):
            one, many, _, _ = SHOP_ITEMS[i]
            bits.append(f"a {one} at ${u}" if q == 1 else f"{q} {many} at ${u} each")
        listing = bits[0] if len(bits) == 1 else ", ".join(bits[:-1]) + " and " + bits[-1]
        facts = [
            rng.choice(
                [
                    f"{who} is getting ready for a trip to {s['place']} and stops at {s['shop']}, where "
                    f"{who} picks out {listing}.",
                    f"At {s['shop']} in {s['place']}, {who} buys {listing}.",
                    f"{who} buys everything on a shopping list at {s['shop']}: {listing}.",
                ]
            )
        ]
        if p["other"]:
            spare = SHOP_ITEMS[s["theme"]][0]
            facts.append(
                rng.choice(
                    [
                        f"{who} also tries on a {spare} priced at ${p['other']} but puts it back on the shelf.",
                        f"A {spare} for ${p['other']} catches {who}'s eye, but {who} decides not to buy it.",
                    ]
                )
            )
        facts.append(
            rng.choice(
                [
                    f"Everything in the store is {p['d1']}% off this week.",
                    f"The store is running a {p['d1']}%-off sale on the whole purchase.",
                    f"At the till, the whole order gets {p['d1']}% off for the season-end sale.",
                ]
            )
        )
        if p["d2"]:
            facts.append(
                rng.choice(
                    [
                        f"{who}'s member card then takes another {p['d2']}% off the already reduced total.",
                        f"On top of that, a coupon gives an extra {p['d2']}% off the sale total.",
                        f"After the sale price is worked out, {who} uses a student discount of {p['d2']}% "
                        "on what is left to pay.",
                    ]
                )
            )
        facts.append(
            rng.choice(["Prices include tax.", "There is no sales tax to add.", "Tax is already included."])
        )
        if p["paid"]:
            facts.append(_payment(who, p["paid"], rng))
            question = rng.choice(
                [
                    f"How many dollars of change does {who} get back?",
                    f"How much change, in dollars, does {who} receive?",
                ]
            )
        else:
            question = rng.choice(
                [f"How many dollars does {who} pay in all?", f"What is {who}'s final bill, in dollars?"]
            )
        return facts, question

    def _discount_receipt(self, world: dict[str, Any], rng: random.Random) -> str:
        p, s = world["params"], world["surface"]
        who = s["names"][0]
        lines = [
            f"Order for {who}, {s['shop']} ({s['place']})",
            "",
            "| qty | item | unit price |",
            "|---|---|---|",
        ]
        for (q, u), i in zip(p["items"], p["item_ids"], strict=True):
            one, many, _, _ = SHOP_ITEMS[i]
            lines.append(f"| {q} | {one if q == 1 else many} | ${u} |")
        lines += ["", f"Sale: {p['d1']}% off the whole order."]
        if p["d2"]:
            lines.append(f"Member card: a further {p['d2']}% off the total after the sale discount.")
        lines.append("All prices include tax.")
        if p["other"]:
            spare = SHOP_ITEMS[s["theme"]][0]
            lines.append(f"Note: customer also asked about a {spare} (${p['other']}) but did not take it.")
        if p["paid"]:
            lines += ["", f"{_payment(who, p['paid'], rng)} How many dollars of change does {who} get?"]
        else:
            lines += ["", f"How many dollars does {who} pay in all?"]
        return "\n".join(lines)

    def _text_ages(self, world: dict[str, Any], rng: random.Random) -> tuple[list[str], str]:
        p, s = world["params"], world["surface"]
        a_name, b_name, c_name, d_name = s["names"][:4]
        facts: list[str] = []
        if p["anchor"]:
            parent = rng.choice(["mother", "father", "aunt"])
            facts.append(
                rng.choice(
                    [
                        f"{a_name}'s {parent} is {p['anchor']} years old and was {p['anchor'] - p['a']} when "
                        f"{a_name} was born.",
                        f"When {a_name} was born, {a_name}'s {parent} was {p['anchor'] - p['a']}; the {parent} "
                        f"is now {p['anchor']}.",
                    ]
                )
            )
        else:
            facts.append(
                rng.choice([f"{a_name} is {p['a']} years old.", f"{a_name} turned {p['a']} last month."])
            )
        gap = p["gap"]
        rel = f"{_plural(abs(gap), 'year', 'years')} {'older' if gap > 0 else 'younger'} than"
        if p["mult"] > 1:
            times = {2: "twice", 3: "three times", 4: "four times"}[p["mult"]]
            facts.append(
                rng.choice(
                    [f"{b_name} is {times} as old as {a_name}.", f"{b_name}'s age is {times} {a_name}'s age."]
                )
            )
            facts.append(f"{c_name} is {rel} {b_name}.")
        else:
            facts.append(f"{c_name} is {rel} {a_name}.")
        if p["other"]:
            facts.insert(
                rng.randint(1, len(facts)),
                rng.choice(
                    [
                        f"Their neighbour {d_name} is {p['other']}.",
                        f"{a_name}'s best friend {d_name} is {p['other']} years old.",
                    ]
                ),
            )
        y = p["years"]
        if y > 0:
            when = rng.choice([f"in {y} years", f"{y} years from now"])
        elif y < 0:
            when = f"{-y} years ago"
        else:
            when = "now"
        if p["ask"] == "sum":
            if y > 0:
                question = f"What will {b_name}'s and {c_name}'s ages add up to {when}?"
            elif y < 0:
                question = f"What was the sum of {b_name}'s and {c_name}'s ages {when}?"
            else:
                question = f"What is the sum of {b_name}'s and {c_name}'s ages right now?"
        elif y > 0:
            question = f"How old will {c_name} be {when}?"
        elif y < 0:
            question = f"How old was {c_name} {when}?"
        else:
            question = f"How old is {c_name} now?"
        return facts, question

    def _text_work(self, world: dict[str, Any], rng: random.Random) -> tuple[list[str], str]:
        p, s = world["params"], world["surface"]
        many, one, tasks, verb, setting = WORK_THEMES[s["theme"]]
        setting = setting.format(place=s["place"])
        hours = _plural(p["hours"], "hour", "hours")
        if p["crew"] == 1:
            first = rng.choice(
                [
                    f"Working alone {setting}, one {one} can {verb} {p['tasks']} {tasks} in {hours}.",
                    f"{_cap(setting)}, a single {one} takes {hours} to {verb} {p['tasks']} {tasks}.",
                ]
            )
        else:
            first = rng.choice(
                [
                    f"{_cap(setting)}, {p['crew']} {many} working together {verb} {p['tasks']} {tasks} in {hours}.",
                    f"It takes a team of {p['crew']} {many} {hours} to {verb} {p['tasks']} {tasks} {setting}.",
                ]
            )
        same = rng.choice(
            [
                f"Every {one} works at the same pace.",
                f"All the {many} work equally fast, and the pace never changes.",
            ]
        )
        facts = [first, same]
        if p["done"]:
            facts.append(
                rng.choice(
                    [
                        f"The goal is {p['target']} {tasks}, and {p['done']} are already done.",
                        f"They need {p['target']} {tasks} in all; {p['done']} were finished yesterday.",
                    ]
                )
            )
            goal = f"the remaining {tasks}"
        else:
            facts.append(f"The goal is {p['target']} {tasks}, and none are done yet.")
            goal = f"all {p['target']} {tasks}"
        if p["other"]:
            facts.insert(
                rng.randint(1, len(facts)),
                rng.choice(
                    [
                        f"A different group in another town finished {p['other']} {tasks} this week for its own project.",
                        f"Last year, a different crew managed {p['other']} {tasks} for an earlier project.",
                    ]
                ),
            )
        question = rng.choice(
            [
                f"If {p['new_crew']} {many} work on it together, how many hours will they need to {verb} {goal}?",
                f"How many hours will {p['new_crew']} {many}, working at that pace, take to {verb} {goal}?",
            ]
        )
        return facts, question

    def _text_mixture(self, world: dict[str, Any], rng: random.Random) -> tuple[list[str], str]:
        p, s = world["params"], world["surface"]
        t = MIX_THEMES[s["theme"]]
        if p["rows"] > 1:
            whole = t["rows"].format(place=s["place"], rows=p["rows"], per_row=p["per_row"])
        else:
            whole = t["flat"].format(place=s["place"], v=p["per_row"])
        noun, where = t["noun"], t["where"]
        facts = [_cap(whole) + "."]
        facts.append(
            rng.choice(
                [
                    f"Of the {noun} {where}, {_pct_text(p['pct'], rng)} {t['part']}.",
                    f"{_cap(_pct_text(p['pct'], rng))} of the {noun} {where} {t['part']}.",
                ]
            )
        )
        if p["sub_pct"] < 100:
            facts.append(
                rng.choice(
                    [
                        f"Of the {t['part_noun']}, {_pct_text(p['sub_pct'], rng)} {t['sub']}.",
                        f"Among the {t['part_noun']} only, {_pct_text(p['sub_pct'], rng)} {t['sub']}.",
                    ]
                )
            )
            target_noun = t["sub_noun"]
        else:
            target_noun = t["part_noun"]
        if p["other"]:
            facts.append(t["other"].format(other=p["other"]))
        if p["ask"] == "rest":
            question = rng.choice(
                [
                    f"How many of the {noun} {where} are not {target_noun}?",
                    f"Not counting the {target_noun}, how many {noun} are there {where}?",
                ]
            )
        else:
            question = rng.choice(
                [
                    f"How many of the {noun} {where} are {target_noun}?",
                    f"How many {target_noun} are there {where}?",
                ]
            )
        return facts, question

    def _text_savings(self, world: dict[str, Any], rng: random.Random) -> tuple[list[str], str]:
        p, s = world["params"], world["surface"]
        who, sib = s["names"][0], s["names"][1]
        used: list[str] = []
        for x in p["prices"]:
            band = GOODS[0 if x < 100 else 1 if x < 400 else 2]
            used.append(rng.choice([g for g in band if g not in used]))
        goods = used
        bits = [f"{g} for ${x}" for g, x in zip(goods, p["prices"], strict=True)]
        listing = bits[0] if len(bits) == 1 else ", ".join(bits[:-1]) + " and " + bits[-1]
        facts = [rng.choice([f"{who} is saving up for {listing}.", f"{who} wants to buy {listing}."])]
        if p["hours"] > 1:
            job = HOURLY_JOBS[s["theme"]].format(place=s["place"])
            facts.append(
                rng.choice(
                    [
                        f"{who} {job} for ${p['wage']} an hour, {p['hours']} hours every week.",
                        f"Every week {who} {job}, putting in {p['hours']} hours at ${p['wage']} per hour.",
                    ]
                )
            )
        else:
            job = WEEKLY_JOBS[s["theme"]].format(place=s["place"])
            facts.append(f"{who} {job} and earns ${p['wage']} each week.")
        if p["keep"] == 100:
            facts.append(
                rng.choice(
                    [f"All of {who}'s pay goes into savings.", f"{who} saves every dollar of that pay."]
                )
            )
        else:
            facts.append(
                rng.choice(
                    [
                        f"{who} puts {_pct_text(p['keep'], rng)} of each week's pay into savings and spends the rest.",
                        f"Each week, {_pct_text(p['keep'], rng)} of {who}'s pay is set aside for the purchase.",
                    ]
                )
            )
        if p["saved"]:
            facts.insert(
                1,
                rng.choice(
                    [
                        f"{who} already has ${p['saved']} saved.",
                        f"There is ${p['saved']} in {who}'s savings so far.",
                    ]
                ),
            )
        if p["other"]:
            facts.insert(
                rng.randint(1, len(facts)),
                rng.choice(
                    [
                        f"{who}'s cousin {sib} has ${p['other']} put away for a trip of their own.",
                        f"{sib}, a friend from school, has saved ${p['other']} for a phone.",
                    ]
                ),
            )
        question = rng.choice(
            [
                f"How many weeks of saving will it take before {who} has exactly enough to buy everything?",
                f"After how many weeks will {who}'s savings first cover the full cost?",
            ]
        )
        return facts, question


GENERATOR = GsmIsomorphGenerator()
