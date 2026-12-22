"""G27 `everyday_money`: unit prices, stacked discounts, bill splits with Québec tax and tip, bulk deals.

Every world is one of four kinds (``unit_price``, ``discount``, ``split``, ``bulk``) and asks a
choice question, a noul question, or both. All money is integer cents; every rounding is to the
nearest cent with half a cent rounding up, computed exactly. Gold rules are in
``specs/families/everyday_money.md``.

Labels are fixed first with :func:`balanced_slot` (kind, question plan, noul truth, the choice
gold's sorted rank and the control intent each have their own salt). The scenario is then drawn
and the labels are imposed by construction: the noul threshold is placed on the right side of the
computed value, and option ids are assigned so the gold lands at the chosen rank. Retries only
redraw scenario details (to make the kind's trap fire, or not fire for a control); they never
change a label.
"""

from __future__ import annotations

import math
import random
from decimal import Decimal
from fractions import Fraction
from typing import Any

from s1bench.gens.base import FamilySpec, Generator, Rendered, balanced_slot
from s1bench.schema import Answer, Format, Regime

# --------------------------------------------------------------------------------------------
# Money arithmetic (exact; integer cents)
# --------------------------------------------------------------------------------------------

GST = Fraction(Decimal("5")) / 100
QST = Fraction(Decimal("9.975")) / 100
KINDS = ("unit_price", "discount", "split", "bulk")
CHOICE_ID = {"unit_price": "best", "discount": "deal", "split": "share", "bulk": "store"}
NOUL_ID = {"unit_price": "pair", "discount": "total", "split": "owe", "bulk": "cost"}
TRAP = {
    "unit_price": "biggest_pack_not_cheapest",
    "discount": "percent_of_percent",
    "split": "tip_on_tax",
    "bulk": "bulk_deal_bait",
}
TRAPS = tuple(TRAP.values())
PLANS = (("choice",), ("noul",), ("choice", "noul"))
CMPS = ("gt", "ge", "lt", "le")
CMP_WORD = {"gt": "more than", "ge": "at least", "lt": "less than", "le": "at most"}
CONVERSE = {"gt": "lt", "ge": "le", "lt": "gt", "le": "ge"}


def rh(x: Fraction | int) -> int:
    """Round a non-negative amount of cents to a whole cent, half a cent rounding up."""
    return math.floor(Fraction(x) + Fraction(1, 2))


def taxes(p: int) -> tuple[int, int]:
    """GST and QST on a pre-tax amount, each rounded to the cent."""
    return rh(p * GST), rh(p * QST)


def with_tax(p: int) -> int:
    g, q = taxes(p)
    return p + g + q


def compare(cmp: str, a: int, b: int) -> bool:
    return {"gt": a > b, "ge": a >= b, "lt": a < b, "le": a <= b}[cmp]


def qty_of(opt: dict[str, Any]) -> int:
    return opt["count"] * opt["size_base"]


def unit_price(opt: dict[str, Any], basis: int) -> Fraction:
    """Exact cents per ``basis`` base units (g or mL)."""
    return Fraction(opt["price_cents"] * basis, qty_of(opt))


def disc_final(opt: dict[str, Any], naive: bool = False) -> int:
    p = opt["list_cents"]
    if naive and len(opt["percents"]) > 1:
        p -= rh(Fraction(p * sum(opt["percents"]), 100))
    else:
        for pct in opt["percents"]:
            p -= rh(Fraction(p * pct, 100))
    coupon = opt["coupon_cents"]
    if coupon and opt["coupon_when"] == "before_tax":
        return with_tax(p - coupon)
    return with_tax(p) - coupon


def disc_full(opt: dict[str, Any]) -> int:
    return with_tax(opt["list_cents"])


def split_parts(data: dict[str, Any], tip_mode: str | None = None) -> dict[str, int]:
    """The subject's pre-tax share, taxes, tip and total; ``tip_mode`` overrides the stated basis."""
    people = data["people"]
    own = sum(i["price_cents"] for i in data["items"] if i["who"] == data["subject"])
    shared = sum(i["price_cents"] for i in data["items"] if i["who"] == "shared")
    p = rh(own + Fraction(shared, len(people)))
    g, q = taxes(p)
    mode = tip_mode or data["tip_mode"]
    if mode == "pre_tax":
        tip = rh(Fraction(p * data["tip_pct"], 100))
    elif mode == "post_tax":
        tip = rh(Fraction((p + g + q) * data["tip_pct"], 100))
    else:
        tip = data["tip_flat_cents"]
    return {"share": p, "gst": g, "qst": q, "tip": tip, "total": p + g + q + tip}


def split_owed(data: dict[str, Any], naive: bool = False) -> int:
    mode = data["tip_mode"]
    if naive and mode != "flat":
        mode = "post_tax" if mode == "pre_tax" else "pre_tax"
    return split_parts(data, mode)["total"]


def bulk_cost(opt: dict[str, Any], qty: int, rule: str, naive: bool = False) -> int:
    deal = opt["deal"]
    if deal is None:
        return qty * opt["regular_cents"]
    k, d = deal["k"], deal["price_cents"]
    if rule == "any" or naive:
        return rh(Fraction(qty * d, k))
    return (qty // k) * d + (qty % k) * opt["regular_cents"]


def option_values(world: dict[str, Any], naive: bool = False) -> dict[str, Fraction]:
    """Per choice option, the value to minimise (unit_price, discount, bulk)."""
    kind, data = world["kind"], world["data"]
    if kind == "unit_price":
        if naive:  # the biggest pack is assumed cheapest per unit
            return {o["id"]: Fraction(-qty_of(o)) for o in data["options"]}
        return {o["id"]: unit_price(o, data["basis"]) for o in data["options"]}
    if kind == "discount":
        return {o["id"]: Fraction(disc_final(o, naive)) for o in data["options"]}
    return {o["id"]: Fraction(bulk_cost(o, data["qty"], data["rule"], naive)) for o in data["options"]}


def choice_gold(world: dict[str, Any], naive: bool = False) -> str:
    kind, data = world["kind"], world["data"]
    if kind == "split":
        owed = split_owed(data, naive)
        for o in data["options"]:
            if o["amount_cents"] == owed:
                return o["id"]
        return choice_gold(world)  # the naive amount is not offered: no different pick
    values = option_values(world, naive)
    if kind == "unit_price" and not naive:
        qty = {o["id"]: qty_of(o) for o in data["options"]}
        return min(values, key=lambda i: (values[i], qty[i], i))
    return min(values, key=lambda i: (values[i], i))


def subject_value(world: dict[str, Any], naive: bool = False) -> int:
    """The amount a threshold noul compares (discount, split, bulk)."""
    kind, data, check = world["kind"], world["data"], world["check"]
    if kind == "split":
        return split_owed(data, naive)
    opt = next(o for o in data["options"] if o["id"] == check["subject"])
    if kind == "discount":
        final = disc_final(opt, naive)
        return disc_full(opt) - final if check["measure"] == "saving" else final
    cost = bulk_cost(opt, data["qty"], data["rule"], naive)
    if check["measure"] == "saving":
        return data["qty"] * opt["regular_cents"] - cost
    return cost


def evaluate(world: dict[str, Any], naive: bool = False) -> dict[str, Answer]:
    kind = world["kind"]
    gold: dict[str, Answer] = {}
    for qid in world["questions"]:
        if qid == CHOICE_ID[kind]:
            gold[qid] = choice_gold(world, naive)
        elif kind == "unit_price":
            data, check = world["data"], world["check"]
            opts = {o["id"]: o for o in data["options"]}
            first, second = opts[check["first"]], opts[check["second"]]
            if naive:
                gold[qid] = qty_of(first) > qty_of(second)
            else:
                gold[qid] = unit_price(first, data["basis"]) < unit_price(second, data["basis"])
        else:
            check = world["check"]
            gold[qid] = compare(check["cmp"], subject_value(world, naive), check["threshold_cents"])
    return gold


def fired_traps(world: dict[str, Any], regime: str) -> list[str]:
    """The kind's trap fires when its naive reading changes an asked answer in this rendering.

    Fair discount and bulk states give every total precomputed, so their traps cannot fire there.
    Fair unit-price states still show every pack size beside the unit prices, and fair split states
    show the subject's total under both tip bases, so those traps survive in fair.
    """
    kind = world["kind"]
    if regime == "fair" and kind in ("discount", "bulk"):
        return []
    return [TRAP[kind]] if evaluate(world, naive=True) != evaluate(world) else []


def shape_present(world: dict[str, Any]) -> bool:
    kind, data = world["kind"], world["data"]
    if kind == "unit_price":
        return True
    if kind == "discount":
        return any(len(o["percents"]) > 1 for o in data["options"])
    if kind == "split":
        return data["tip_mode"] != "flat"
    return any(o["deal"] for o in data["options"])


# --------------------------------------------------------------------------------------------
# Vocabulary (fictional brands, stores and venues; Québec place names)
# --------------------------------------------------------------------------------------------

PEOPLE = [
    "Sam", "Léa", "Mathis", "Chloé", "Noah", "Florence", "Zoé", "Félix", "Rosalie", "Émile",
    "Juliette", "Thomas", "Maëlle", "Olivier", "Camille", "Jacob", "Alice", "Xavier", "Béatrice",
    "Gabriel", "Laurence", "Antoine", "Mia", "Raphaël",
]  # fmt: skip
BRANDS = [
    "Ferme Beaulieu", "Délices du Fjord", "Marque Boréale", "Signature Nordet", "Vallée Verte",
    "Maison Lanaudière", "Coop Pommeraie", "Choix Laurentien", "Rivière-Rouge", "Terre de Charlevoix",
    "Cap-Diamant", "Bonne Mesure", "Sélection Matapédia", "Les Prés d'Abitibi",
]  # fmt: skip
GROCERS = [
    "Marché Fortin (Lévis)", "Épicerie du Coteau (Valleyfield)", "Provisions Lac-Beauport",
    "Supermarché Boréal (Saguenay)", "Marché Val-Bélair", "Épicerie Kamouraska",
    "Coop Haute-Matawinie", "Alimentation Rivière-Ouelle", "Marché Sainte-Foy Express",
    "Épicerie Chez Gaby (Granby)",
]  # fmt: skip
SHOPS = [
    "Sport Laurentides (Saint-Sauveur)", "Boutique Rive-Sud (Longueuil)", "Chaussures Saguenay",
    "Quincaillerie Matane", "Électro Mauricie (Shawinigan)", "Maison Chaudière (Lévis)",
    "Plein Air Charlevoix", "Entrepôt Drummond", "Magasin Général Bic", "Outillage Beauce",
]  # fmt: skip
VENUES = [
    "Bistro Le Fanal (Trois-Rivières)", "Brasserie du Quai (Rimouski)", "Café Saint-Roch (Québec)",
    "Resto La Grange (Sherbrooke)", "Chez Ti-Paul (Gaspé)", "Taverne des Forges", "Bistro Côte-Nord (Baie-Comeau)",
    "La Cantine de Lévis", "Le Petit Rang (Kamouraska)", "Pub Saint-Élie (Rouyn-Noranda)",
]  # fmt: skip
MAINS = [
    ("tourtière", 1650, 2400), ("poutine galvaude", 1400, 1900), ("fish and chips", 1800, 2600),
    ("braised short rib", 2800, 3900), ("mushroom risotto", 2100, 2900), ("duck confit", 2900, 3800),
    ("smoked meat sandwich", 1600, 2200), ("pad thai", 1700, 2300), ("burger and fries", 1700, 2400),
    ("pasta carbonara", 1900, 2700), ("trout fillet", 2600, 3400), ("pea soup and bread", 900, 1300),
]  # fmt: skip
DRINKS = [
    ("draft beer", 700, 950), ("glass of cider", 800, 1100), ("sparkling water", 350, 550),
    ("glass of red wine", 1000, 1500), ("espresso", 300, 450), ("iced tea", 400, 550),
]  # fmt: skip
SHARED = [
    ("nachos to share", 1400, 1900), ("bottle of wine", 4200, 6800), ("cheese plate", 1800, 2800),
    ("fries basket", 800, 1200), ("dessert platter", 1600, 2400), ("pitcher of beer", 2200, 3000),
]  # fmt: skip
# name, base unit, basis (base units), container, sizes (base units), counts, unit price range (cents per basis)
PRODUCTS: list[tuple[str, str, int, str, list[int], list[int], tuple[int, int]]] = [
    ("ground coffee", "g", 100, "bag", [250, 340, 454, 700, 900, 1000], [1, 2], (150, 340)),
    ("olive oil", "mL", 1000, "bottle", [500, 750, 1000, 2000, 3000], [1], (900, 2300)),
    ("basmati rice", "g", 1000, "bag", [900, 1000, 2000, 4500, 8000], [1], (300, 900)),
    ("sparkling water", "mL", 1000, "pack", [355, 500, 1000, 2000], [1, 6, 12, 24], (90, 300)),
    ("Greek yogurt", "g", 100, "tub", [100, 175, 500, 650, 750], [1, 4, 6, 12], (60, 180)),
    ("laundry detergent", "mL", 1000, "jug", [1000, 1470, 2950, 4430, 5000], [1], (300, 900)),
    ("rolled oats", "g", 1000, "box", [500, 1000, 1350, 2250, 5000], [1], (250, 700)),
    ("maple syrup", "mL", 100, "can", [250, 540, 1000, 4000], [1], (180, 400)),
    ("peanut butter", "g", 100, "jar", [500, 750, 1000, 2000], [1, 2], (70, 180)),
    ("dish soap", "mL", 100, "bottle", [450, 740, 1180, 1500], [1, 2], (30, 90)),
]
DISC_ITEMS = [
    ("pair of winter boots", 9000, 24000), ("cordless drill", 8000, 22000), ("rain jacket", 7000, 18000),
    ("coffee maker", 6000, 20000), ("pair of hockey skates", 12000, 32000), ("snowshoe set", 9000, 21000),
    ("hiking backpack", 5000, 15000), ("stand mixer", 20000, 45000), ("robot vacuum", 18000, 42000),
    ("down sleeping bag", 11000, 26000),
]  # fmt: skip
BULK_ITEMS = [
    ("cans of diced tomatoes", "can", 149, 299), ("cups of yogurt", "cup", 99, 189),
    ("avocados", "avocado", 129, 249), ("boxes of pasta", "box", 199, 349),
    ("cartons of oat milk", "carton", 349, 549), ("bags of frozen peas", "bag", 249, 449),
    ("loaves of bread", "loaf", 299, 499), ("tins of tuna", "tin", 179, 329),
    ("bottles of kombucha", "bottle", 299, 449), ("blocks of cheddar", "block", 549, 899),
]  # fmt: skip
ID_POOLS = [
    ["A", "B", "C", "D", "E", "F", "G", "H"],
    ["K", "L", "M", "N", "P", "Q", "R", "S"],
    ["ba", "de", "fi", "ko", "lu", "ma", "ni", "po", "ru", "sa", "te", "vo"],
    ["opt1", "opt2", "opt3", "opt4", "opt5", "opt6", "opt7", "opt8"],
]


# --------------------------------------------------------------------------------------------
# Formatting
# --------------------------------------------------------------------------------------------


def money(cents: int, style: str = "en") -> str:
    whole, part = divmod(cents, 100)
    if style == "fr":
        return f"{whole:,}".replace(",", " ") + f",{part:02d} $"
    return f"${whole:,}.{part:02d}"


def money_q(cents: int) -> str:
    """Thresholds in questions: whole dollars without cents."""
    return f"${cents // 100:,}" if cents % 100 == 0 else money(cents)


def unit_money(up: Fraction, style: str = "en") -> str:
    return money(rh(up), style)


def basis_text(unit: str, basis: int) -> str:
    if basis == 1000:
        return "kg" if unit == "g" else "L"
    return f"{basis} {unit}"


def size_text(size_base: int, unit: str, big: bool) -> str:
    if big and size_base >= 1000:
        value = Decimal(size_base) / 1000
        text = f"{value.normalize():f}"
        return f"{text} {'kg' if unit == 'g' else 'L'}"
    return f"{size_base} {unit}"


def pack_text(opt: dict[str, Any], unit: str, container: str) -> str:
    size = size_text(opt["size_base"], unit, opt["big_unit"])
    if opt["count"] == 1:
        return f"{size} {container}"
    return f"{opt['count']} × {size}"


def pct_text(percents: list[int]) -> str:
    if not percents:
        return "no percentage discount"
    if len(percents) == 1:
        return f"{percents[0]}% off"
    return f"{percents[0]}% off, then an extra {percents[1]}% off the reduced price"


def coupon_text(opt: dict[str, Any], style: str) -> str:
    if not opt["coupon_cents"]:
        return "no coupon"
    when = "before tax" if opt["coupon_when"] == "before_tax" else "after tax"
    return f"a {money(opt['coupon_cents'], style)} coupon applied {when}"


def deal_text(opt: dict[str, Any], style: str) -> str:
    deal = opt["deal"]
    if deal is None:
        return "no multi-buy offer"
    return f"{deal['k']} for {money(deal['price_cents'], style)}"


ROUNDING = [
    "Every amount is rounded to the nearest cent; half a cent rounds up.",
    "Round each computed amount to the nearest cent (half a cent rounds up).",
    "All rounding is to the nearest cent, with exactly half a cent rounded up.",
]
TAX_RULE = [
    "Québec sales tax: GST 5% and QST 9.975%, each computed on the pre-tax amount and rounded to the cent separately.",
    "Taxes are GST (5%) and QST (9.975%); each is applied to the pre-tax amount and rounded to the cent on its own.",
    "Add GST at 5% and QST at 9.975%, both calculated on the amount before tax, each rounded to the cent.",
]


# --------------------------------------------------------------------------------------------
# Construction helpers
# --------------------------------------------------------------------------------------------


def assign_ids(rng: random.Random, n: int, gold_index: int, rank: int) -> list[str]:
    """Ids for ``n`` options (in option order) so the gold sorts at ``rank``."""
    ids = sorted(rng.sample(rng.choice(ID_POOLS), n))
    rest = [i for k, i in enumerate(ids) if k != rank]
    rng.shuffle(rest)
    out: list[str] = []
    for k in range(n):
        out.append(ids[rank] if k == gold_index else rest.pop())
    return out


def pick_threshold(rng: random.Random, v: int, vn: int, truth: bool, fire: bool) -> tuple[str, int] | None:
    """A comparator and threshold (cents) with ``compare(v) == truth`` and the naive value ``vn``
    giving the other answer exactly when ``fire``. Prefers round thresholds near ``v``."""
    cmps = list(CMPS)
    rng.shuffle(cmps)
    for cmp in cmps:
        span = max(400, v // 5)
        lo, hi = max(1, v - span), v + span

        def ok(x: int, cmp: str = cmp) -> bool:
            return compare(cmp, v, x) == truth and (compare(cmp, vn, x) != truth) == fire

        if v >= 1 and rng.random() < 0.12 and ok(v):
            return cmp, v
        for step in (100, 50, 25, 5, 1):
            start = -(-lo // step) * step
            cands = [x for x in range(start, hi + 1, step) if ok(x)]
            if cands:
                cands.sort(key=lambda x: (abs(x - v), x))
                pool = cands[:4] if rng.random() < 0.6 else cands[:40]
                return cmp, rng.choice(pool)
    return None


def nice_price(x: float, ending: str = "9") -> int:
    """A shelf price near ``x`` cents ending in .x9 (or .x5, .00)."""
    if ending == "0":
        return max(100, round(x / 100) * 100)
    if ending == "5":
        return max(95, round(x / 10) * 10 - 5)
    return max(99, round(x / 10) * 10 - 1)


# --------------------------------------------------------------------------------------------
# Generator
# --------------------------------------------------------------------------------------------


class EverydayMoneyGenerator(Generator):
    spec = FamilySpec(
        code="G27",
        name="everyday_money",
        version=1,
        domain="everyday",
        title="Unit prices, stacked discounts, bill splits with tax and tip, bulk deals",
        skills=("money_arithmetic", "rounding"),
        default_count=225,
    )

    # ---------------------------------------------------------------- world

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        name = self.spec.name
        kind = KINDS[balanced_slot(name, index, len(KINDS), salt="kind")]
        plan = PLANS[balanced_slot(name, index, len(PLANS), salt="plan")]
        truth = balanced_slot(name, index, 2, salt="truth") == 0
        rank60 = balanced_slot(name, index, 60, salt="rank")
        control = balanced_slot(name, index, 20, salt="control") < 7
        labels = {"plan": plan, "truth": truth, "rank60": rank60, "control": control}
        draw = {
            "unit_price": self._draw_unit,
            "discount": self._draw_discount,
            "split": self._draw_split,
            "bulk": self._draw_bulk,
        }[kind]
        for _attempt in range(600):
            world = draw(rng, labels)
            if world is None:
                continue
            world["style"] = {
                "q": rng.randrange(3),
                "rules": rng.randrange(3),
                "fair": rng.choice(["prose", "json", "table"]),
                "stress": rng.choice(["json", "table", "log", "messages", "email"]),
                "money": "fr" if rng.random() < 0.3 else "en",
                "inv": rng.random() < 0.5,
            }
            self._check_labels(world, labels)
            return world
        raise RuntimeError(f"{name}: no {kind} world for index {index}")

    def _questions_for(self, kind: str, plan: tuple[str, ...]) -> list[str]:
        return [CHOICE_ID[kind] if p == "choice" else NOUL_ID[kind] for p in plan]

    @staticmethod
    def _rank(labels: dict[str, Any], n: int) -> int:
        return labels["rank60"] * n // 60

    def _check_labels(self, world: dict[str, Any], labels: dict[str, Any]) -> None:
        gold = evaluate(world)
        kind = world["kind"]
        fired = bool(fired_traps(world, "stress"))
        assert fired != labels["control"], (kind, labels, world)
        if NOUL_ID[kind] in gold:
            assert gold[NOUL_ID[kind]] == labels["truth"]
        cq = CHOICE_ID[kind]
        if cq in gold:
            ids = sorted(self._option_ids(world))
            assert ids.index(str(gold[cq])) == self._rank(labels, len(ids))

    @staticmethod
    def _option_ids(world: dict[str, Any]) -> list[str]:
        return [o["id"] for o in world["data"]["options"]]

    @staticmethod
    def _targets(rng: random.Random, plan: tuple[str, ...], control: bool) -> tuple[bool, bool]:
        """(choice should fire, noul should fire) for a non-control world: at least one fires."""
        if control:
            return False, False
        if plan == ("choice",):
            return True, False
        if plan == ("noul",):
            return False, True
        return rng.choice([(True, False), (False, True), (True, True)])

    # unit price -----------------------------------------------------------------------------

    def _draw_unit(self, rng: random.Random, labels: dict[str, Any]) -> dict[str, Any] | None:
        plan, control = labels["plan"], labels["control"]
        product, unit, basis, container, sizes, counts, (u_lo, u_hi) = rng.choice(PRODUCTS)
        n = rng.randint(3, 5)
        configs = {(c, s): c * s for c in counts for s in sizes if c == 1 or s <= 750}
        by_qty: dict[int, tuple[int, int]] = {}
        for cfg, q in sorted(configs.items()):
            by_qty.setdefault(q, cfg)
        if len(by_qty) < n:
            return None
        chosen = rng.sample(sorted(by_qty), n)
        chosen.sort()
        biggest = n - 1
        choice_fire, noul_fire = self._targets(rng, plan, control)
        # the gold (lowest unit price) is the biggest pack exactly when nothing should fire on it
        need_small_gold = choice_fire or (noul_fire and "choice" not in plan)
        gold_index = rng.randrange(n - 1) if need_small_gold else biggest
        u = rng.randint(u_lo, u_hi)
        options = []
        brands = rng.sample(BRANDS, n)
        for k, q in enumerate(chosen):
            count, size = by_qty[q]
            if k == gold_index:
                mult = 1.0
            elif k == biggest and need_small_gold:
                mult = 1 + rng.uniform(0.02, 0.10)
            else:
                mult = 1 + rng.uniform(0.04, 0.40)
            price = nice_price(u * mult * q / basis, rng.choice("99905"))
            options.append(
                {
                    "id": "",
                    "brand": brands[k],
                    "count": count,
                    "size_base": size,
                    "big_unit": size >= 1000 and rng.random() < 0.6,
                    "price_cents": price,
                }
            )
        ups = [unit_price(o, basis) for o in options]
        shown = [rh(x) for x in ups]
        if len(set(shown)) < n or min(range(n), key=lambda k: ups[k]) != gold_index:
            return None
        if (gold_index == biggest) == need_small_gold:
            return None
        world: dict[str, Any] = {
            "kind": "unit_price",
            "questions": self._questions_for("unit_price", plan),
            "data": {
                "product": product,
                "unit": unit,
                "basis": basis,
                "container": container,
                "store": rng.choice(GROCERS),
                "shopper": rng.choice(PEOPLE),
                "options": options,
            },
            "check": None,
        }
        order = list(range(n))
        rng.shuffle(order)
        world["data"]["options"] = [options[k] for k in order]
        gold_pos = order.index(gold_index)
        ids = assign_ids(rng, n, gold_pos, self._rank(labels, n))
        for o, i in zip(world["data"]["options"], ids, strict=True):
            o["id"] = i
        if "noul" in plan:
            opts = world["data"]["options"]
            pairs = []
            for a in range(n):
                for b in range(n):
                    if a == b:
                        continue
                    big, small = (a, b) if qty_of(opts[a]) > qty_of(opts[b]) else (b, a)
                    bigger_pricier = unit_price(opts[big], basis) > unit_price(opts[small], basis)
                    if bigger_pricier == noul_fire:
                        pairs.append((a, b))
            if not pairs:
                return None
            a, b = rng.choice(pairs)
            a_cheaper = unit_price(opts[a], basis) < unit_price(opts[b], basis)
            first, second = (a, b) if a_cheaper == labels["truth"] else (b, a)
            world["check"] = {"first": opts[first]["id"], "second": opts[second]["id"]}
        return world

    # discount -------------------------------------------------------------------------------

    def _disc_offer(self, rng: random.Random, list_cents: int, stacked: bool | None) -> dict[str, Any]:
        roll = rng.random()
        if stacked is None:
            stacked = roll < 0.35
        if stacked:
            percents = [rng.choice([15, 20, 25, 30, 35, 40, 50]), rng.choice([5, 10, 15, 20, 25])]
        elif roll < 0.85:
            percents = [rng.choice([10, 15, 20, 25, 30, 35, 40, 45])]
        else:
            percents = []
        coupon = 0 if rng.random() < 0.45 else rng.choice([500, 1000, 1500, 2000, 2500])
        coupon = min(coupon, list_cents // 4 // 500 * 500)
        return {
            "id": "",
            "store": "",
            "list_cents": list_cents,
            "percents": percents,
            "coupon_cents": coupon,
            "coupon_when": rng.choice(["before_tax", "after_tax"]),
        }

    def _draw_discount(self, rng: random.Random, labels: dict[str, Any]) -> dict[str, Any] | None:
        plan, control, truth = labels["plan"], labels["control"], labels["truth"]
        item, lo, hi = rng.choice(DISC_ITEMS)
        base = rng.randint(lo, hi)
        n = rng.randint(2, 4)
        choice_fire, noul_fire = self._targets(rng, plan, control)
        offers = []
        for _ in range(n):
            lst = nice_price(base * rng.uniform(0.9, 1.15), rng.choice("990"))
            offers.append(self._disc_offer(rng, lst, None))
        if choice_fire:
            # A stacked offer whose naive (summed) discount looks cheapest; B truly cheaper
            a = self._disc_offer(rng, offers[0]["list_cents"], True)
            a["coupon_cents"] = 0
            p1, p2 = a["percents"]
            f_true = (1 - p1 / 100) * (1 - p2 / 100)
            f_naive = 1 - (p1 + p2) / 100
            q = rng.choice([10, 15, 20, 25, 30, 35, 40, 45])
            target = f_naive + (f_true - f_naive) * rng.uniform(0.2, 0.8)
            b = self._disc_offer(rng, nice_price(a["list_cents"] * target / (1 - q / 100), "9"), False)
            b["percents"], b["coupon_cents"] = [q], 0
            offers[0], offers[1 % n] = a, b
            if n == 2:
                offers = [a, b]
        if noul_fire and not any(len(o["percents"]) > 1 for o in offers):
            offers[rng.randrange(n)] = self._disc_offer(rng, offers[0]["list_cents"], True)
        finals = [disc_final(o) for o in offers]
        if min(finals) <= 0 or len(set(finals)) < n:
            return None
        stores = rng.sample(SHOPS, n)
        for o, s in zip(offers, stores, strict=True):
            o["store"] = s
        world: dict[str, Any] = {
            "kind": "discount",
            "questions": self._questions_for("discount", plan),
            "data": {"item": item, "buyer": rng.choice(PEOPLE), "options": offers},
            "check": None,
        }
        gold_index = finals.index(min(finals))
        ids = assign_ids(rng, n, gold_index, self._rank(labels, n))
        for o, i in zip(offers, ids, strict=True):
            o["id"] = i
        if "choice" in plan and (choice_gold(world, True) != choice_gold(world)) != choice_fire:
            return None
        if "noul" in plan:
            pool = [o for o in offers if len(o["percents"]) > 1] if noul_fire else offers
            subject = rng.choice(pool)
            measure = rng.choice(["total", "saving"])
            world["check"] = {"subject": subject["id"], "measure": measure, "cmp": "", "threshold_cents": 0}
            if not self._place_threshold(rng, world, truth, noul_fire):
                return None
        return world

    def _place_threshold(self, rng: random.Random, world: dict[str, Any], truth: bool, fire: bool) -> bool:
        v, vn = subject_value(world), subject_value(world, naive=True)
        picked = pick_threshold(rng, v, vn, truth, fire)
        if picked is None:
            return False
        world["check"]["cmp"], world["check"]["threshold_cents"] = picked
        return True

    # split ----------------------------------------------------------------------------------

    def _draw_split(self, rng: random.Random, labels: dict[str, Any]) -> dict[str, Any] | None:
        plan, control, truth = labels["plan"], labels["control"], labels["truth"]
        n = rng.randint(2, 5)
        people = rng.sample(PEOPLE, n)
        subject = rng.choice(people)
        items = []
        for person in people:
            name, lo, hi = rng.choice(MAINS)
            items.append(
                {
                    "name": name,
                    "price_cents": nice_price(rng.randint(lo, hi), "05"[rng.randrange(2)]),
                    "who": person,
                }
            )
            for _ in range(rng.choice([0, 1, 1, 2])):
                name, lo, hi = rng.choice(DRINKS)
                items.append(
                    {"name": name, "price_cents": nice_price(rng.randint(lo, hi), "5"), "who": person}
                )
        for _ in range(rng.choice([0, 1, 1, 2, 3])):
            name, lo, hi = rng.choice(SHARED)
            items.append({"name": name, "price_cents": nice_price(rng.randint(lo, hi), "0"), "who": "shared"})
        rng.shuffle(items)
        choice_fire, noul_fire = self._targets(rng, plan, control)
        flat = control and ("choice" in plan or rng.random() < 0.5)
        data: dict[str, Any] = {
            "venue": rng.choice(VENUES),
            "people": people,
            "subject": subject,
            "items": items,
            "tip_mode": "flat" if flat else rng.choice(["pre_tax", "post_tax"]),
            "tip_pct": 0 if flat else rng.choice([15, 18, 20, 22, 25]),
            "tip_flat_cents": rng.choice([400, 500, 600, 750, 800, 1000]) if flat else 0,
            "options": None,
        }
        world: dict[str, Any] = {
            "kind": "split",
            "questions": self._questions_for("split", plan),
            "data": data,
            "check": None,
        }
        owed = split_owed(data)
        if "choice" in plan:
            parts = split_parts(data)
            own_only = sum(i["price_cents"] for i in items if i["who"] == subject)
            shared = sum(i["price_cents"] for i in items if i["who"] == "shared")
            distract = []
            if data["tip_mode"] != "flat":
                distract.append(split_owed(data, naive=True))
            extra = [
                parts["share"] + parts["gst"] + parts["tip"],  # forgot QST
                parts["share"] + parts["gst"] + parts["qst"],  # forgot the tip
                parts["total"] - parts["share"] + own_only,  # ignored the shared items
                with_tax(own_only + shared) + parts["tip"],  # paid all the shared items
                parts["total"] + rng.choice([-1, 1]) * rng.choice([100, 150, 200, 250]),
            ]
            rng.shuffle(extra)
            for x in extra:
                if len(distract) >= 3:
                    break
                if x > 0 and x != owed and x not in distract:
                    distract.append(x)
            if len(distract) < 3 or owed in distract:
                return None
            amounts = [owed, *distract]
            order = list(range(4))
            rng.shuffle(order)
            amounts = [amounts[k] for k in order]
            ids = assign_ids(rng, 4, order.index(0), self._rank(labels, 4))
            data["options"] = [{"id": i, "amount_cents": a} for i, a in zip(ids, amounts, strict=True)]
            if (choice_gold(world, True) != choice_gold(world)) != choice_fire:
                return None
        if "noul" in plan:
            world["check"] = {"subject": subject, "measure": "total", "cmp": "", "threshold_cents": 0}
            if not self._place_threshold(rng, world, truth, noul_fire):
                return None
        return world

    # bulk -----------------------------------------------------------------------------------

    def _draw_bulk(self, rng: random.Random, labels: dict[str, Any]) -> dict[str, Any] | None:
        plan, control, truth = labels["plan"], labels["control"], labels["truth"]
        item, single, lo, hi = rng.choice(BULK_ITEMS)
        choice_fire, noul_fire = self._targets(rng, plan, control)
        rule = "groups" if (choice_fire or noul_fire or rng.random() < 0.6) else "any"
        qty = rng.randint(2, 14)
        n = rng.randint(2, 4)
        base = rng.randint(lo, hi)
        offers = []
        for k in range(n):
            regular = nice_price(base * rng.uniform(0.85, 1.2), "9")
            deal = None
            if k == 0 or rng.random() < 0.5:
                gk = rng.choice([2, 3, 4, 5, 6])
                ratio = rng.uniform(0.7, 0.95)
                d = nice_price(gk * regular * ratio, rng.choice("009"))
                if d < gk * regular:
                    deal = {"k": gk, "price_cents": d}
            offers.append({"id": "", "store": "", "regular_cents": regular, "deal": deal})
        rng.shuffle(offers)
        costs = [bulk_cost(o, qty, rule) for o in offers]
        if len(set(costs)) < n:
            return None
        for o, s in zip(offers, rng.sample(GROCERS, n), strict=True):
            o["store"] = s
        world: dict[str, Any] = {
            "kind": "bulk",
            "questions": self._questions_for("bulk", plan),
            "data": {
                "item": item,
                "single": single,
                "qty": qty,
                "rule": rule,
                "shopper": rng.choice(PEOPLE),
                "options": offers,
            },
            "check": None,
        }
        gold_index = costs.index(min(costs))
        ids = assign_ids(rng, n, gold_index, self._rank(labels, n))
        for o, i in zip(offers, ids, strict=True):
            o["id"] = i
        if "choice" in plan and (choice_gold(world, True) != choice_gold(world)) != choice_fire:
            return None
        if "noul" in plan:
            with_deal = [o for o in offers if o["deal"]]
            measure = "saving" if with_deal and rng.random() < 0.5 else "total"
            pool = with_deal if (noul_fire or measure == "saving") else offers
            if not pool:
                return None
            subject = rng.choice(pool)
            world["check"] = {"subject": subject["id"], "measure": measure, "cmp": "", "threshold_cents": 0}
            if not self._place_threshold(rng, world, truth, noul_fire):
                return None
        return world

    # ---------------------------------------------------------------- gold

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        return evaluate(world)

    def explain(self, world: dict[str, Any]) -> str | None:
        kind, data, check = world["kind"], world["data"], world["check"]
        gold = evaluate(world)
        parts: list[str] = []
        if kind == "unit_price":
            ups = {o["id"]: unit_price(o, data["basis"]) for o in data["options"]}
            basis = basis_text(data["unit"], data["basis"])
            parts.append(
                "unit prices per "
                + basis
                + ": "
                + ", ".join(f"{i} {unit_money(u)}" for i, u in sorted(ups.items()))
            )
        elif kind == "discount":
            parts.append(
                "finals with tax: "
                + ", ".join(
                    f"{o['id']} {money(disc_final(o))}"
                    for o in sorted(data["options"], key=lambda o: o["id"])
                )
            )
        elif kind == "split":
            p = split_parts(data)
            parts.append(
                f"{data['subject']}: share {money(p['share'])} + GST {money(p['gst'])} + QST {money(p['qst'])}"
                f" + tip {money(p['tip'])} ({data['tip_mode']}) = {money(p['total'])}"
            )
        else:
            parts.append(
                f"{data['qty']} units, {data['rule']} rule: "
                + ", ".join(
                    f"{o['id']} {money(bulk_cost(o, data['qty'], data['rule']))}"
                    for o in sorted(data["options"], key=lambda o: o["id"])
                )
            )
        if check and kind != "unit_price":
            parts.append(
                f"{check['measure']} {money(subject_value(world))} {check['cmp']} {money(check['threshold_cents'])}"
            )
        parts.append(", ".join(f"{q}={a}" for q, a in gold.items()))
        fired = fired_traps(world, "stress")
        parts.append(f"stress trap: {fired[0]}" if fired else "control")
        return "; ".join(parts)

    # ---------------------------------------------------------------- questions

    def _questions(self, world: dict[str, Any]) -> dict[str, Any]:
        kind, data, check = world["kind"], world["data"], world["check"]
        s = world["style"]["q"]
        out: dict[str, Any] = {}
        for qid in world["questions"]:
            if kind == "unit_price":
                basis = basis_text(data["unit"], data["basis"])
                labels = {
                    o[
                        "id"
                    ]: f"{o['brand']} {data['product']}, {pack_text(o, data['unit'], data['container'])}"
                    for o in data["options"]
                }
                if qid == "best":
                    out[qid] = {
                        "type": "choice",
                        "instructions": [
                            f"Which option is cheapest per {basis}?",
                            f"Which {data['product']} option has the lowest price per {basis}?",
                            f"Going by unit price per {basis}, which option is the best buy?",
                        ][s],
                        "criteria": {i: labels[i] for i in sorted(labels)},
                    }
                else:
                    f, g = check["first"], check["second"]
                    out[qid] = {
                        "type": "noul",
                        "instructions": f"Is option {f} cheaper per {basis} than option {g}?",
                        "criteria": {
                            "true": f"Option {f} has the lower unit price",
                            "false": f"Option {f} costs the same or more per {basis}",
                        },
                    }
            elif kind == "discount":
                if qid == "deal":
                    out[qid] = {
                        "type": "choice",
                        "instructions": [
                            f"Where does {data['buyer']} pay the least for the {data['item']}, tax included?",
                            f"Which offer gives {data['buyer']} the lowest final price, tax included?",
                            f"At which store is the {data['item']} cheapest after every discount and tax?",
                        ][s],
                        "criteria": {
                            o["id"]: o["store"] for o in sorted(data["options"], key=lambda o: o["id"])
                        },
                    }
                else:
                    out[qid] = self._threshold_question(world)
            elif kind == "split":
                if qid == "share":
                    out[qid] = {
                        "type": "choice",
                        "instructions": [
                            f"How much does {data['subject']} owe in total, tax and tip included?",
                            f"What is {data['subject']}'s full amount to pay, including tax and tip?",
                            f"Which amount is {data['subject']}'s correct total with tax and tip?",
                        ][s],
                        "criteria": {
                            o["id"]: money(o["amount_cents"])
                            for o in sorted(data["options"], key=lambda o: o["id"])
                        },
                    }
                else:
                    out[qid] = self._threshold_question(world)
            elif qid == "store":
                out[qid] = {
                    "type": "choice",
                    "instructions": [
                        f"Where do {data['qty']} {data['item']} cost the least in total?",
                        f"Which store sells exactly {data['qty']} {data['item']} for the lowest total?",
                        f"To buy {data['qty']} {data['item']}, which store is cheapest?",
                    ][s],
                    "criteria": {o["id"]: o["store"] for o in sorted(data["options"], key=lambda o: o["id"])},
                }
            else:
                out[qid] = self._threshold_question(world)
        return out

    def _threshold_question(self, world: dict[str, Any]) -> dict[str, Any]:
        """A threshold noul; with ``style.inv`` the threshold is the grammatical subject and the
        comparator word is the converse (``v > X`` is asked as "Is X less than v?")."""
        kind, data, check = world["kind"], world["data"], world["check"]
        cmp = check["cmp"]
        word = CMP_WORD[cmp]
        conv = CMP_WORD[CONVERSE[cmp]]
        x = money_q(check["threshold_cents"])
        inv = world["style"]["inv"]
        if kind == "split":
            subj = data["subject"]
            if inv:
                text = f"Is {x} {conv} what {subj} owes, tax and tip included?"
            else:
                text = [
                    f"Does {subj} owe {word} {x}, tax and tip included?",
                    f"Is {subj}'s total, with tax and tip, {word} {x}?",
                    f"Including tax and tip, does {subj} pay {word} {x}?",
                ][world["style"]["q"]]
        else:
            opt = next(o for o in data["options"] if o["id"] == check["subject"])
            where = f"{opt['store']} (option {opt['id']})"
            if kind == "discount" and check["measure"] == "total":
                text = (
                    f"Is {x} {conv} what {data['buyer']} pays for the {data['item']} at {where}, tax included?"
                    if inv
                    else f"Does {data['buyer']} pay {word} {x} for the {data['item']} at {where}, tax included?"
                )
            elif kind == "discount":
                text = (
                    f"At {where}, is {x} {conv} the saving versus the full price plus tax?"
                    if inv
                    else f"At {where}, is the saving versus the full price plus tax {word} {x}?"
                )
            elif check["measure"] == "total":
                text = (
                    f"Is {x} {conv} the total for {data['qty']} {data['item']} at {where}?"
                    if inv
                    else f"Do {data['qty']} {data['item']} at {where} cost {word} {x}?"
                )
            else:
                text = (
                    f"At {where}, is {x} {conv} what the multi-buy offer saves on {data['qty']} {data['item']} versus the regular price?"
                    if inv
                    else f"At {where}, does the multi-buy offer save {word} {x} on {data['qty']} {data['item']} versus the regular price?"
                )
        exact = "exactly equal counts as true" if cmp in ("ge", "le") else "exactly equal counts as false"
        if inv:
            criteria = {
                "true": f"{x} is {conv} the amount",
                "false": f"{x} is not {conv} the amount ({exact})",
            }
        else:
            criteria = {
                "true": f"The amount is {word} {x}",
                "false": f"The amount is not {word} {x} ({exact})",
            }
        return {"type": "noul", "instructions": text, "criteria": criteria}

    def _constraints(self, world: dict[str, Any]) -> list[dict[str, Any]]:
        kind, data, check = world["kind"], world["data"], world["check"]
        if len(world["questions"]) < 2:
            return []
        if kind == "unit_price":
            return [
                {"kind": "implies", "a": {"q": "best", "is": check["first"]}, "b": {"q": "pair", "is": True}},
                {
                    "kind": "implies",
                    "a": {"q": "best", "is": check["second"]},
                    "b": {"q": "pair", "is": False},
                },
            ]
        if kind == "split":
            return [
                {
                    "kind": "implies",
                    "a": {"q": "share", "is": o["id"]},
                    "b": {
                        "q": "owe",
                        "is": compare(check["cmp"], o["amount_cents"], check["threshold_cents"]),
                    },
                }
                for o in sorted(data["options"], key=lambda o: o["id"])
            ]
        return []

    # ---------------------------------------------------------------- render

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        kind = world["kind"]
        fair = regime == "fair"
        style = "en" if fair else world["style"]["money"]
        sheet = {
            "unit_price": self._sheet_unit,
            "discount": self._sheet_discount,
            "split": self._sheet_split,
            "bulk": self._sheet_bulk,
        }[kind](world, fair, style, rng)
        fmt: Format = world["style"]["fair"] if fair else world["style"]["stress"]
        state = self._emit(sheet, fmt, rng)
        traps = fired_traps(world, regime)
        control = not traps
        tags = [f"kind:{kind}"]
        if control and shape_present(world):
            tags.append(f"shape:{TRAP[kind]}")
        tight = self._tight(world)
        if tight:
            tags.append("tight_margin")
        difficulty = (1 if fair else 2) + len(traps) + int(tight)
        if not fair and self._busy(world):
            difficulty += 1
        return Rendered(
            request={"state": state, "questions": self._questions(world)},
            format=fmt,
            difficulty=min(5, difficulty),
            traps=traps,
            control=control,
            tags=tags,
            constraints=self._constraints(world),
            skills=[kind],
        )

    @staticmethod
    def _tight(world: dict[str, Any]) -> bool:
        kind, check = world["kind"], world["check"]
        if check is not None and kind != "unit_price":
            v = subject_value(world)
            if abs(v - check["threshold_cents"]) <= max(50, v // 50):
                return True
        if CHOICE_ID[kind] in world["questions"] and kind != "split":
            values = sorted(option_values(world).values())
            return values[1] - values[0] <= values[0] / 50
        return False

    @staticmethod
    def _busy(world: dict[str, Any]) -> bool:
        kind, data = world["kind"], world["data"]
        if kind == "split":
            return len(data["items"]) >= 9
        if kind == "discount":
            return any(o["coupon_cents"] and o["coupon_when"] == "after_tax" for o in data["options"])
        if kind == "bulk":
            return data["qty"] >= 9 and len(data["options"]) >= 3
        return any(o["count"] > 1 for o in data["options"]) and any(o["big_unit"] for o in data["options"])

    # sheets: a title, rows (one per option or item), facts and rules ------------------------

    def _sheet_unit(
        self, world: dict[str, Any], fair: bool, style: str, rng: random.Random
    ) -> dict[str, Any]:
        data = world["data"]
        basis = basis_text(data["unit"], data["basis"])
        v = world["style"]["rules"]
        rows, sentences = [], []
        for o in sorted(data["options"], key=lambda _: rng.random()):
            pack = pack_text(o, data["unit"], data["container"])
            row = {
                "option": o["id"],
                "brand": o["brand"],
                "pack": pack,
                "price": money(o["price_cents"], style),
            }
            sentence = (
                f"Option {o['id']}: {o['brand']} {data['product']}, {pack}, {money(o['price_cents'], style)}"
            )
            if fair:
                up = unit_money(unit_price(o, data["basis"]), style)
                row[f"per_{basis.replace(' ', '_')}"] = up
                sentence += f" (unit price {up} per {basis})"
            rows.append(row)
            sentences.append(sentence + ".")
        title = [
            f"{data['shopper']} is comparing {data['product']} on the shelf at {data['store']}.",
            f"Shelf check, {data['product']} aisle, {data['store']}.",
            f"{data['store']}: {data['product']} options this week, noted by {data['shopper']}.",
        ][v]
        rules = [
            [
                f"Compare options by price per {basis}, using the shelf price and the total quantity in the package (a multipack counts every unit).",
                f"Unit price = shelf price divided by the total contents of the package, expressed per {basis}; multipacks count all their units.",
                f"The best buy is the lowest price per {basis}, worked out from the shelf price and the full contents (every item in a multipack).",
            ][v],
            "If two options have exactly the same unit price, the smaller package is the better buy.",
            "Shelf prices are final; no tax applies to these groceries.",
        ]
        facts = []
        if fair:
            facts.append(
                "Unit prices are precomputed from the shelf price and rounded to the cent; compare the exact values (the rounded ones never tie here)."
            )
        return {
            "title": title,
            "rows": rows,
            "sentences": sentences,
            "facts": facts,
            "rules": rules,
            "key": "options",
            "speaker": data["shopper"],
        }

    def _sheet_discount(
        self, world: dict[str, Any], fair: bool, style: str, rng: random.Random
    ) -> dict[str, Any]:
        data = world["data"]
        v = world["style"]["rules"]
        rows, sentences = [], []
        for o in sorted(data["options"], key=lambda _: rng.random()):
            row = {
                "option": o["id"],
                "store": o["store"],
                "list_price": money(o["list_cents"], style),
                "discounts": pct_text(o["percents"]),
                "coupon": coupon_text(o, style),
            }
            sentence = (
                f"Option {o['id']}, {o['store']}: list price {money(o['list_cents'], style)}, "
                f"{pct_text(o['percents'])}, {coupon_text(o, style)}"
            )
            if fair:
                final, full = disc_final(o), disc_full(o)
                row["final_with_tax"] = money(final, style)
                row["full_price_with_tax"] = money(full, style)
                row["saving_vs_full"] = money(full - final, style)
                sentence += (
                    f"; final price with tax {money(final, style)} (full price with tax {money(full, style)}, "
                    f"saving {money(full - final, style)})"
                )
            rows.append(row)
            sentences.append(sentence + ".")
        title = [
            f"{data['buyer']} is shopping for a {data['item']} and has these offers.",
            f"Price comparison for a {data['item']}, put together by {data['buyer']}.",
            f"Offers on a {data['item']} that {data['buyer']} found this week.",
        ][v]
        rules = [
            [
                "Percentage discounts apply one after another: each is taken off the price left by the previous one, and each discount is rounded to the cent.",
                "Stacked percentages compound: the second percentage is taken off the already reduced price. Round each discount to the cent.",
                "When an offer lists two percentages, apply the first, then the second to the reduced price (not added together); round each discount to the cent.",
            ][v],
            "A coupon marked before tax comes off the discounted price before taxes are added; one marked after tax comes off the taxed total.",
            TAX_RULE[v],
            "The saving is the full list price plus its taxes minus the final price paid.",
            "If two final prices are equal, the option whose id sorts first alphabetically wins.",
            ROUNDING[v],
        ]
        facts = ["Final prices are precomputed with every discount, coupon and tax applied."] if fair else []
        return {
            "title": title,
            "rows": rows,
            "sentences": sentences,
            "facts": facts,
            "rules": rules,
            "key": "offers",
            "speaker": data["buyer"],
        }

    def _sheet_split(
        self, world: dict[str, Any], fair: bool, style: str, rng: random.Random
    ) -> dict[str, Any]:
        data = world["data"]
        v = world["style"]["rules"]
        n = len(data["people"])
        subj = data["subject"]
        rows, sentences = [], []
        items = data["items"]
        if fair:
            items = [i for i in items if i["who"] in (subj, "shared")]
        for i in items:
            who = "shared by the table" if i["who"] == "shared" else i["who"]
            rows.append({"item": i["name"], "price": money(i["price_cents"], style), "ordered_by": who})
            sentences.append(
                f"{i['name'].capitalize()}, {money(i['price_cents'], style)}, "
                + ("shared by everyone." if i["who"] == "shared" else f"ordered by {i['who']}.")
            )
        title = [
            f"Dinner at {data['venue']} for {n}: {', '.join(data['people'])}.",
            f"Bill from {data['venue']}; the table was {', '.join(data['people'])}.",
            f"{', '.join(data['people'])} are splitting the bill at {data['venue']}.",
        ][v]
        if data["tip_mode"] == "flat":
            tip_rule = f"Each person adds a flat tip of {money(data['tip_flat_cents'], style)}."
        else:
            basis = (
                "the pre-tax share (before GST and QST)"
                if data["tip_mode"] == "pre_tax"
                else "the share after GST and QST are added"
            )
            tip_rule = f"Everyone tips {data['tip_pct']}% of {basis}, rounded to the cent."
        rules = [
            [
                f"Each person pays their own items plus an equal 1/{n} share of the shared items; that pre-tax share is rounded to the cent.",
                f"A person's pre-tax share is what they ordered plus 1/{n} of everything shared, rounded to the cent.",
                f"Shared items are divided equally among all {n} people; add that part to each person's own items and round to the cent.",
            ][v],
            TAX_RULE[v]
            .replace("pre-tax amount", "pre-tax share")
            .replace("amount before tax", "share before tax"),
            tip_rule,
            "A person owes their pre-tax share plus GST, QST and tip.",
            ROUNDING[v],
        ]
        facts = []
        if fair:
            share = split_parts(data)["share"]
            facts.append(f"Precomputed: {subj}'s pre-tax share is {money(share, style)}.")
            if data["tip_mode"] == "flat":
                total = split_parts(data)["total"]
                facts.append(f"{subj}'s total with tax and the flat tip is {money(total, style)}.")
            else:
                pre = split_parts(data, "pre_tax")["total"]
                post = split_parts(data, "post_tax")["total"]
                facts.append(
                    f"{subj}'s total with tax and {'an' if data['tip_pct'] == 18 else 'a'} {data['tip_pct']}% tip on the pre-tax share: {money(pre, style)}; "
                    f"with the tip on the after-tax share: {money(post, style)}."
                )
            facts.append(f"Only {subj}'s items and the shared items are listed.")
        return {
            "title": title,
            "rows": rows,
            "sentences": sentences,
            "facts": facts,
            "rules": rules,
            "key": "bill",
            "speaker": subj,
        }

    def _sheet_bulk(
        self, world: dict[str, Any], fair: bool, style: str, rng: random.Random
    ) -> dict[str, Any]:
        data = world["data"]
        v = world["style"]["rules"]
        qty = data["qty"]
        rows, sentences = [], []
        for o in sorted(data["options"], key=lambda _: rng.random()):
            row = {
                "option": o["id"],
                "store": o["store"],
                "regular": f"{money(o['regular_cents'], style)} per {data['single']}",
                "multi_buy": deal_text(o, style),
            }
            sentence = f"Option {o['id']}, {o['store']}: {money(o['regular_cents'], style)} per {data['single']}, {deal_text(o, style)}"
            if fair:
                cost = bulk_cost(o, qty, data["rule"])
                row[f"total_for_{qty}"] = money(cost, style)
                sentence += f"; {qty} cost {money(cost, style)} in total"
                if o["deal"]:
                    saving = qty * o["regular_cents"] - cost
                    row["saving_vs_regular"] = money(saving, style)
                    sentence += f" (saving {money(saving, style)} versus the regular price)"
            rows.append(row)
            sentences.append(sentence + ".")
        title = [
            f"{data['shopper']} needs exactly {qty} {data['item']} and is comparing flyers.",
            f"Flyer comparison: {data['item']}, {qty} needed, noted by {data['shopper']}.",
            f"This week's prices on {data['item']}; {data['shopper']} is buying {qty}.",
        ][v]
        if data["rule"] == "groups":
            rule = [
                "A multi-buy price (for example 3 for $10) applies only to complete groups of that size; any units left over are charged the regular price.",
                "Multi-buy offers need the full group: each complete group gets the group price and leftover units pay the regular price.",
                "Only complete multi-buy groups get the deal price; extra units beyond the last full group are charged at the regular price.",
            ][v]
        else:
            rule = [
                "A multi-buy price applies to any quantity: the total is the quantity times the group price divided by the group size, rounded to the cent.",
                "No minimum on multi-buy offers: every unit is charged the group price divided by the group size; round the total to the cent.",
                "Multi-buy deals work per unit at any quantity: quantity × group price ÷ group size, rounded to the cent.",
            ][v]
        rules = [
            rule,
            f"{data['shopper']} buys exactly {qty}, no more; the deal is applied automatically at the till.",
            "No tax applies to these groceries.",
            "The saving is the regular price for the whole quantity minus the total actually paid.",
            "If two totals are equal, the option whose id sorts first alphabetically wins.",
        ]
        facts = [f"Totals for {qty} are precomputed with the multi-buy rule applied."] if fair else []
        return {
            "title": title,
            "rows": rows,
            "sentences": sentences,
            "facts": facts,
            "rules": rules,
            "key": "stores",
            "speaker": data["shopper"],
        }

    # formats --------------------------------------------------------------------------------

    def _emit(self, sheet: dict[str, Any], fmt: str, rng: random.Random) -> Any:
        title, rows, sentences = sheet["title"], sheet["rows"], sheet["sentences"]
        facts, rules = sheet["facts"], sheet["rules"]
        if fmt == "json":
            state: dict[str, Any] = {"context": title, "rules": rules, sheet["key"]: rows}
            if facts:
                state["notes"] = facts
            return state
        if fmt == "table":
            cols = list(dict.fromkeys(c for r in rows for c in r))
            lines = [title, ""]
            lines.append("| " + " | ".join(c.replace("_", " ") for c in cols) + " |")
            lines.append("|" + "---|" * len(cols))
            lines += ["| " + " | ".join(r.get(c, "-") for c in cols) + " |" for r in rows]
            lines += ["", *facts, "Rules:", *[f"- {r}" for r in rules]]
            return "\n".join(lines)
        if fmt == "log":
            tag = {"options": "shelf", "offers": "offer", "bill": "bill", "stores": "flyer"}[sheet["key"]]
            lines = [f"# {title}"]
            lines += [f"[rule] {r}" for r in rules]
            lines += [f"[{tag}] {s}" for s in sentences]
            lines += [f"[note] {f}" for f in facts]
            return "\n".join(lines)
        if fmt == "messages":
            speaker = sheet["speaker"]
            friend = rng.choice([p for p in PEOPLE if p != speaker and p not in title])
            msgs = [{"from": speaker, "text": title}]
            msgs += [{"from": speaker, "text": s} for s in sentences]
            msgs.append({"from": friend, "text": "Remember how it works: " + " ".join(rules)})
            msgs += [{"from": speaker, "text": f} for f in facts]
            return msgs
        if fmt == "email":
            greet = rng.choice(["Hi,", "Bonjour,", "Hello all,", "Salut,"])
            lines = [
                f"Subject: {title}",
                "",
                greet,
                "",
                *sentences,
                "",
                "How it works:",
                *rules,
                *facts,
                "",
                "Merci!",
            ]
            return "\n".join(lines)
        # prose
        parts = [title]
        if rng.random() < 0.5:
            parts += rules + sentences
        else:
            parts += sentences + rules
        parts += facts
        return " ".join(parts)


GENERATOR = EverydayMoneyGenerator()
